"""Label-picker offering for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: deciding whether the picker is
offered at all and opening it for the three kinds of targets — a traced
planimeter polygon (named where it is created, item 10), a stored
caliper key, and a committed Doppler ``VTI`` trace — plus the two host
helpers the picker flows share (the context resolution and the
image-point-to-viewer mapping).  The apply side lives in
:mod:`viewer.label_apply`.

These are free functions over the viewer: the picker keeps its own
state on the widget (``label_picker_owner``), every step calls back
into the viewer, so ``patch.object(viewer, ...)`` seams keep
intercepting.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, QPointF

from echo_personal_tool.application.contour_calibration import spacing_for_points
from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.calculations.planimeter import (
    GENERIC_AREA_CHAMBER,
    GENERIC_VOLUME_CHAMBER,
    closed_polygon_area_cm2,
    closed_polygon_volume_ml,
)
from echo_personal_tool.domain.measurement_catalog import format_measurement as _fmt
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.viewer.point_label_menu import offer_caliper


def should_show_label_picker(v: Any) -> bool:
    return (
        v.label_picker_owner.enabled
        and not v._vessel_measurement_mode
        and not v.is_protocol_active()
        and v.is_cardiac_context()
    )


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


def open_for_contour(
    v: Any,
    contour: Contour,
    *,
    anchor_point: tuple[float, float] | None = None,
    allow_free_text: bool = False,
) -> None:
    """Offer to name a just-traced planimeter polygon (item 10).

    «Площадь1» and «Площадь2» of one frame are indistinguishable in the
    report, so the contour is named where it is created: the same picker as
    a free caliper, with the planimetry catalog, and Esc keeps the
    automatic name.  The picker is offered only for the generic area/volume
    polygons — the cardiac LV/LA/RV contours have their own anatomy.
    """
    if contour.chamber.upper() not in {GENERIC_AREA_CHAMBER, GENERIC_VOLUME_CHAMBER}:
        return
    if not v.label_picker_owner.enabled or v.is_protocol_active():
        return
    target = ("contour", _contour_target_reference(contour))
    points = contour.closed_polygon_points()
    value_text = ""
    spacing, calibrated = spacing_for_points(v._current_state, contour.points) if points else (None, False)
    if spacing is not None and calibrated:
        if contour.chamber.upper() == GENERIC_VOLUME_CHAMBER:
            volume = closed_polygon_volume_ml(contour, spacing)
            if volume is not None:
                value_text = f"{_fmt('planimeter.volume', volume, 'mL')} {tr('unit.ml')}"
        else:
            area = closed_polygon_area_cm2(contour, spacing)
            if area is not None:
                value_text = f"{_fmt('planimeter.area', area, 'cm²')} {tr('unit.cm2')}"
    anchor_point = (
        anchor_point if anchor_point is not None else (points[-1] if points else (v.width() / 2.0, v.height() / 2.0))
    )
    from echo_personal_tool.presentation.label_picker import PICKER_CONTEXT_PLANIMETER

    v.label_picker_owner.offer(
        target=target,
        value_text=value_text,
        context=PICKER_CONTEXT_PLANIMETER,
        anchor=map_image_point_to_viewer(v, anchor_point),
        bounds=v._graphics_content_geometry(),
        allow_free_text=allow_free_text,
    )


def _contour_target_reference(contour: Contour) -> str:
    from echo_personal_tool.presentation.viewer.label_apply import _contour_picker_reference

    return _contour_picker_reference(contour)


def open_for_caliper(
    v: Any,
    key: tuple[str, int],
    measurement: LinearMeasurement,
    *,
    anchor_point: tuple[float, float] | None = None,
    allow_free_text: bool = False,
) -> None:
    if not should_show_label_picker(v):
        return
    offer_caliper(v, key, measurement, anchor_point=anchor_point, allow_free_text=allow_free_text)


def on_doppler_trace_committed(v: Any, trace: object) -> None:
    raw_label = getattr(trace, "label", "") or ""
    if raw_label.strip().upper() != "VTI":
        return
    if not should_show_label_picker(v):
        return
    measurement_id = getattr(trace, "measurement_id", "") or ""
    metrics = v.doppler.last_committed_metrics()
    vti_cm = getattr(metrics, "vti_cm", None) if metrics is not None else None
    value_text = f"{_fmt('doppler.vti', vti_cm, 'cm')} {tr('unit.cm')}" if vti_cm is not None else ""
    points = getattr(trace, "points", ()) or ()
    if points:
        mapping = v.doppler.overlay.axis_mapping()
        end_xy = (
            mapping.x_from_time_ms(points[-1][0]),
            mapping.y_from_velocity_cm_s(points[-1][1]),
        )
        anchor = map_image_point_to_viewer(v, end_xy)
    else:
        anchor = QPoint(v.width() // 2, v.height() // 2)
    v.label_picker_owner.offer(
        target=("trace", measurement_id),
        value_text=value_text,
        context="doppler",
        anchor=anchor,
        bounds=v._graphics_content_geometry(),
    )
