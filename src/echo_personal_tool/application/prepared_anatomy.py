"""Bounded teaching sidecars and in-memory edits; never measurement or AI input.

A prepared JSON sidecar binds to one local clip by SHA-256 and image size.
Only explicit, zero-based frames are rendered. No patient text is accepted.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

STRUCTURES = ("lv", "la", "rv", "ra", "lv_wall", "aorta")
VIEWS = ("A4C", "A2C", "A3C", "PLAX", "PSAX", "SUBCOSTAL")
POSITIONS = ("left_lateral", "supine", "subcostal", "other")
SMOOTHING_DIVISIONS = 5
MAX_SMOOTHING_LEVEL = SMOOTHING_DIVISIONS - 1
MAX_LABEL_CHARS = 64
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_MEDIA_BYTES = 1024 * 1024 * 1024


class AnnotationError(ValueError):
    """Sidecar cannot be safely rendered on the currently open clip."""


@dataclass(frozen=True)
class Shape:
    structure: str
    points: tuple[tuple[float, float], ...]
    label: str | None = None


@dataclass(frozen=True)
class Annotation:
    source_sha256: str
    width: int
    height: int
    view: str
    position: str
    frames: dict[int, tuple[Shape, ...]]


def _validate_shape_label(raw_label: Any) -> str | None:
    if raw_label is None:
        return None
    if not isinstance(raw_label, str) or len(raw_label) > MAX_LABEL_CHARS:
        raise AnnotationError("Invalid shape label")
    if any(ord(ch) < 32 for ch in raw_label):
        raise AnnotationError("Shape label must not contain control characters")
    return raw_label.strip()


def parse_annotation(raw: Any) -> Annotation:
    """Validate a teaching manifest and bind it to its source digest."""
    envelope = _annotation_envelope(raw)
    frames = _annotation_frames(envelope["frames"])
    return Annotation(
        envelope["digest"],
        envelope["width"],
        envelope["height"],
        envelope["view"],
        envelope["position"],
        frames,
    )


def _annotation_envelope(raw: Any) -> dict[str, Any]:
    """The manifest's own fields: version, digest, display size, view and position."""
    required_keys = {"version", "source_sha256", "width", "height", "view", "frames"}
    allowed_keys = required_keys | {"position"}
    if not isinstance(raw, dict) or not (required_keys <= set(raw) <= allowed_keys):
        raise AnnotationError("Invalid teaching manifest fields")
    if type(raw["version"]) is not int or raw["version"] != 1:
        raise AnnotationError("Unsupported teaching manifest version")
    digest = raw["source_sha256"]
    if not isinstance(digest, str) or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise AnnotationError("Invalid source digest")
    width, height = raw["width"], raw["height"]
    if any(type(n) is not int or not 16 <= n <= 8192 for n in (width, height)):
        raise AnnotationError("Invalid image dimensions")
    view = raw["view"]
    position = raw.get("position", "other")
    if not isinstance(view, str) or view not in VIEWS or not isinstance(position, str) or position not in POSITIONS:
        raise AnnotationError("Unknown view or position")
    return {
        "digest": digest,
        "width": width,
        "height": height,
        "view": view,
        "position": position,
        "frames": raw["frames"],
    }


def _annotation_frames(frames: Any) -> dict[int, tuple[Shape, ...]]:
    """Frame index -> shapes, with the whole document refused on any bad entry."""
    if not isinstance(frames, dict) or len(frames) > 2000:
        raise AnnotationError("Invalid frames")
    parsed: dict[int, tuple[Shape, ...]] = {}
    for index, shapes in frames.items():
        frame_index = _frame_index(index)
        parsed[frame_index] = _frame_shapes(shapes)
    return parsed


def _frame_index(index: Any) -> int:
    """A canonical decimal frame number: no zero padding, no signs, ASCII only."""
    if (
        not isinstance(index, str)
        or not 1 <= len(index) <= 7
        or not index.isascii()
        or not index.isdecimal()
        or index != str(int(index))
    ):
        raise AnnotationError("Invalid frame index")
    if int(index) > 1_000_000:
        raise AnnotationError("Invalid frame content")
    return int(index)


def _frame_shapes(shapes: Any) -> tuple[Shape, ...]:
    if not isinstance(shapes, list) or len(shapes) > len(STRUCTURES):
        raise AnnotationError("Invalid frame content")
    seen: set[str] = set()
    return tuple(_frame_shape(entry, seen) for entry in shapes)


def _frame_shape(entry: Any, seen: set[str]) -> Shape:
    """One structure in one frame; a structure may appear only once per frame."""
    if not isinstance(entry, dict) or not ({"id", "points"} <= set(entry) <= {"id", "points", "label"}):
        raise AnnotationError("Invalid structure")
    name, vertices = entry["id"], entry["points"]
    if not isinstance(name, str) or name not in STRUCTURES or name in seen:
        raise AnnotationError("Unknown or repeated structure")
    seen.add(name)
    coords = _polygon_points(vertices)
    custom_label = _validate_shape_label(entry["label"]) if "label" in entry else None
    return Shape(name, coords, custom_label)


def _polygon_points(vertices: Any) -> tuple[tuple[float, float], ...]:
    """A 3-512 vertex polygon in normalized, finite image coordinates."""
    if not isinstance(vertices, list) or not 3 <= len(vertices) <= 512:
        raise AnnotationError("Invalid polygon")
    return tuple(_polygon_point(point) for point in vertices)


def _polygon_point(point: Any) -> tuple[float, float]:
    if (
        not isinstance(point, list)
        or len(point) != 2
        or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in point)
    ):
        raise AnnotationError("Coordinates must be normalized and finite")
    return (float(point[0]), float(point[1]))


def load_annotation(path: Path) -> Annotation:
    try:
        with path.open("rb") as stream:
            payload = stream.read(MAX_JSON_BYTES + 1)
        if len(payload) > MAX_JSON_BYTES:
            raise AnnotationError("Annotation too large")
        return parse_annotation(json.loads(payload.decode("utf-8")))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise AnnotationError("Cannot read annotation") from exc


def fingerprint_source(source: Path) -> tuple[str, tuple[int, int, int, int, int]]:
    """Hash the actual clip bytes, not pixels (one-time operation)."""
    try:
        before = source.stat()
        if before.st_size > MAX_MEDIA_BYTES or not source.is_file():
            raise AnnotationError("Source missing or too large")
        digest = hashlib.sha256()
        total = 0
        with source.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                total += len(block)
                if total > MAX_MEDIA_BYTES:
                    raise AnnotationError("Source too large")
                digest.update(block)
        after = source.stat()
    except OSError as exc:
        raise AnnotationError("Cannot read source") from exc
    identity = (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns)
    before_identity = (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns)
    if before_identity != identity or total != after.st_size:
        raise AnnotationError("Source changed while hashing")
    return digest.hexdigest(), identity


def bind_to_source(
    annotation: Annotation, source: Path, image_size: tuple[int, int] | None
) -> tuple[int, int, int, int, int]:
    """Check the selected file once, on explicit load (not during playback)."""
    if image_size != (annotation.height, annotation.width):
        raise AnnotationError("Image size mismatch")
    digest, identity = fingerprint_source(source)
    if digest != annotation.source_sha256:
        raise AnnotationError("Source content does not match annotation")
    return identity


def create_annotation(
    source: Path, image_size: tuple[int, int], view: str, position: str = "other"
) -> tuple[Annotation, tuple[int, int, int, int, int]]:
    height, width = image_size
    digest, identity = fingerprint_source(source)
    annotation = parse_annotation(
        {
            "version": 1,
            "source_sha256": digest,
            "width": width,
            "height": height,
            "view": view,
            "position": position,
            "frames": {},
        }
    )
    return annotation, identity


def replace_shape(annotation: Annotation, frame: int, shape: Shape | None, structure: str) -> Annotation:
    """Replace just one structure of one explicit frame; no measured-contour DTOs."""
    if frame < 0 or frame > 1_000_000 or structure not in STRUCTURES:
        raise AnnotationError("Invalid teaching frame or structure")
    frames = dict(annotation.frames)
    existing = next((entry for entry in frames.get(frame, ()) if entry.structure == structure), None)
    shapes = [entry for entry in frames.get(frame, ()) if entry.structure != structure]
    if shape is not None:
        if shape.structure != structure:
            raise AnnotationError("Structure mismatch")
        preserved_label = existing.label if (shape.label is None and existing is not None) else shape.label
        shapes.append(Shape(shape.structure, shape.points, _validate_shape_label(preserved_label)))
    if shapes:
        frames[frame] = tuple(shapes)
    else:
        frames.pop(frame, None)
    result = Annotation(
        annotation.source_sha256, annotation.width, annotation.height, annotation.view, annotation.position, frames
    )
    parse_annotation(annotation_to_dict(result))  # same rules as imported sidecars
    return result


def update_shape_label(annotation: Annotation, frame: int, structure: str, label: str | None) -> Annotation:
    """Set, customize, or delete (``label=""``) the display label of one zone."""
    if frame < 0 or frame > 1_000_000 or structure not in STRUCTURES:
        raise AnnotationError("Invalid teaching frame or structure")
    validated = _validate_shape_label(label)
    frames = dict(annotation.frames)
    current = frames.get(frame, ())
    if not any(entry.structure == structure for entry in current):
        raise AnnotationError("Structure not present on frame")
    frames[frame] = tuple(
        Shape(entry.structure, entry.points, validated) if entry.structure == structure else entry for entry in current
    )
    result = Annotation(
        annotation.source_sha256, annotation.width, annotation.height, annotation.view, annotation.position, frames
    )
    parse_annotation(annotation_to_dict(result))
    return result


def _shape_to_dict(shape: Shape) -> dict[str, Any]:
    payload: dict[str, Any] = {"id": shape.structure, "points": [list(point) for point in shape.points]}
    if shape.label is not None:
        payload["label"] = shape.label
    return payload


def annotation_to_dict(annotation: Annotation) -> dict:
    return {
        "version": 1,
        "source_sha256": annotation.source_sha256,
        "width": annotation.width,
        "height": annotation.height,
        "view": annotation.view,
        "position": annotation.position,
        "frames": {
            str(frame): [_shape_to_dict(shape) for shape in shapes]
            for frame, shapes in sorted(annotation.frames.items())
        },
    }


def save_annotation(annotation: Annotation, path: Path) -> None:
    """Explicit atomic export only; never write into the study or session."""
    data = annotation_to_dict(annotation)
    parse_annotation(data)
    payload = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    if len(payload) > MAX_JSON_BYTES:
        raise AnnotationError("Annotation too large")
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb", dir=path.parent, prefix=".teaching-", suffix=".tmp", delete=False
        ) as stream:
            temporary = stream.name
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError as exc:
        raise AnnotationError("Cannot save annotation") from exc
    finally:
        if temporary is not None and os.path.exists(temporary):
            os.unlink(temporary)


_SMOOTHING_SAMPLE_COUNT = 192
_SMOOTHING_SIGMAS: dict[int, float] = {
    1: 2.0,
    2: 4.5,
    3: 8.5,
    4: 15.0,
}


def _signed_polygon_area_pts(pts: Sequence[tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    total = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        total += x0 * y1 - x1 * y0
    return 0.5 * total


def smooth_closed_contour(
    points: Sequence[tuple[float, float]],
    level: int,
) -> tuple[tuple[float, float], ...]:
    """Non-destructive closed-loop contour smoothing across 5 divisions (0..4).

    ``level == 0`` returns the exact original vertices untouched (zero smoothing).
    ``level`` in ``1..4`` uniformly resamples the closed perimeter by arc length
    and applies a periodic Gaussian kernel with monotonically increasing
    ``sigma`` (strictly low-pass with zero passband overshoot, so higher levels
    never introduce ripples or noise) while preserving enclosed area.
    """
    clamped_level = max(0, min(MAX_SMOOTHING_LEVEL, int(level)))
    pts = [(float(x), float(y)) for x, y in points]
    if clamped_level == 0 or len(pts) < 3:
        return tuple(pts)
    if len(pts) > 3 and math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1]) < 1e-9:
        pts = pts[:-1]
    if len(pts) < 3:
        return tuple((float(x), float(y)) for x, y in points)

    n = len(pts)
    cum_arc = [0.0]
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cum_arc.append(cum_arc[-1] + math.hypot(x1 - x0, y1 - y0))
    perimeter = cum_arc[-1]
    if perimeter <= 1e-12:
        return tuple(pts)

    closed = [*pts, pts[0]]
    sampled: list[tuple[float, float]] = []
    seg_idx = 0
    for k in range(_SMOOTHING_SAMPLE_COUNT):
        target_s = (k * perimeter) / _SMOOTHING_SAMPLE_COUNT
        while seg_idx + 1 < n and cum_arc[seg_idx + 1] < target_s:
            seg_idx += 1
        seg_len = cum_arc[seg_idx + 1] - cum_arc[seg_idx]
        t = (target_s - cum_arc[seg_idx]) / seg_len if seg_len > 1e-12 else 0.0
        x0, y0 = closed[seg_idx]
        x1, y1 = closed[seg_idx + 1]
        sampled.append((x0 + t * (x1 - x0), y0 + t * (y1 - y0)))

    orig_area = abs(_signed_polygon_area_pts(sampled))
    sigma = _SMOOTHING_SIGMAS[clamped_level]
    radius = min(_SMOOTHING_SAMPLE_COUNT // 2, max(3, int(math.ceil(4.0 * sigma))))
    weights = [math.exp(-0.5 * (offset / sigma) ** 2) for offset in range(-radius, radius + 1)]
    weight_sum = sum(weights)
    weights = [w / weight_sum for w in weights]

    smoothed: list[tuple[float, float]] = []
    for idx in range(_SMOOTHING_SAMPLE_COUNT):
        sx = 0.0
        sy = 0.0
        for w, offset in zip(weights, range(-radius, radius + 1)):
            px, py = sampled[(idx + offset) % _SMOOTHING_SAMPLE_COUNT]
            sx += w * px
            sy += w * py
        smoothed.append((sx, sy))

    smooth_area = abs(_signed_polygon_area_pts(smoothed))
    if orig_area > 1e-12 and smooth_area > 1e-12 and smooth_area < orig_area:
        scale = min(1.35, math.sqrt(orig_area / smooth_area))
        cx = sum(x for x, _ in smoothed) / _SMOOTHING_SAMPLE_COUNT
        cy = sum(y for _, y in smoothed) / _SMOOTHING_SAMPLE_COUNT
        smoothed = [(cx + (x - cx) * scale, cy + (y - cy) * scale) for x, y in smoothed]

    return tuple((min(1.0, max(0.0, x)), min(1.0, max(0.0, y))) for x, y in smoothed)


def _point_in_polygon(px: float, py: float, poly: Sequence[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > py) != (yj > py):
            x_intersect = (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi
            if px < x_intersect:
                inside = not inside
        j = i
    return inside


def _min_dist_sq_to_edges(px: float, py: float, poly: Sequence[tuple[float, float]]) -> float:
    best = float("inf")
    n = len(poly)
    for i in range(n):
        x0, y0 = poly[i]
        x1, y1 = poly[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        denom = dx * dx + dy * dy
        if denom <= 1e-18:
            dist_sq = (px - x0) ** 2 + (py - y0) ** 2
        else:
            t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / denom))
            proj_x, proj_y = x0 + t * dx, y0 + t * dy
            dist_sq = (px - proj_x) ** 2 + (py - proj_y) ** 2
        if dist_sq < best:
            best = dist_sq
    return best


def zone_label_anchor(points: Sequence[tuple[float, float]]) -> tuple[float, float]:
    """Interior anchor point (pole of inaccessibility) so crescent labels stay on-zone."""
    if not points:
        return (0.5, 0.5)
    mean_x = sum(px for px, _ in points) / len(points)
    mean_y = sum(py for _, py in points) / len(points)
    if len(points) < 3:
        return (mean_x, mean_y)

    xs = [px for px, _ in points]
    ys = [py for _, py in points]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x, span_y = max_x - min_x, max_y - min_y
    if span_x <= 1e-6 or span_y <= 1e-6:
        return (mean_x, mean_y)

    candidates: list[tuple[float, float]] = [(mean_x, mean_y)]
    grid = 10
    for gx in range(1, grid):
        cx = min_x + span_x * (gx / grid)
        for gy in range(1, grid):
            cy = min_y + span_y * (gy / grid)
            candidates.append((cx, cy))

    best_pt: tuple[float, float] | None = None
    best_score = -1.0
    for cx, cy in candidates:
        if _point_in_polygon(cx, cy, points):
            score = _min_dist_sq_to_edges(cx, cy, points)
            if score > best_score:
                best_score = score
                best_pt = (cx, cy)
    return best_pt if best_pt is not None else (mean_x, mean_y)
