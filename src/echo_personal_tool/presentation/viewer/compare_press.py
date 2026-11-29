"""Comparison-tool press and contour workflows for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: the two-step comparison tools
(generic ``D1/D2``, stenosis diameter, AR-jet, generic area, stenosis
area) run one shared interaction — the user draws the first segment or
contour, then the second one; the derived percentage is written into the
measurement store after the second step.  The click/contour state
machine lives here (:class:`ComparisonPressController`); the overlay
texts are pure builders over the comparison state.

The controller owns no state: ``_comparison_state`` and the measurement
store stay on the widget, every step is a call back into the viewer or
one of its helpers (``_compare_mm_length`` resolves the calibrated
scale).  The prompt sequence per step comes from
:mod:`viewer.compare_tools` (``DIAMETER_HINTS`` / ``AREA_HINTS``); the
ratio directions and the stenosis formulas come from
:mod:`viewer.compare_tools` / :mod:`viewer.compare_recalc`.

The historical prompt order is kept verbatim: click 1 arms the preview,
click 2 stores the first width and re-arms the caliper, click 3 arms the
second segment, click 4 stores the second width, writes the derived
``%D`` / ``%S`` entry and prints the result line.  For the area tools
the first contour re-arms the area tool so the second contour follows
immediately.
"""

from __future__ import annotations

import math
from typing import Any

from PySide6.QtCore import Qt

from echo_personal_tool.application.contour_calibration import spacing_for_points
from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.calculations.planimeter import closed_polygon_area_cm2
from echo_personal_tool.domain.measurement_catalog import format_measurement as _fmt
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement, inline_caliper_text
from echo_personal_tool.presentation.viewer.compare_recalc import (
    stenosis_area_pct,
    stenosis_diameter_pct,
)
from echo_personal_tool.presentation.viewer.compare_tools import (
    AREA_HINTS,
    DIAMETER_HINTS,
    compare_labels,
    percent_d,
)
from echo_personal_tool.presentation.viewer.graphics_items import _ComparisonState

# ── overlay texts (pure builders over the comparison state) ──────────


def build_comparison_d_overlay(state: _ComparisonState, unit: str) -> str:
    """The result line for the generic / AR-jet diameter comparison."""
    if state.kind not in {"diameter", "ar_jet_diameter"} or not state.first_segment_done or state.segment2_mm is None:
        return ""
    l1 = state.segment1_mm if state.segment1_mm is not None else 0.0
    l2 = state.segment2_mm if state.segment2_mm is not None else 0.0
    if l1 == 0 and l2 == 0:
        return ""
    if state.kind == "ar_jet_diameter":
        pct = (l1 / l2 * 100.0) if l2 > 0 else 0.0
        label1, label2 = "AR Jet D1", "LVOTd"
    else:
        bigger = max(l1, l2)
        smaller = min(l1, l2)
        pct = (smaller / bigger * 100.0) if bigger > 0 else 0.0
        label1, label2 = "D1", "D2"
    m1 = LinearMeasurement(label=label1, pixel_length=0, millimeter_length=l1)
    m2 = LinearMeasurement(label=label2, pixel_length=0, millimeter_length=l2)
    return tr(
        "viewer.ar_jet_dcmp_result" if state.kind == "ar_jet_diameter" else "viewer.dcmp_result",
        label1=label1,
        length1=inline_caliper_text(m1, length_unit=unit),
        label2=label2,
        length2=inline_caliper_text(m2, length_unit=unit),
        percent_d=f"{_fmt('vessel.stenosis_d', pct, '%')}%",
    )


def build_stenosis_diameter_overlay(state: _ComparisonState, unit: str, submillimeter: bool) -> str:
    """The result line for the diameter-stenosis tool."""
    if state.kind != "stenosis_diameter" or not state.first_segment_done or state.segment2_mm is None:
        return ""
    d1 = state.segment1_mm if state.segment1_mm is not None else 0.0
    d2 = state.segment2_mm if state.segment2_mm is not None else 0.0
    if d1 == 0 and d2 == 0:
        return ""
    stenosis = stenosis_diameter_pct(d1, d2)
    m1 = LinearMeasurement(
        label="D1",
        pixel_length=0,
        millimeter_length=d1,
        submillimeter=submillimeter,
    )
    m2 = LinearMeasurement(
        label="D2",
        pixel_length=0,
        millimeter_length=d2,
        submillimeter=submillimeter,
    )
    return tr(
        "viewer.stenosis_d_result",
        length1=inline_caliper_text(m1, length_unit=unit),
        length2=inline_caliper_text(m2, length_unit=unit),
        percent=f"{_fmt('vessel.stenosis_d', stenosis, '%')}%" if stenosis is not None else "—",
    )


def build_comparison_s_overlay(state: _ComparisonState) -> str:
    """The running overlay line for the generic / AR-jet area comparison."""
    if state.kind not in {"area", "ar_jet_area"} or not state.first_contour_done or state.contour2_area_cm2 is None:
        return ""
    a1 = state.contour1_area_cm2 if state.contour1_area_cm2 is not None else 0.0
    a2 = state.contour2_area_cm2 if state.contour2_area_cm2 is not None else 0.0
    if a1 == 0 and a2 == 0:
        return ""
    pct_s = _ratio_s(state.kind, a1, a2)
    return tr(
        AREA_HINTS[state.kind][1],
        area1=_fmt("planimeter.area", a1, "cm²"),
        area2=_fmt("planimeter.area", a2, "cm²"),
        percent_s=_fmt("vessel.stenosis_area", pct_s, "%"),
    )


def build_stenosis_area_overlay(state: _ComparisonState) -> str:
    """The running overlay line for the area-stenosis tool."""
    if state.kind != "stenosis_area" or not state.first_contour_done or state.contour2_area_cm2 is None:
        return ""
    s_total = state.contour1_area_cm2 if state.contour1_area_cm2 is not None else 0.0
    s_lumen = state.contour2_area_cm2 if state.contour2_area_cm2 is not None else 0.0
    if s_total == 0 and s_lumen == 0:
        return ""
    stenosis = stenosis_area_pct(s_total, s_lumen)
    return tr(
        "viewer.stenosis_a_result",
        area_total=_fmt("planimeter.area", s_total, "cm²"),
        area_lumen=_fmt("planimeter.area", s_lumen, "cm²"),
        percent=f"{_fmt('vessel.stenosis_area', stenosis, '%')}%" if stenosis is not None else "—",
    )


def _ratio_s(kind: str, area1_cm2: float | None, area2_cm2: float | None) -> float:
    """The generic ``%S`` ratio (jet over LVOT for AR, smaller over larger otherwise)."""
    if area1_cm2 is None or area2_cm2 is None:
        return 0.0
    if kind == "ar_jet_area":
        return area1_cm2 / area2_cm2 * 100.0 if area2_cm2 > 0 else 0.0
    bigger = max(area1_cm2, area2_cm2)
    return min(area1_cm2, area2_cm2) / bigger * 100.0 if bigger > 0 else 0.0


# ── press / contour state machine ────────────────────────────────────


class ComparisonPressController:
    """Drives the two-step comparison interactions against the viewer."""

    def __init__(self, viewer: Any) -> None:
        self._viewer = viewer

    def handle_diameter_press(self, ev: Any, *, stenosis: bool = False) -> bool:
        """One click of the two-click comparison diameter tool."""
        v = self._viewer
        if ev.button() != Qt.MouseButton.LeftButton:
            return False
        click: tuple[float, float] | None = None
        if hasattr(ev, "scenePos"):
            point = v._view.mapSceneToView(ev.scenePos())
            if point is not None:
                click = (float(point.x()), float(point.y()))
        if click is None:
            click = v._map_view_event(ev)
        if click is None:
            return False

        state = v._comparison_state
        frame = state.frame_index
        is_stenosis = stenosis or state.kind == "stenosis_diameter"
        is_ar_jet = state.kind == "ar_jet_diameter"
        label1, label2, pct_label = compare_labels("ar_jet_diameter" if is_ar_jet else "diameter")
        mode = "ar_jet" if is_ar_jet else "stenosis" if is_stenosis else "diameter"
        click_end_key, second_start_key, second_end_key = DIAMETER_HINTS[mode]

        if state.segment1_start is None:
            state.segment1_start = click
            v._update_linear_caliper_preview(click, click)
            v._measurement_label.setText(tr(click_end_key))
            return True

        if state.segment1_end is None:
            state.segment1_end = click
            state.segment1_mm = v._compare_mm_length(label1, state.segment1_start, click)
            key = (label1, frame if frame is not None else -1)
            instance_uid = v.current_instance_uid() or ""
            v._stored_linear_measurements[key] = LinearMeasurement(
                label=label1,
                pixel_length=math.hypot(click[0] - state.segment1_start[0], click[1] - state.segment1_start[1]),
                millimeter_length=state.segment1_mm,
                frame_index=frame,
                start=state.segment1_start,
                end=click,
                sop_instance_uid=instance_uid,
                submillimeter=v._vessel_measurement_mode or v._tenth_mm_precision,
            )
            v._render_persistent_linear_calipers()
            v._refresh_frame_overlays()
            v._emit_stored_linear_measurements()
            v._linear_caliper_start = None
            v._clear_linear_caliper_graphics()
            v._linear_caliper_active = True
            v._measurement_label.setText(tr(second_start_key))
            return True

        if state.segment2_start is None:
            state.segment2_start = click
            v._linear_caliper_start = click
            v._update_linear_caliper_preview(click, click)
            v._measurement_label.setText(tr(second_end_key))
            return True

        state.segment2_end = click
        state.segment2_mm = v._compare_mm_length(label2, state.segment2_start, click)
        key = (label2, frame if frame is not None else -1)
        instance_uid = v.current_instance_uid() or ""
        v._stored_linear_measurements[key] = LinearMeasurement(
            label=label2,
            pixel_length=math.hypot(click[0] - state.segment2_start[0], click[1] - state.segment2_start[1]),
            millimeter_length=state.segment2_mm,
            frame_index=frame,
            start=state.segment2_start,
            end=click,
            sop_instance_uid=instance_uid,
            submillimeter=v._vessel_measurement_mode or v._tenth_mm_precision,
        )
        if is_stenosis:
            stenosis_pct = stenosis_diameter_pct(state.segment1_mm, state.segment2_mm)
            if stenosis_pct is not None:
                pct_key = ("%D", frame if frame is not None else -1)
                v._stored_linear_measurements[pct_key] = LinearMeasurement(
                    label="%D",
                    pixel_length=0.0,
                    millimeter_length=stenosis_pct,
                    frame_index=frame,
                    sop_instance_uid=instance_uid,
                )
        else:
            # The AR tool keeps jet / LVOT, the generic one smaller / larger.
            pct_d = percent_d(state.kind, state.segment1_mm, state.segment2_mm)
            if pct_d is not None:
                pct_key = (pct_label, frame if frame is not None else -1)
                v._stored_linear_measurements[pct_key] = LinearMeasurement(
                    label=pct_label,
                    pixel_length=0.0,
                    millimeter_length=pct_d,
                    frame_index=frame,
                    sop_instance_uid=instance_uid,
                )
        v._linear_caliper_start = None
        v._clear_linear_caliper_graphics()
        v._render_persistent_linear_calipers()
        v._refresh_frame_overlays()
        v._linear_caliper_active = False
        v._emit_stored_linear_measurements()
        if is_stenosis:
            result_text = build_stenosis_diameter_overlay(
                state,
                v._length_display_unit,
                bool(v._vessel_measurement_mode or v._tenth_mm_precision),
            )
        else:
            result_text = build_comparison_d_overlay(state, v._length_display_unit)
        if result_text:
            v._measurement_label.setText(result_text)
        return True

    def handle_area_contour(self, contour: Contour) -> None:
        """One finished contour of the generic / AR-jet area comparison."""
        v = self._viewer
        state = v._comparison_state
        if state.kind not in {"area", "ar_jet_area"}:
            return
        spacing, calibrated = spacing_for_points(v._current_state, contour.points)
        if spacing is None or not calibrated or len(contour.points) < 3:
            v._measurement_label.setText(tr("viewer.acmp_need_calibration"))
            return
        area_cm2 = closed_polygon_area_cm2(contour, spacing)
        if area_cm2 is None or area_cm2 <= 0:
            v._measurement_label.setText(tr("viewer.acmp_invalid_contour"))
            return
        frame = state.frame_index
        instance_uid = v.current_instance_uid() or ""
        points = list(contour.points)
        first_label, second_label, pct_label = compare_labels(state.kind)
        second_start_hint, result_hint = AREA_HINTS[state.kind]
        if not state.first_contour_done:
            state.contour1_points = points
            state.contour1_area_cm2 = area_cm2
            s_key = (first_label, frame if (frame := state.frame_index) is not None else -1)
            v._stored_linear_measurements[s_key] = LinearMeasurement(
                label=first_label,
                pixel_length=0.0,
                millimeter_length=area_cm2,
                frame_index=frame,
                sop_instance_uid=instance_uid,
            )
            v._measurement_label.setText(tr(second_start_hint))
            v._render_persistent_linear_calipers()
            v._emit_stored_linear_measurements()
            v._refresh_frame_overlays()
            saved = _ComparisonState(
                kind=state.kind,
                frame_index=state.frame_index,
                contour1_points=state.contour1_points,
                contour1_area_cm2=state.contour1_area_cm2,
            )
            v.start_generic_area_contour()
            v._comparison_state = saved
            return
        state.contour2_points = points
        state.contour2_area_cm2 = area_cm2
        pct_s = _ratio_s(state.kind, state.contour1_area_cm2, state.contour2_area_cm2)
        s2_key = (second_label, frame if frame is not None else -1)
        v._stored_linear_measurements[s2_key] = LinearMeasurement(
            label=second_label,
            pixel_length=0.0,
            millimeter_length=area_cm2,
            frame_index=frame,
            sop_instance_uid=instance_uid,
        )
        if pct_s is not None:
            pct_key = (pct_label, frame if frame is not None else -1)
            v._stored_linear_measurements[pct_key] = LinearMeasurement(
                label=pct_label,
                pixel_length=0.0,
                millimeter_length=pct_s,
                frame_index=frame,
                sop_instance_uid=instance_uid,
            )
        v._comparison_state = _ComparisonState(
            kind=state.kind,
            frame_index=state.frame_index,
            contour1_points=state.contour1_points,
            contour1_area_cm2=state.contour1_area_cm2,
            contour2_points=state.contour2_points,
            contour2_area_cm2=state.contour2_area_cm2,
        )
        v._render_persistent_linear_calipers()
        v._refresh_frame_overlays()
        v._emit_stored_linear_measurements()
        v._measurement_label.setText(
            tr(
                result_hint,
                area1=_fmt("planimeter.area", state.contour1_area_cm2 or 0.0, "cm²"),
                area2=_fmt("planimeter.area", area_cm2, "cm²"),
                percent_s=_fmt("vessel.stenosis_area", pct_s, "%"),
            )
        )

    def handle_stenosis_area_contour(self, contour: Contour) -> None:
        """One finished contour of the area-stenosis tool."""
        v = self._viewer
        state = v._comparison_state
        if state.kind != "stenosis_area":
            return
        spacing, _ = v._effective_pixel_spacing()
        if spacing is None or len(contour.points) < 3:
            v._measurement_label.setText(tr("viewer.stenosis_a_need_calibration"))
            return
        area_cm2 = closed_polygon_area_cm2(contour, spacing)
        if area_cm2 is None or area_cm2 <= 0:
            v._measurement_label.setText(tr("viewer.stenosis_a_invalid_contour"))
            return
        frame = state.frame_index
        instance_uid = v.current_instance_uid() or ""
        points = list(contour.points)
        if not state.first_contour_done:
            state.contour1_points = points
            state.contour1_area_cm2 = area_cm2
            s_key = ("S1", frame if (frame := state.frame_index) is not None else -1)
            v._stored_linear_measurements[s_key] = LinearMeasurement(
                label="S1",
                pixel_length=0.0,
                millimeter_length=area_cm2,
                frame_index=frame,
                sop_instance_uid=instance_uid,
            )
            v._measurement_label.setText(tr("viewer.stenosis_a_second_start"))
            v._render_persistent_linear_calipers()
            v._emit_stored_linear_measurements()
            v._refresh_frame_overlays()
            saved = _ComparisonState(
                kind=state.kind,
                frame_index=state.frame_index,
                contour1_points=state.contour1_points,
                contour1_area_cm2=state.contour1_area_cm2,
            )
            v.start_generic_area_contour()
            v._comparison_state = saved
            return
        state.contour2_points = points
        state.contour2_area_cm2 = area_cm2
        stenosis = stenosis_area_pct(state.contour1_area_cm2, area_cm2)
        s2_key = ("S2", frame if frame is not None else -1)
        v._stored_linear_measurements[s2_key] = LinearMeasurement(
            label="S2",
            pixel_length=0.0,
            millimeter_length=area_cm2,
            frame_index=frame,
            sop_instance_uid=instance_uid,
        )
        if stenosis is not None:
            pct_key = ("%S", frame if frame is not None else -1)
            v._stored_linear_measurements[pct_key] = LinearMeasurement(
                label="%S",
                pixel_length=0.0,
                millimeter_length=stenosis,
                frame_index=frame,
                sop_instance_uid=instance_uid,
            )
        v._comparison_state = _ComparisonState(
            kind=state.kind,
            frame_index=state.frame_index,
            contour1_points=state.contour1_points,
            contour1_area_cm2=state.contour1_area_cm2,
            contour2_points=state.contour2_points,
            contour2_area_cm2=state.contour2_area_cm2,
        )
        v._render_persistent_linear_calipers()
        v._refresh_frame_overlays()
        v._emit_stored_linear_measurements()
        v._measurement_label.setText(
            tr(
                "viewer.stenosis_a_result",
                area_total=_fmt("planimeter.area", state.contour1_area_cm2 or 0.0, "cm²"),
                area_lumen=_fmt("planimeter.area", area_cm2, "cm²"),
                percent=f"{_fmt('vessel.stenosis_area', stenosis, '%')}%" if stenosis is not None else "—",
            )
        )
