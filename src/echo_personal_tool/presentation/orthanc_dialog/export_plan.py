"""Planning the short-path directory layout for exported Orthanc sessions.

Maps every cached ``.dcm`` instance under ``session_dir`` to
``Instance/<study #>/<short-sop>.dcm`` (or directly under ``target_dir``
when already named ``Instance``), resolving short-name collisions with
deterministic ``-N`` suffixes so Windows paths stay well below MAX_PATH.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path


def plan_session_export(
    session_dir: Path,
    target_dir: Path,
    *,
    sop_uid_for: Callable[[Path], str],
) -> list[tuple[Path, Path]]:
    export_root = target_dir if target_dir.name.casefold() == "instance" else target_dir / "Instance"
    export_root.mkdir(parents=True, exist_ok=True)
    plan: list[tuple[Path, Path]] = []
    study_dirs = sorted(path for path in session_dir.iterdir() if path.is_dir())
    for study_index, study_dir in enumerate(study_dirs, start=1):
        study_target = export_root / str(study_index)
        files = sorted(path for path in study_dir.rglob("*") if path.is_file() and path.suffix.lower() == ".dcm")
        if not files:
            continue
        study_target.mkdir(parents=True, exist_ok=True)
        used_names: set[str] = set()
        for dcm_file in files:
            sop_uid = sop_uid_for(dcm_file) or dcm_file.stem
            short_stem = re.sub(r"[^A-Za-z0-9._-]", "_", sop_uid[-5:]).strip(" .") or "image"
            candidate = f"{short_stem}.dcm"
            ordinal = 2
            while candidate.casefold() in used_names or (study_target / candidate).exists():
                candidate = f"{short_stem}-{ordinal}.dcm"
                ordinal += 1
            used_names.add(candidate.casefold())
            plan.append((dcm_file, study_target / candidate))
    return plan
