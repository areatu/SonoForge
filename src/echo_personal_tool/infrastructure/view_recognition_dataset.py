"""View-recognition dataset loading (infrastructure).

Loads a :class:`ViewRecognitionManifest` and turns it into an indexable dataset
of ``(clip, label)`` pairs. Frame decoding is injected as a ``ClipProvider`` so
the dataset is testable with synthetic clips and can be wired to DICOM / video
readers (see :func:`build_dicom_clip_provider`) without changing the core.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from echo_personal_tool.domain.models.view_recognition import (
    KNOWN_VIEWS,
    ViewRecognitionManifest,
    as_clip_array,
    clip_label_index,
)
from echo_personal_tool.domain.ports import IDicomReader

#: A callable that turns a source path into a stacked clip array.
ClipProvider = Callable[[str], np.ndarray]


def normalize_clip(clip: np.ndarray) -> np.ndarray:
    """Convert a clip to ``float32`` in ``[0, 1]`` for model input."""
    arr = np.asarray(clip, dtype=np.float32)
    if arr.size == 0:
        return arr
    lo = float(arr.min())
    hi = float(arr.max())
    if hi > lo:
        arr = (arr - lo) / (hi - lo)
    else:
        arr = np.zeros_like(arr)
    return arr


class ViewRecognitionDataset:
    """Indexable ``(clip, label)`` dataset built from a manifest."""

    def __init__(
        self,
        manifest: ViewRecognitionManifest,
        clip_provider: ClipProvider,
        *,
        views: Sequence[str] = KNOWN_VIEWS,
        split: str | None = None,
        normalize: bool = True,
    ) -> None:
        self._manifest = manifest
        self._provider = clip_provider
        self._views = tuple(views)
        self._normalize = normalize
        if split is None:
            self._samples = manifest.samples
        else:
            self._samples = tuple(s for s in manifest.samples if s.split == split)

    def __len__(self) -> int:
        return len(self._samples)

    def __getitem__(self, idx: int) -> tuple[np.ndarray, int]:
        sample = self._samples[idx]
        clip = self._provider(sample.source_path)
        if self._normalize:
            clip = normalize_clip(clip)
        return clip, clip_label_index(sample.view, self._views)

    def clips(self) -> Iterator[tuple[np.ndarray, int]]:
        for i in range(len(self)):
            yield self[i]


def load_manifest(path: str | Path) -> ViewRecognitionManifest:
    """Read a manifest JSON file into a :class:`ViewRecognitionManifest`."""
    with Path(path).open(encoding="utf-8") as handle:
        data: dict[str, Any] = __import__("json").load(handle)
    return ViewRecognitionManifest.from_dict(data)


def save_manifest(path: str | Path, manifest: ViewRecognitionManifest) -> None:
    """Persist a :class:`ViewRecognitionManifest` atomically next to ``load_manifest``."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.write_text(
        __import__("json").dumps(manifest.to_dict(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    temporary.replace(target)


# ── relocatable sources ────────────────────────────────────────────────
#
# ``source_path`` of a sample takes one of three forms:
#
# * ``@<root>/<relative>`` — relative to a *named data root*. The root → absolute
#   folder map is machine-specific and lives in ``roots.json`` beside the
#   manifest, so moving the studies means editing one line, not the corpus;
# * a relative path — resolved against the manifest directory;
# * an absolute path — legacy corpora, used as is.

ROOTS_FILENAME = "roots.json"
ROOT_PREFIX = "@"


def load_roots(manifest_dir: str | Path) -> dict[str, Path]:
    """Read the machine-local ``roots.json`` (missing/invalid file → no roots)."""
    path = Path(manifest_dir) / ROOTS_FILENAME
    try:
        data = __import__("json").loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    roots = data.get("roots", {}) if isinstance(data, dict) else {}
    if not isinstance(roots, dict):
        return {}
    return {str(k): Path(str(v)) for k, v in roots.items() if valid_root_name(str(k)) and str(v)}


def save_roots(manifest_dir: str | Path, roots: dict[str, Path]) -> None:
    for name in roots:
        if not valid_root_name(name):
            raise ValueError("invalid_root_name")
    target = Path(manifest_dir) / ROOTS_FILENAME
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = {"schema_version": 1, "roots": {k: str(v) for k, v in sorted(roots.items())}}
    temporary = target.with_name(f".{target.name}.tmp")
    temporary.write_text(__import__("json").dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    temporary.replace(target)


def valid_root_name(name: str) -> bool:
    return bool(name) and len(name) <= 64 and all(c.isalnum() or c in "-_." for c in name)


def resolve_source_path(source_path: str, manifest_dir: str | Path, roots: dict[str, Path] | None = None) -> Path:
    """Turn a manifest ``source_path`` into a local file path.

    Raises :class:`KeyError` for an ``@root`` that is not mapped on this machine.
    """
    if source_path.startswith(ROOT_PREFIX):
        name, _, rest = source_path[len(ROOT_PREFIX) :].partition("/")
        mapping = roots if roots is not None else load_roots(manifest_dir)
        return mapping[name] / rest
    path = Path(source_path)
    return path if path.is_absolute() else Path(manifest_dir) / path


def locate_source(source_path: str, manifest_dir: str | Path, roots: dict[str, Path] | None = None) -> Path:
    """:func:`resolve_source_path` plus a legacy fallback for consumers.

    Corpora built before relocatable sources may hold paths relative to the
    working directory of the build script; such a path is kept when it exists
    there and the manifest-relative candidate does not.
    """
    path = resolve_source_path(source_path, manifest_dir, roots)
    if not source_path.startswith(ROOT_PREFIX) and not path.exists():
        legacy = Path(source_path)
        if not legacy.is_absolute() and legacy.exists():
            return legacy
    return path


def encode_source_path(file_path: Path, manifest_dir: Path, roots: dict[str, Path]) -> str:
    """Best relocatable spelling of ``file_path``: deepest root, else manifest-relative."""
    import os

    resolved = file_path.resolve()
    best: tuple[int, str] | None = None
    for name, root in roots.items():
        try:
            relative = resolved.relative_to(root.resolve())
        except (ValueError, OSError):
            continue
        depth = len(root.resolve().parts)
        if best is None or depth > best[0]:
            best = (depth, f"{ROOT_PREFIX}{name}/{relative.as_posix()}")
    if best is not None:
        return best[1]
    try:
        return Path(os.path.relpath(resolved, manifest_dir.resolve())).as_posix()
    except ValueError:  # different drive on Windows — nothing relative exists
        return resolved.as_posix()


def build_dicom_clip_provider(
    reader: IDicomReader,
    *,
    n_frames: int = 8,
    root: str | Path | None = None,
    roots: dict[str, Path] | None = None,
) -> ClipProvider:
    """Build a provider that samples ``n_frames`` evenly across the whole clip.

    Using frames 0..n-1 biases the classifier towards the beginning of a cine,
    where the view is often still changing or the image is not representative.
    When the reader exposes ``read_metadata``, ``number_of_frames`` is used to
    spread the samples over the full acquisition; readers without metadata fall
    back to the first ``n_frames``.

    ``root`` is the manifest directory: it resolves relative ``source_path``
    entries and locates ``roots.json`` for ``@root/...`` entries (see
    :func:`resolve_source_path`). ``roots`` overrides that file. Absolute paths
    are unaffected.
    """
    base = Path(root) if root is not None else None
    mapping = roots if roots is not None else (load_roots(base) if base is not None else {})

    def provider(source_path: str) -> np.ndarray:
        if base is None and not source_path.startswith(ROOT_PREFIX):
            path = Path(source_path)
        else:
            path = locate_source(source_path, base or Path.cwd(), mapping)
        total = n_frames
        try:
            total = max(1, int(reader.read_metadata(path).number_of_frames))
        except (AttributeError, NotImplementedError, OSError, TypeError, ValueError):
            pass
        if n_frames <= 1 or total <= n_frames:
            indices = list(range(min(max(total, 1), max(n_frames, 1))))
        else:
            indices = [round(i * (total - 1) / (n_frames - 1)) for i in range(n_frames)]
        frames = [reader.read_pixels(path, frame_index=i) for i in indices]
        return as_clip_array(frames)

    return provider
