"""Tests for application/model_to_data.py (variant B, #418).

The runner orchestrates the application's own auto-EF pipeline and view
classifier over a folder of studies.  The models are faked; what is pinned here
is the contract with the hospital: study keys come from folder names, rejected
studies stay visible as ``null``, the summary carries aggregates only, and the
file-name index is local and marked so.
"""

from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from echo_personal_tool.application import model_to_data
from echo_personal_tool.application.model_to_data import (
    LOCAL_INDEX_NAME,
    Engines,
    ModelToDataError,
    build_view_report,
    discover_studies,
    load_view_labels,
    run_folder,
    sample_view_frames,
    write_run_outputs,
)
from echo_personal_tool.domain.models.metadata import InstanceMetadata
from echo_personal_tool.domain.models.view_recognition import RecognizedView

#: Folder/file names a hospital might really use — none may reach the summary.
SECRET_FILE = "IVANOV_IVAN_19580314.dcm"


@dataclass
class _Candidate:
    sop_instance_uid: str
    frames: list[np.ndarray]


@dataclass
class _Result:
    lvef_percent: float | None
    method: str | None
    warnings: tuple[str, ...] = ()


class _Recognizer:
    model_id = "view-test"

    def recognize(self, frames: Any) -> RecognizedView:
        assert len(frames) <= model_to_data.VIEW_SAMPLE_FRAMES
        return RecognizedView(view="A4C", confidence=0.91234)


class _Segmenter:
    model_id = "seg-test"
    model_sha256 = "abc123"

    def is_available(self) -> bool:
        return True


def _write_study(root: Path, key: str, names: list[str]) -> None:
    folder = root / key / "DICOM"
    folder.mkdir(parents=True)
    for name in names:
        (folder / name).write_bytes(b"x")


def _read_metadata(path: Path) -> InstanceMetadata:
    if path.suffix == ".txt":
        raise ValueError("not a DICOM")
    mode = "doppler" if "doppler" in path.name else "2d"
    return InstanceMetadata(
        sop_instance_uid=f"uid-{path.name}",
        series_uid="series",
        modality="US",
        number_of_frames=20,
        pixel_spacing=(0.3, 0.3),
        frame_time_ms=33.0,
        series_description="",
        path=path,
        clip_mode=mode,
    )


@pytest.fixture()
def fake_pipeline(monkeypatch: pytest.MonkeyPatch) -> dict[str, float | None]:
    """Patch the two pipeline entry points; returns the EF per study key."""
    from echo_personal_tool.application import auto_ef_coordinator
    from echo_personal_tool.domain.services import auto_ef_pipeline

    efs: dict[str, float | None] = {"study_001": 61.27, "study_002": None}

    def build(instances: Any, *, study_uid: str, view_overrides: Any = None) -> list[_Candidate]:
        return [_Candidate(inst.sop_instance_uid, [np.zeros((4, 4), np.uint8)] * 20) for inst in instances]

    def run(candidates: Any, *, study_uid: str, **_kwargs: Any) -> _Result:
        ef = efs.get(study_uid)
        if ef is None:
            return _Result(None, None, ("no_a4c_clip",))
        return _Result(ef, "simpson_biplan", ("temporal_fusion_off",))

    monkeypatch.setattr(auto_ef_coordinator, "build_candidates_from_instances", build)
    monkeypatch.setattr(auto_ef_pipeline, "run_auto_ef_pipeline", run)
    return efs


def _engines() -> Engines:
    return Engines(
        a4c_segmenter=_Segmenter(),
        a2c_segmenter=_Segmenter(),
        view_recognizer=_Recognizer(),
        read_metadata=_read_metadata,
    )


def test_studies_are_first_level_folders_named_by_the_hospital_key(tmp_path: Path):
    _write_study(tmp_path, "study_002", ["b.dcm"])
    _write_study(tmp_path, "study_001", ["a.dcm", ".DS_Store"])
    (tmp_path / "loose_file.dcm").write_bytes(b"x")

    studies = discover_studies(tmp_path)
    assert [study.key for study in studies] == ["study_001", "study_002"]
    assert [path.name for path in studies[0].files] == ["a.dcm"]

    with pytest.raises(ModelToDataError):
        discover_studies(tmp_path / "absent")
    with pytest.raises(ModelToDataError):
        discover_studies(tmp_path / "study_001" / "DICOM")


def test_run_keeps_rejections_visible_and_numbers_clips(tmp_path: Path, fake_pipeline: dict[str, float | None]):
    data = tmp_path / "export"
    _write_study(data, "study_001", [SECRET_FILE, "b.dcm", "c_doppler.dcm", "notes.txt"])
    _write_study(data, "study_002", ["x.dcm"])
    _write_study(data, "study_003", ["only_doppler.dcm"])

    outcome = run_folder(data, _engines())

    assert outcome.measured == {"study_001": 61.3, "study_002": None, "study_003": None}
    assert set(outcome.views) == {"study_001/1", "study_001/2", "study_002/1"}
    assert outcome.views["study_001/1"] == {"view": "A4C", "confidence": 0.9123}
    summary = outcome.summary
    assert summary["studies"] == 3 and summary["studies_with_ef"] == 1 and summary["studies_rejected"] == 2
    assert summary["clips_2d"] == 3
    assert summary["skipped_files"] == {"mode:doppler": 2, "unreadable:ValueError": 1}
    assert summary["warnings"]["no_2d_clips"] == 1 and summary["warnings"]["no_a4c_clip"] == 1
    assert summary["ef_method"] == {"rejected": 1, "simpson_biplan": 1}
    assert summary["models"] == {"segmentation": "seg-test", "segmentation_sha256": "abc123", "view": "view-test"}
    assert summary["research_only"] is True


def test_only_the_local_index_carries_file_names(tmp_path: Path, fake_pipeline: dict[str, float | None]):
    data = tmp_path / "export"
    _write_study(data, "study_001", [SECRET_FILE])
    paths = write_run_outputs(run_folder(data, _engines()), tmp_path / "out")

    for role in ("measured", "views", "summary"):
        text = paths[role].read_text(encoding="utf-8")
        assert "IVANOV" not in text and str(tmp_path) not in text, role
    summary_text = paths["summary"].read_text(encoding="utf-8")
    assert "study_001" not in summary_text  # aggregates only, not even the pseudonymous key

    assert paths["local_index"].name == LOCAL_INDEX_NAME
    rows = list(csv.DictReader(paths["local_index"].open(encoding="utf-8")))
    assert rows == [{"clip": "study_001/1", "file": str(Path("study_001") / "DICOM" / SECRET_FILE), "view": ""}]
    assert json.loads(paths["measured"].read_text(encoding="utf-8")) == {"study_001": 61.3}


def test_a_failing_study_is_counted_not_fatal(
    tmp_path: Path, fake_pipeline: dict[str, float | None], monkeypatch: pytest.MonkeyPatch
):
    from echo_personal_tool.domain.services import auto_ef_pipeline

    def boom(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("decoder crashed")

    monkeypatch.setattr(auto_ef_pipeline, "run_auto_ef_pipeline", boom)
    data = tmp_path / "export"
    _write_study(data, "study_001", ["a.dcm"])
    outcome = run_folder(data, _engines())
    assert outcome.measured == {"study_001": None}
    assert outcome.summary["study_failures"] == {"RuntimeError": 1}


def test_view_sampling_is_even_and_bounded():
    frames = [np.full((2, 2), i, np.uint8) for i in range(30)]
    sampled = sample_view_frames(frames)
    assert len(sampled) == 8
    assert int(sampled[0][0, 0]) == 0 and int(sampled[-1][0, 0]) == 29
    assert len(sample_view_frames(frames[:5])) == 5


def test_view_report_is_hand_computable():
    predicted = {
        "s1/1": {"view": "A4C"},
        "s1/2": {"view": "A2C"},
        "s2/1": {"view": "A4C"},
        "s2/2": {"view": "UNKNOWN"},
        "s3/1": {"view": "PLAX"},
    }
    reference = {"s1/1": "A4C", "s1/2": "A2C", "s2/1": "A2C", "s2/2": "A3C"}
    report = build_view_report(predicted, reference)

    assert report["n"] == 4 and report["research_only"] is True
    metrics = report["metrics"]
    assert metrics["top1_accuracy"] == pytest.approx(0.5)
    assert metrics["abstained"] == 1
    assert metrics["per_class"]["A2C"] == {"support": 2, "recall": 0.5, "precision": 1.0}
    assert metrics["per_class"]["A3C"]["recall"] == 0.0 and metrics["per_class"]["A3C"]["precision"] is None
    assert metrics["confusion"]["A2C"] == {"A2C": 1, "A4C": 1}
    assert report["unlabelled_predictions"] == 1
    assert "s1/1" not in json.dumps(report)


def test_view_report_fails_closed():
    with pytest.raises(ModelToDataError, match="prediction_missing"):
        build_view_report({}, {"a": "A4C", "b": "A4C", "c": "A4C"})
    with pytest.raises(ModelToDataError, match="insufficient_pairs"):
        build_view_report({"a": {"view": "A4C"}}, {"a": "A4C"})


def test_view_labels_csv(tmp_path: Path):
    path = tmp_path / "labels.csv"
    path.write_text("clip,file,view\ns1/1,x.dcm,a4c\ns1/2,y.dcm,\n", encoding="utf-8")
    assert load_view_labels(path) == {"s1/1": "A4C"}
    bad = tmp_path / "bad.csv"
    bad.write_text("clip,label\n", encoding="utf-8")
    with pytest.raises(ModelToDataError):
        load_view_labels(bad)


def test_evaluate_views_cli_writes_an_aggregate_manifest(tmp_path: Path, capsys: pytest.CaptureFixture[str]):
    predicted = tmp_path / "views.json"
    predicted.write_text(json.dumps({f"s/{i}": {"view": "A4C"} for i in range(1, 5)}), encoding="utf-8")
    labels = tmp_path / "labels.csv"
    labels.write_text("clip,view\ns/1,A4C\ns/2,A4C\ns/3,A2C\ns/4,A4C\n", encoding="utf-8")
    output = tmp_path / "view_manifest.json"

    code = model_to_data.main(
        ["evaluate-views", "--predicted", str(predicted), "--reference", str(labels), "--output", str(output)]
    )
    assert code == 0
    assert json.loads(output.read_text(encoding="utf-8"))["metrics"]["top1_accuracy"] == pytest.approx(0.75)
    assert "top1=75.0%" in capsys.readouterr().out
    assert (
        model_to_data.main(
            ["evaluate-views", "--predicted", str(tmp_path / "x"), "--reference", str(labels), "--output", str(output)]
        )
        == 2
    )


def test_run_cli_refuses_without_a_segmentation_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    class _Missing(_Segmenter):
        def is_available(self) -> bool:
            return False

    monkeypatch.setattr(
        model_to_data,
        "default_engines",
        lambda _models_dir: Engines(_Missing(), _Missing(), None, _read_metadata),
    )
    code = model_to_data.main(["run", "--dicom-dir", str(tmp_path), "--output-dir", str(tmp_path / "out")])
    assert code == 3
    assert "--download-models" in capsys.readouterr().err
