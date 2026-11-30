"""Header-only SOP Instance UID index of a folder tree (relocation helper).

Used to re-find clips of a labelled corpus after the studies were moved: the
corpus keeps the DICOM identity of every sample, so a moved file is found by
UID, not by its old path. Pixel data is never read; files that are not DICOM
(or are unreadable) are skipped silently.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from pathlib import Path

#: Upper bound for one scan so a mistaken root (e.g. a whole drive) stays bounded.
MAX_FILES = 200_000


def _sop_uid(path: Path) -> str:
    import pydicom
    from pydicom.errors import InvalidDicomError

    try:
        dataset = pydicom.dcmread(path, stop_before_pixels=True, specific_tags=["SOPInstanceUID"])
    except (InvalidDicomError, OSError, ValueError, TypeError, AttributeError, EOFError, KeyError):
        return ""
    return str(getattr(dataset, "SOPInstanceUID", "") or "")


def index_sop_uids(
    directory: Path,
    wanted: Iterable[str] | None = None,
    *,
    cancelled: Callable[[], bool] | None = None,
    max_files: int = MAX_FILES,
) -> dict[str, Path]:
    """Map SOP Instance UID → file for DICOM files under ``directory``.

    With ``wanted`` the scan stops as soon as every requested UID was found.
    """
    targets = set(wanted) if wanted is not None else None
    found: dict[str, Path] = {}
    scanned = 0
    for path in directory.rglob("*"):
        if cancelled is not None and cancelled():
            break
        if not path.is_file() or path.is_symlink():
            continue
        scanned += 1
        if scanned > max_files:
            break
        uid = _sop_uid(path)
        if not uid or (targets is not None and uid not in targets):
            continue
        found.setdefault(uid, path)
        if targets is not None and targets.issubset(found):
            break
    return found


__all__ = ["MAX_FILES", "index_sop_uids"]
