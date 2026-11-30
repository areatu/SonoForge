"""Per-frame border metrics and report sidecar shared by the LV/LA benches.

Pure metrics live in the domain
(:mod:`echo_personal_tool.domain.services.contour_metrics`,
:mod:`~echo_personal_tool.domain.services.ef_agreement`,
:mod:`~echo_personal_tool.domain.services.eval_limitations`); this module adds
the bench glue: rasterising for IoU/Dice, reading the scanner vendor from the
DICOM header and writing the ``*.summary.json`` sidecar next to the CSV.
"""

from __future__ import annotations

import json
import statistics
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np

from echo_personal_tool.domain.services.bench_metrics import mask_dice, mask_iou
from echo_personal_tool.domain.services.contour_metrics import (
    area_ratio,
    closed_expert_polygon,
    contour_distance,
    polygon_self_intersects,
)
from echo_personal_tool.domain.services.eval_limitations import Limitation


def _fill(points: Sequence[Sequence[float]], shape: tuple[int, int]) -> np.ndarray:
    import cv2

    mask = np.zeros(shape, dtype=np.uint8)
    pts = np.array(points, dtype=np.int32)
    if len(pts) >= 3:
        cv2.fillPoly(mask, [pts], 1)
    return mask


def frame_quality(
    predicted_closed: Sequence[Sequence[float]],
    gold_frame: Mapping[str, Any],
    shape: tuple[int, int],
    spacing: tuple[float, float] | None,
) -> dict[str, Any]:
    """Region and border metrics of one predicted contour against its gold frame.

    ``predicted_closed`` is the closed cavity outline
    (``Contour.closed_polygon_points()``); the gold open arc is closed with
    its annulus chord the same way before comparing borders.
    """
    gold_closed = closed_expert_polygon(gold_frame["points"], gold_frame.get("mitral_annulus"))
    pred_mask = _fill(predicted_closed, shape)
    gold_mask = _fill(gold_closed, shape)
    distance = contour_distance(predicted_closed, gold_closed, pixel_spacing=spacing)
    ratio = area_ratio(predicted_closed, gold_closed)
    suffix = distance.unit
    return {
        "iou": round(mask_iou(pred_mask, gold_mask), 4),
        "dice": round(mask_dice(pred_mask, gold_mask), 4),
        f"p2c_mean_{suffix}": round(distance.mean, 3),
        f"p2c_median_{suffix}": round(distance.median, 3),
        f"p2c_p95_{suffix}": round(distance.p95, 3),
        f"hausdorff_{suffix}": round(distance.hausdorff, 3),
        "distance_unit": suffix,
        "self_intersects": polygon_self_intersects(predicted_closed),
        "area_ratio": round(ratio, 4) if ratio is not None else None,
        "gold_source": str(gold_frame.get("source") or ""),
        "view": str(gold_frame.get("view") or "A4C"),
    }


def read_vendor(instance_path: Path) -> str | None:
    """Scanner manufacturer from the DICOM header (``None`` when unreadable)."""
    try:
        import pydicom

        dataset = pydicom.dcmread(instance_path, stop_before_pixels=True, force=True)
    except (OSError, ValueError, ImportError):
        return None
    vendor = str(getattr(dataset, "Manufacturer", "") or "").strip()
    return vendor or None


def _median(values: list[float]) -> float | None:
    return round(statistics.median(values), 4) if values else None


def _numbers(rows: Sequence[Mapping[str, Any]], key: str) -> list[float]:
    return [float(row[key]) for row in rows if isinstance(row.get(key), (int, float)) and not row.get("reject")]


def border_summary(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Median border metrics (mm rows only for mm keys) and failure rates."""
    scored = [row for row in rows if not row.get("reject") and row.get("dice") is not None]
    crossed = sum(1 for row in scored if row.get("self_intersects"))
    summary: dict[str, Any] = {
        "median_dice": _median(_numbers(rows, "dice")),
        "median_p2c_mean_mm": _median(_numbers(rows, "p2c_mean_mm")),
        "median_p2c_median_mm": _median(_numbers(rows, "p2c_median_mm")),
        "median_p2c_p95_mm": _median(_numbers(rows, "p2c_p95_mm")),
        "median_hausdorff_mm": _median(_numbers(rows, "hausdorff_mm")),
        "self_intersection_rate": round(crossed / len(scored), 4) if scored else None,
    }
    for phase in ("ED", "ES"):
        phase_rows = [row for row in rows if row.get("phase") == phase]
        summary[f"median_p2c_median_mm_{phase.lower()}"] = _median(_numbers(phase_rows, "p2c_median_mm"))
        summary[f"median_area_ratio_{phase.lower()}"] = _median(_numbers(phase_rows, "area_ratio"))
    return summary


def write_summary(
    csv_path: Path,
    *,
    summary: Mapping[str, Any],
    limitations: Sequence[Limitation],
    extra: Mapping[str, Any] | None = None,
) -> Path:
    """Write ``<csv stem>.summary.json`` with metrics and the limitations list."""
    payload: dict[str, Any] = {
        "summary": dict(summary),
        "limitations": [item.to_dict() for item in limitations],
    }
    if extra:
        payload.update(extra)
    path = csv_path.with_suffix(".summary.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
    return path


def print_limitations(limitations: Sequence[Limitation]) -> None:
    if not limitations:
        return
    print("\n--- Limitations (what this run does NOT show) ---")  # noqa: T201
    for item in limitations:
        print(f"  [{item.severity}] {item.code}: {item.message}")  # noqa: T201
