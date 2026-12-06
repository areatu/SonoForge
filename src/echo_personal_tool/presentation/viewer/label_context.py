"""Shared label-picker context and coordinate mapping, independent of menus."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, QPointF


def resolve_label_picker_context(v: Any, *, doppler_measurement: bool = False) -> str:
    if doppler_measurement:
        default = "doppler"
    elif v.mmode.is_calibrated():
        default = "m"
    elif v.doppler.is_context() and not (
        v.doppler.calibration_state is not None and v.doppler.calibration_state.roi is not None
    ):
        default = "doppler"
    else:
        default = "2d"
    return str(v.label_picker_owner.resolve_context(default))


def map_image_point_to_viewer(v: Any, point: tuple[float, float]) -> QPoint:
    try:
        scene_pt = v._view.mapViewToScene(QPointF(float(point[0]), float(point[1])))
        graphics_pt = v._graphics.mapFromScene(scene_pt)
        mapped = v._graphics.mapTo(v, graphics_pt)
        return QPoint(int(mapped.x()), int(mapped.y()))
    except Exception:  # noqa: BLE001
        return QPoint(int(point[0]), int(point[1]))
