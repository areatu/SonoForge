"""Model goes to data: headless runner for validation inside a hospital (#418).

Variant B of ``docs/model_to_data.md``: SonoForge runs on the hospital's own
workstation over a folder of DICOM studies, and only aggregate numbers leave
the building.  Data intake is deliberately not built: nothing here uploads,
copies or de-identifies clips.

Two sub-commands::

    python -m echo_personal_tool.application.model_to_data run \
        --dicom-dir D:/echo_export --output-dir D:/sonoforge_run

    python -m echo_personal_tool.application.model_to_data evaluate-views \
        --predicted D:/sonoforge_run/views.json --reference view_labels.csv \
        --output view_manifest.json

``run`` treats every first-level sub-folder of ``--dicom-dir`` as one study and
uses the folder name as the study key — the hospital names the folders with its
own pseudonymous keys (``study_001``…).  It writes:

* ``measured.json`` — ``{study key: auto-EF % | null}``; ``null`` is a quality
  rejection, counted (not dropped) by ``ef_validation``;
* ``views.json`` — ``{"<study key>/<n>": {"view", "confidence"}}`` for every 2D
  clip, numbered in file-name order inside the study;
* ``run_summary.json`` — aggregates only (counts, rejection reasons, model ids
  and hashes, software version): safe to send;
* ``clip_index.local.csv`` — ``clip`` → relative file path, so the hospital can
  label views.  **Local only**: it holds file names and must not be sent.

``evaluate-views`` compares ``views.json`` with the hospital's own view labels
(CSV ``clip,view``) and writes an aggregates-only manifest: top-1 accuracy,
per-class precision/recall, the confusion matrix and the abstention count.

Everything is research only and stamped so.
"""

from __future__ import annotations

import argparse
import csv
import json
import logging
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from echo_personal_tool import __version__
from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.domain.models.metadata import InstanceMetadata

logger = logging.getLogger(__name__)

RUN_SUMMARY_FORMAT = "sonoforge-model-to-data-run"
VIEW_MANIFEST_FORMAT = "sonoforge-view-validation"
FORMAT_VERSION = 1
#: Below this many labelled clips the view report is noise and is refused.
MIN_VIEW_PAIRS = 3
#: The classifier abstains with this label; it is never counted as correct.
UNKNOWN_VIEW = "UNKNOWN"
#: Frames handed to the view classifier per clip (same sampling as auto-EF).
VIEW_SAMPLE_FRAMES = 8
LOCAL_INDEX_NAME = "clip_index.local.csv"


class ModelToDataError(ValueError):
    """Operator input that cannot produce an honest report."""


@dataclass(frozen=True)
class StudyFolder:
    """One study: its key (the folder name) and its DICOM files, sorted."""

    key: str
    files: tuple[Path, ...]


@dataclass
class RunOutcome:
    """Everything ``run`` produced; the summary is the only shareable part."""

    measured: dict[str, float | None] = field(default_factory=dict)
    views: dict[str, dict[str, Any]] = field(default_factory=dict)
    clip_index: list[tuple[str, str]] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)


# ── discovery ─────────────────────────────────────────────────────────


def discover_studies(root: Path) -> list[StudyFolder]:
    """First-level sub-folders of ``root`` are studies; files are searched recursively."""
    if not root.is_dir():
        raise ModelToDataError("dicom_dir_missing")
    studies: list[StudyFolder] = []
    for folder in sorted(path for path in root.iterdir() if path.is_dir()):
        files = tuple(sorted(path for path in folder.rglob("*") if path.is_file() and not path.name.startswith(".")))
        if files:
            studies.append(StudyFolder(key=folder.name, files=files))
    if not studies:
        raise ModelToDataError("no_study_folders")
    return studies


def read_clips(
    files: Iterable[Path], read_metadata: Callable[[Path], InstanceMetadata]
) -> tuple[list[InstanceMetadata], Counter[str]]:
    """2D clips of one study, plus the reasons other files were skipped."""
    clips: list[InstanceMetadata] = []
    skipped: Counter[str] = Counter()
    for path in files:
        try:
            meta = read_metadata(path)
        except (OSError, ValueError, RuntimeError, LookupError, TypeError) as exc:
            skipped[f"unreadable:{type(exc).__name__}"] += 1
            continue
        if meta.clip_mode != "2d":
            skipped[f"mode:{meta.clip_mode}"] += 1
            continue
        clips.append(meta)
    return clips, skipped


def sample_view_frames(frames: Sequence[np.ndarray], max_samples: int = VIEW_SAMPLE_FRAMES) -> list[np.ndarray]:
    """Evenly spaced frames for the view classifier."""
    if len(frames) <= max_samples:
        return list(frames)
    indices = np.linspace(0, len(frames) - 1, num=max_samples, dtype=int)
    return [frames[int(i)] for i in indices]


# ── run ───────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Engines:
    """The models the run needs; injected so tests do not load ONNX."""

    a4c_segmenter: Any
    a2c_segmenter: Any
    view_recognizer: Any
    read_metadata: Callable[[Path], InstanceMetadata]


def run_folder(root: Path, engines: Engines) -> RunOutcome:
    """Run auto-EF and view recognition over every study under ``root``."""
    from echo_personal_tool.application.auto_ef_coordinator import build_candidates_from_instances
    from echo_personal_tool.domain.services.auto_ef_pipeline import run_auto_ef_pipeline

    outcome = RunOutcome()
    skipped: Counter[str] = Counter()
    warnings: Counter[str] = Counter()
    methods: Counter[str] = Counter()
    predicted_views: Counter[str] = Counter()
    failures: Counter[str] = Counter()
    clips_total = 0
    model_id = str(getattr(engines.a4c_segmenter, "model_id", "") or "echonet_seg_resnet50")
    model_hash = str(getattr(engines.a4c_segmenter, "model_sha256", "") or "")

    for study in discover_studies(root):
        clips, study_skipped = read_clips(study.files, engines.read_metadata)
        skipped.update(study_skipped)
        if not clips:
            outcome.measured[study.key] = None
            warnings["no_2d_clips"] += 1
            continue
        try:
            candidates = build_candidates_from_instances(clips, study_uid=study.key)
            by_uid = {candidate.sop_instance_uid: candidate for candidate in candidates}
            for number, clip in enumerate(clips, start=1):
                clip_key = f"{study.key}/{number}"
                clips_total += 1
                if clip.path is not None:
                    outcome.clip_index.append((clip_key, str(clip.path.relative_to(root))))
                candidate = by_uid.get(clip.sop_instance_uid)
                if candidate is None or engines.view_recognizer is None:
                    continue
                recognized = engines.view_recognizer.recognize(sample_view_frames(list(candidate.frames)))
                view = str(recognized.view).strip().upper() or UNKNOWN_VIEW
                outcome.views[clip_key] = {"view": view, "confidence": round(float(recognized.confidence), 4)}
                predicted_views[view] += 1
            result = run_auto_ef_pipeline(
                candidates,
                study_uid=study.key,
                a4c_segmenter=engines.a4c_segmenter,
                a2c_segmenter=engines.a2c_segmenter,
                view_recognizer=engines.view_recognizer,
                model_id=model_id,
                model_hash=model_hash,
            )
        except (OSError, ValueError, RuntimeError, LookupError, TypeError) as exc:
            log_boundary_failure(logger, "model_to_data.study", exc, code="unexpected", level=logging.WARNING)
            outcome.measured[study.key] = None
            failures[type(exc).__name__] += 1
            continue
        ef = result.lvef_percent
        outcome.measured[study.key] = round(float(ef), 1) if ef is not None else None
        warnings.update(result.warnings)
        methods[result.method or "rejected"] += 1

    outcome.summary = _run_summary(
        outcome,
        clips_total=clips_total,
        skipped=skipped,
        warnings=warnings,
        methods=methods,
        predicted_views=predicted_views,
        failures=failures,
        model_id=model_id,
        model_hash=model_hash,
        view_model=str(getattr(engines.view_recognizer, "model_id", "") or ""),
    )
    return outcome


def _run_summary(
    outcome: RunOutcome,
    *,
    clips_total: int,
    skipped: Counter[str],
    warnings: Counter[str],
    methods: Counter[str],
    predicted_views: Counter[str],
    failures: Counter[str],
    model_id: str,
    model_hash: str,
    view_model: str,
) -> dict[str, Any]:
    """Aggregates only: no study key, clip key, path or UID enters this dict."""
    with_ef = sum(1 for value in outcome.measured.values() if value is not None)
    return {
        "format": RUN_SUMMARY_FORMAT,
        "version": FORMAT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),  # noqa: UP017 - datetime.UTC migration deferred (ruff target py310)
        "sonoforge_version": __version__,
        "research_only": True,
        "studies": len(outcome.measured),
        "studies_with_ef": with_ef,
        "studies_rejected": len(outcome.measured) - with_ef,
        "clips_2d": clips_total,
        "ef_method": dict(sorted(methods.items())),
        "warnings": dict(sorted(warnings.items())),
        "skipped_files": dict(sorted(skipped.items())),
        "study_failures": dict(sorted(failures.items())),
        "predicted_views": dict(sorted(predicted_views.items())),
        "models": {"segmentation": model_id, "segmentation_sha256": model_hash, "view": view_model},
    }


def write_run_outputs(outcome: RunOutcome, output_dir: Path) -> dict[str, Path]:
    """Write the four run files; returns their paths by role."""
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "measured": output_dir / "measured.json",
        "views": output_dir / "views.json",
        "summary": output_dir / "run_summary.json",
        "local_index": output_dir / LOCAL_INDEX_NAME,
    }
    _write_json(paths["measured"], outcome.measured)
    _write_json(paths["views"], outcome.views)
    _write_json(paths["summary"], outcome.summary)
    with paths["local_index"].open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["clip", "file", "view"])
        for clip_key, relative in outcome.clip_index:
            writer.writerow([clip_key, relative, ""])
    return paths


def _write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


# ── view validation ───────────────────────────────────────────────────


def load_view_labels(path: Path) -> dict[str, str]:
    """``clip,view`` CSV (extra columns ignored, empty labels skipped)."""
    labels: dict[str, str] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or not {"clip", "view"} <= set(reader.fieldnames):
            raise ModelToDataError("labels_need_clip_and_view_columns")
        for row in reader:
            clip = str(row.get("clip") or "").strip()
            view = str(row.get("view") or "").strip().upper()
            if clip and view:
                labels[clip] = view
    return labels


def build_view_report(
    predicted: Mapping[str, Mapping[str, Any]],
    reference: Mapping[str, str],
    *,
    source_label: str = "local reference labels",
) -> dict[str, Any]:
    """Aggregate agreement between predicted and reference views.

    Every labelled clip must have a prediction — silently dropping clips would
    bias the result.  An ``UNKNOWN`` prediction is an abstention: it counts
    against accuracy and is reported separately.
    """
    pairs: list[tuple[str, str]] = []
    for clip, truth in sorted(reference.items()):
        if clip not in predicted:
            raise ModelToDataError("prediction_missing")
        pairs.append((truth, str(predicted[clip].get("view", UNKNOWN_VIEW)).upper()))
    if len(pairs) < MIN_VIEW_PAIRS:
        raise ModelToDataError("insufficient_pairs")

    classes = sorted({truth for truth, _ in pairs})
    confusion = {truth: dict(Counter(pred for t, pred in pairs if t == truth)) for truth in classes}
    per_class: dict[str, dict[str, float | int | None]] = {}
    for name in classes:
        tp = sum(1 for truth, pred in pairs if truth == name and pred == name)
        support = sum(1 for truth, _ in pairs if truth == name)
        predicted_as = sum(1 for _, pred in pairs if pred == name)
        per_class[name] = {
            "support": support,
            "recall": tp / support if support else None,
            "precision": tp / predicted_as if predicted_as else None,
        }
    correct = sum(1 for truth, pred in pairs if truth == pred)
    return {
        "format": VIEW_MANIFEST_FORMAT,
        "version": FORMAT_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),  # noqa: UP017 - datetime.UTC migration deferred (ruff target py310)
        "tool": "auto-view",
        "source": source_label,
        "research_only": True,
        "sonoforge_version": __version__,
        "n": len(pairs),
        "metrics": {
            "top1_accuracy": correct / len(pairs),
            "abstained": sum(1 for _, pred in pairs if pred == UNKNOWN_VIEW),
            "per_class": per_class,
            "confusion": confusion,
        },
        "unlabelled_predictions": len(set(predicted) - set(reference)),
    }


# ── CLI ───────────────────────────────────────────────────────────────


def default_engines(models_dir: Path | None) -> Engines:
    """The application's own ONNX adapters and DICOM reader."""
    from echo_personal_tool.infrastructure.dicom_reader import DicomReaderImpl
    from echo_personal_tool.infrastructure.onnx_engine import OnnxInferenceEngine
    from echo_personal_tool.infrastructure.view_recognition_onnx import OnnxViewRecognizer

    a4c = OnnxInferenceEngine(models_dir=models_dir)
    a2c = OnnxInferenceEngine(models_dir=models_dir, manifest_section="a2c_inference")
    view = OnnxViewRecognizer(models_dir=models_dir)
    reader = DicomReaderImpl()
    return Engines(
        a4c_segmenter=a4c,
        a2c_segmenter=a2c if a2c.is_available() else a4c,
        view_recognizer=view if view.is_available() else None,
        read_metadata=reader.read_metadata,
    )


def _cmd_run(args: argparse.Namespace) -> int:
    if args.download_models:
        from echo_personal_tool.infrastructure.runtime_setup import download_models

        if not download_models():
            print("model download failed", file=sys.stderr)  # noqa: T201 - CLI path
            return 3
    engines = default_engines(Path(args.models_dir) if args.models_dir else None)
    if not engines.a4c_segmenter.is_available():
        print(  # noqa: T201 - CLI path
            "segmentation model not found: run once with --download-models (or start `uv run sonoforge`)",
            file=sys.stderr,
        )
        return 3
    if engines.view_recognizer is None:
        print("view model not found: views.json will be empty", file=sys.stderr)  # noqa: T201 - CLI path
    outcome = run_folder(Path(args.dicom_dir), engines)
    paths = write_run_outputs(outcome, Path(args.output_dir))
    summary = outcome.summary
    print(  # noqa: T201 - CLI path
        f"studies={summary['studies']} with_ef={summary['studies_with_ef']} "
        f"rejected={summary['studies_rejected']} clips_2d={summary['clips_2d']}"
    )
    for role, path in paths.items():
        note = "  (LOCAL ONLY - do not send)" if role == "local_index" else ""
        print(f"{role}: {path}{note}")  # noqa: T201 - CLI path
    return 0


def _cmd_evaluate_views(args: argparse.Namespace) -> int:
    predicted = json.loads(Path(args.predicted).read_text(encoding="utf-8"))
    if not isinstance(predicted, dict):
        raise ModelToDataError("predicted_shape")
    report = build_view_report(predicted, load_view_labels(Path(args.reference)), source_label=args.source_label)
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    _write_json(destination, report)
    print(  # noqa: T201 - CLI path
        f"view manifest written: {destination}\n"
        f"n={report['n']} top1={report['metrics']['top1_accuracy'] * 100:.1f}% "
        f"abstained={report['metrics']['abstained']}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entry point (``python -m echo_personal_tool.application.model_to_data``)."""
    parser = argparse.ArgumentParser(
        prog="python -m echo_personal_tool.application.model_to_data",
        description="Run SonoForge on local DICOM studies and report aggregates only (research only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="auto-EF + view recognition over a folder of studies")
    run.add_argument("--dicom-dir", required=True, help="folder with one sub-folder per study (named by your key)")
    run.add_argument("--output-dir", required=True)
    run.add_argument("--models-dir", help="ONNX models folder (default: the application's)")
    run.add_argument("--download-models", action="store_true", help="download the pinned model archive first")
    views = sub.add_parser("evaluate-views", help="compare views.json with your own view labels")
    views.add_argument("--predicted", required=True, help="views.json from `run`")
    views.add_argument("--reference", required=True, help="CSV with columns clip,view")
    views.add_argument("--output", required=True, help="aggregates-only manifest to write")
    views.add_argument("--source-label", default="local reference labels")
    args = parser.parse_args(argv)
    try:
        if args.command == "run":
            return _cmd_run(args)
        return _cmd_evaluate_views(args)
    except (ModelToDataError, OSError, ValueError) as exc:
        log_boundary_failure(logger, "model_to_data.cli", exc, code="invalid_input", level=logging.ERROR)
        print(f"failed: {exc}", file=sys.stderr)  # noqa: T201 - CLI path
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
