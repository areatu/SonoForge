"""Contour-level accuracy metrics in millimetres (pure domain).

Dice/IoU score a *rasterised* region: they are dominated by the large interior
of a chamber, barely notice a wall drawn 3 mm too far out, and say nothing
about where along the border the error sits. The metrics here compare the two
borders directly, in physical units:

* **point-to-curve distance** — for every point of one closed contour, the
  shortest distance to the *segments* of the other (not to its vertices, so a
  sparse expert polygon is not penalised for its point spacing). Reported
  symmetrically (both directions pooled = mean surface distance), as median,
  95th percentile and maximum (Hausdorff).
* **self-intersection** — a crossed polygon has an undefined area, so
  every area/volume derived from it is unreliable; it must be counted, not
  silently filled.
* **area ratio** — predicted/expert polygon area; a systematic ratio > 1 at
  end-systole (over-enclosure) inflates ESV and lowers EF even when the
  distance metrics look good.

Coordinates are ``(x, y)`` pixels; ``pixel_spacing`` is ``(row_mm, col_mm)``
as everywhere else in the app (y scaled by row, x by column spacing).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

Point = tuple[float, float]

#: Arc-length samples per contour before measuring, so dense and sparse
#: polygons are compared on equal footing.
DEFAULT_SAMPLES = 256


@dataclass(frozen=True)
class ContourDistance:
    """Symmetric border distances between a predicted and an expert contour."""

    mean: float
    median: float
    p95: float
    hausdorff: float
    #: Median of the one-directional prediction→expert distances (the
    #: localisation error of the predicted points alone).
    pred_to_gold_median: float
    #: ``"mm"`` when pixel spacing was available, otherwise ``"px"``.
    unit: str


def _as_array(points: Sequence[Sequence[float]]) -> np.ndarray:
    array = np.asarray(points, dtype=np.float64)
    if array.ndim != 2 or array.shape[1] != 2 or array.shape[0] < 3:
        msg = "contour needs at least 3 (x, y) points"
        raise ValueError(msg)
    return array


def _scaled(points: np.ndarray, pixel_spacing: tuple[float, float] | None) -> np.ndarray:
    if pixel_spacing is None:
        return points
    row_mm, col_mm = pixel_spacing
    return np.asarray(points * np.array([col_mm, row_mm], dtype=np.float64))


def resample_closed(points: np.ndarray, samples: int = DEFAULT_SAMPLES) -> np.ndarray:
    """Resample a closed polygon to ``samples`` points equally spaced by arc length."""
    closed = np.vstack([points, points[:1]])
    seg = np.linalg.norm(np.diff(closed, axis=0), axis=1)
    total = float(seg.sum())
    if total <= 0.0:
        return np.repeat(points[:1], samples, axis=0)
    cumulative = np.concatenate([[0.0], np.cumsum(seg)])
    targets = np.linspace(0.0, total, samples, endpoint=False)
    xs = np.interp(targets, cumulative, closed[:, 0])
    ys = np.interp(targets, cumulative, closed[:, 1])
    return np.column_stack([xs, ys])


def point_to_curve_distances(points: np.ndarray, curve: np.ndarray) -> np.ndarray:
    """Distance from each point to the nearest segment of the closed ``curve``."""
    start = curve
    end = np.roll(curve, -1, axis=0)
    direction = end - start
    length_sq = np.einsum("ij,ij->i", direction, direction)
    length_sq = np.where(length_sq == 0.0, 1.0, length_sq)
    rel = points[:, None, :] - start[None, :, :]
    t = np.clip(np.einsum("pij,ij->pi", rel, direction) / length_sq[None, :], 0.0, 1.0)
    nearest = start[None, :, :] + t[..., None] * direction[None, :, :]
    distances = np.linalg.norm(points[:, None, :] - nearest, axis=2)
    result: np.ndarray = distances.min(axis=1)
    return result


def contour_distance(
    predicted: Sequence[Sequence[float]],
    expert: Sequence[Sequence[float]],
    *,
    pixel_spacing: tuple[float, float] | None = None,
    samples: int = DEFAULT_SAMPLES,
) -> ContourDistance:
    """Symmetric border distances between two closed contours."""
    pred = _scaled(_as_array(predicted), pixel_spacing)
    gold = _scaled(_as_array(expert), pixel_spacing)
    pred_samples = resample_closed(pred, samples)
    gold_samples = resample_closed(gold, samples)
    forward = point_to_curve_distances(pred_samples, gold)
    backward = point_to_curve_distances(gold_samples, pred)
    pooled = np.concatenate([forward, backward])
    return ContourDistance(
        mean=float(pooled.mean()),
        median=float(np.median(pooled)),
        p95=float(np.percentile(pooled, 95)),
        hausdorff=float(max(forward.max(), backward.max())),
        pred_to_gold_median=float(np.median(forward)),
        unit="mm" if pixel_spacing is not None else "px",
    )


def polygon_area(points: Sequence[Sequence[float]], *, pixel_spacing: tuple[float, float] | None = None) -> float:
    """Unsigned shoelace area (px² or mm²)."""
    array = _scaled(_as_array(points), pixel_spacing)
    x = array[:, 0]
    y = array[:, 1]
    return float(abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))) / 2.0)


def area_ratio(predicted: Sequence[Sequence[float]], expert: Sequence[Sequence[float]]) -> float | None:
    """Predicted/expert polygon area, or ``None`` for a degenerate expert polygon."""
    gold_area = polygon_area(expert)
    if gold_area <= 0.0:
        return None
    return polygon_area(predicted) / gold_area


def _orientation(a: Point, b: Point, c: Point) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_cross(p1: Point, p2: Point, q1: Point, q2: Point) -> bool:
    d1 = _orientation(q1, q2, p1)
    d2 = _orientation(q1, q2, p2)
    d3 = _orientation(p1, p2, q1)
    d4 = _orientation(p1, p2, q2)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and 0.0 not in (d1, d2, d3, d4)


def polygon_self_intersects(points: Sequence[Sequence[float]]) -> bool:
    """True when two non-adjacent edges of the closed polygon properly cross."""
    pts: list[Point] = [(float(p[0]), float(p[1])) for p in points]
    n = len(pts)
    if n < 4:
        return False
    edges = [(pts[i], pts[(i + 1) % n]) for i in range(n)]
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue  # first and last edge share the closing vertex
            if _segments_cross(edges[i][0], edges[i][1], edges[j][0], edges[j][1]):
                return True
    return False


def closed_expert_polygon(
    points: Sequence[Sequence[float]],
    mitral_annulus: Sequence[Sequence[float]] | None,
) -> list[Point]:
    """Close an expert open arc with its annulus chord, mirroring ``Contour``.

    Gold LV/LA frames store an open arc from one annulus hinge to the other;
    when the annulus is recorded, its endpoints are appended so both contours
    are compared as the same closed cavity outline.
    """
    closed: list[Point] = [(float(p[0]), float(p[1])) for p in points]
    if mitral_annulus is not None and len(mitral_annulus) == 2:
        for hinge in (mitral_annulus[1], mitral_annulus[0]):
            candidate = (float(hinge[0]), float(hinge[1]))
            if not closed or math.dist(candidate, closed[-1]) > 1e-6:
                closed.append(candidate)
        if len(closed) > 1 and math.dist(closed[0], closed[-1]) <= 1e-6:
            closed.pop()
    return closed
