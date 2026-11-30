"""Auto-view sink: the human-confirmed view-recognition corpus (manifest v2).

Independent of the Training archive: it has its own folder (``auto_view_directory``
in the local ML profile, default ``<archive directory>/view-recognition``) and is
fed from two explicit confirmations:

* the contour prompt's "Auto-view: confirm view …" checkbox, and
* the view badge's override dialog ("add to Auto-view dataset").

Clip grain: one row per SOP instance (``sample_id`` = clip UID). No pixels are
stored; ``source_path`` is relocatable (``@root/…`` or manifest-relative, see
:mod:`echo_personal_tool.infrastructure.view_recognition_dataset`) and the DICOM
identity is kept in metadata so moved files can be re-found by UID.
"""

from __future__ import annotations

import hashlib
import logging
import os
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from echo_personal_tool.application.confirmed_material import ConfirmedMaterial
from echo_personal_tool.domain.models.view_recognition import (
    SPLIT_NAMES,
    TTE_STANDARD_VIEWS,
    UNKNOWN_VIEW,
    ViewRecognitionManifest,
    ViewRecognitionSample,
    ViewSampleMetadata,
    canonicalize_view,
)
from echo_personal_tool.infrastructure.view_recognition_dataset import (
    ROOT_PREFIX,
    encode_source_path,
    load_manifest,
    load_roots,
    resolve_source_path,
    save_manifest,
    save_roots,
    valid_root_name,
)

_LOG = logging.getLogger(__name__)

AUTO_VIEW_DIRNAME = "view-recognition"
AUTO_VIEW_MANIFEST = "manifest.json"
#: Share of studies routed to ``val``; decided per study so clips of one
#: examination never straddle train/val (leakage guard).
AUTO_VIEW_VAL_PERCENT = 15
#: Environment override (tests / portable setups); wins over the profile.
AUTO_VIEW_ENV = "SONOFORGE_AUTO_VIEW_DIR"


# ── location ────────────────────────────────────────────────────────────


def auto_view_directory() -> Path | None:
    """Configured Auto-view folder, or ``None`` when no valid folder exists.

    Read on every call (cheap, tiny JSON), so a changed setting applies at once.
    The folder must be absolute and outside any Git checkout, like the archive.
    """
    from echo_personal_tool.infrastructure.local_ml_storage import external_path, load_settings

    value = os.environ.get(AUTO_VIEW_ENV, "")
    try:
        if not value:
            settings = load_settings()
            value = str(settings.get("auto_view_directory") or "")
            if not value:
                value = str(Path(str(settings["directory"])) / AUTO_VIEW_DIRNAME)
        return external_path(Path(value))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        return None


def default_auto_view_directory(archive_directory: Path) -> Path:
    return archive_directory / AUTO_VIEW_DIRNAME


def directory_from(text: str, archive_directory: str) -> Path:
    """Folder the desk works on: explicit field, else ``<archive>/view-recognition``.

    Raises :class:`ValueError` unless the result is absolute and outside Git.
    """
    from echo_personal_tool.infrastructure.local_ml_storage import external_path

    value = text.strip() or str(default_auto_view_directory(Path(archive_directory.strip())))
    return external_path(Path(value))


def manifest_path(directory: Path) -> Path:
    return directory / AUTO_VIEW_MANIFEST


def auto_view_split(study_uid: str) -> str:
    """Deterministic per-study split (stable across sessions and machines)."""
    bucket = int(hashlib.sha256(study_uid.encode("utf-8")).hexdigest(), 16) % 100
    return "val" if bucket < AUTO_VIEW_VAL_PERCENT else "train"


def _load(directory: Path) -> ViewRecognitionManifest:
    path = manifest_path(directory)
    return load_manifest(path) if path.is_file() else ViewRecognitionManifest(samples=())


def _require(directory: Path | None) -> Path:
    if directory is None:
        raise ValueError("auto_view_directory_unavailable")
    return directory


# ── writes ──────────────────────────────────────────────────────────────


def record(material: ConfirmedMaterial, directory: Path | None = None) -> ViewRecognitionSample | None:
    """Add/replace the clip; ``UNKNOWN`` removes it (the user un-labelled it).

    Writing is a human confirmation, so ``view_source`` is always ``"manual"``.
    A model prediction is never written as ground truth.
    """
    target = _require(directory or auto_view_directory())
    manifest = _load(target)
    others = tuple(s for s in manifest.samples if s.sample_id != material.clip_uid)
    view = canonicalize_view(material.view)
    if view == UNKNOWN_VIEW:
        if len(others) != len(manifest.samples):
            save_manifest(manifest_path(target), replace(manifest, samples=others))
        return None
    if material.instance_path is None:
        raise ValueError("material_has_no_source_file")
    sample = ViewRecognitionSample(
        sample_id=material.clip_uid,
        source_path=encode_source_path(material.instance_path, target, load_roots(target)),
        view=view,
        split=auto_view_split(material.study_uid),
        metadata=ViewSampleMetadata(
            study_uid=material.study_uid,
            series_uid=material.series_uid,
            sop_instance_uid=material.sop_instance_uid,
            view_source="manual",
        ),
    )
    save_manifest(manifest_path(target), replace(manifest, samples=(*others, sample)))
    return sample


def remove(directory: Path, sample_ids: set[str]) -> int:
    manifest = _load(directory)
    kept = tuple(s for s in manifest.samples if s.sample_id not in sample_ids)
    removed = len(manifest.samples) - len(kept)
    if removed:
        save_manifest(manifest_path(directory), replace(manifest, samples=kept))
    return removed


def relabel(directory: Path, sample_ids: set[str], view: str) -> int:
    """Change the view of existing rows; ``UNKNOWN`` removes them."""
    canonical = canonicalize_view(view)
    if canonical == UNKNOWN_VIEW:
        return remove(directory, sample_ids)
    manifest = _load(directory)
    changed = 0
    samples = []
    for sample in manifest.samples:
        if sample.sample_id in sample_ids and sample.view != canonical:
            meta = sample.metadata or ViewSampleMetadata()
            sample = replace(sample, view=canonical, metadata=replace(meta, view_source="manual"))
            changed += 1
        samples.append(sample)
    if changed:
        save_manifest(manifest_path(directory), replace(manifest, samples=tuple(samples)))
    return changed


# ── roots / relocation ──────────────────────────────────────────────────


def roots(directory: Path) -> dict[str, Path]:
    return load_roots(directory)


def set_roots(directory: Path, mapping: dict[str, Path]) -> None:
    """Persist the machine-local root map (absolute folders only)."""
    for name, folder in mapping.items():
        if not valid_root_name(name) or not folder.is_absolute():
            raise ValueError("invalid_root")
    save_roots(directory, mapping)


def rebase_to_roots(directory: Path) -> int:
    """Rewrite existing (resolvable) rows into ``@root/…`` form where possible."""
    manifest = _load(directory)
    mapping = load_roots(directory)
    if not mapping:
        return 0
    changed = 0
    samples = []
    for sample in manifest.samples:
        try:
            current = resolve_source_path(sample.source_path, directory, mapping)
        except KeyError:
            samples.append(sample)
            continue
        encoded = encode_source_path(current, directory, mapping)
        if encoded != sample.source_path and encoded.startswith(ROOT_PREFIX):
            sample = replace(sample, source_path=encoded)
            changed += 1
        samples.append(sample)
    if changed:
        save_manifest(manifest_path(directory), replace(manifest, samples=tuple(samples)))
    return changed


def _exists(sample: ViewRecognitionSample, directory: Path, mapping: dict[str, Path]) -> bool:
    try:
        return resolve_source_path(sample.source_path, directory, mapping).is_file()
    except KeyError:
        return False


def relocate_missing(
    directory: Path, search_dir: Path, *, cancelled: Callable[[], bool] | None = None
) -> dict[str, int]:
    """Re-find moved clips by SOP Instance UID under ``search_dir``."""
    from echo_personal_tool.infrastructure.dicom_uid_index import index_sop_uids

    manifest = _load(directory)
    mapping = load_roots(directory)
    missing = {
        (s.metadata.sop_instance_uid if s.metadata and s.metadata.sop_instance_uid else s.sample_id): s.sample_id
        for s in manifest.samples
        if not _exists(s, directory, mapping)
    }
    if not missing:
        return {"fixed": 0, "missing": 0}
    found = index_sop_uids(search_dir, missing, cancelled=cancelled)
    by_sample = {missing[uid]: path for uid, path in found.items()}
    samples = tuple(
        replace(s, source_path=encode_source_path(by_sample[s.sample_id], directory, mapping))
        if s.sample_id in by_sample
        else s
        for s in manifest.samples
    )
    if by_sample:
        save_manifest(manifest_path(directory), replace(manifest, samples=samples))
    return {"fixed": len(by_sample), "missing": len(missing) - len(by_sample)}


# ── read model for the workbench ────────────────────────────────────────


def short_id(sample_id: str) -> str:
    """Display handle: never show raw UIDs or paths in the desk table."""
    return hashlib.sha256(sample_id.encode("utf-8")).hexdigest()[:10]


def inventory(directory: Path) -> dict[str, Any]:
    """Counts, class coverage and per-row status; no paths or UIDs exposed."""
    manifest = _load(directory)
    mapping = load_roots(directory)
    rows = []
    for sample in manifest.samples:
        kind = (
            "root"
            if sample.source_path.startswith(ROOT_PREFIX)
            else ("absolute" if Path(sample.source_path).is_absolute() else "relative")
        )
        rows.append(
            {
                "sample_id": sample.sample_id,
                "handle": short_id(sample.sample_id),
                "view": sample.view,
                "split": sample.split,
                "exists": _exists(sample, directory, mapping),
                "location": kind,
                "study": short_id(sample.metadata.study_uid) if sample.metadata and sample.metadata.study_uid else "",
            }
        )
    per_view = Counter(row["view"] for row in rows)
    per_split = {split: Counter(r["view"] for r in rows if r["split"] == split) for split in SPLIT_NAMES}
    return {
        "directory_ready": True,
        "rows": rows,
        "total": len(rows),
        "missing": sum(1 for r in rows if not r["exists"]),
        "studies": len({r["study"] for r in rows if r["study"]}),
        "per_view": dict(per_view),
        "per_split": {k: dict(v) for k, v in per_split.items()},
        "uncovered": [v for v in TTE_STANDARD_VIEWS if per_view.get(v, 0) == 0],
        "roots": {k: str(v) for k, v in mapping.items()},
    }


__all__ = [
    "AUTO_VIEW_DIRNAME",
    "AUTO_VIEW_ENV",
    "AUTO_VIEW_MANIFEST",
    "AUTO_VIEW_VAL_PERCENT",
    "auto_view_directory",
    "auto_view_split",
    "default_auto_view_directory",
    "directory_from",
    "inventory",
    "manifest_path",
    "rebase_to_roots",
    "record",
    "relabel",
    "relocate_missing",
    "remove",
    "roots",
    "set_roots",
    "short_id",
]
