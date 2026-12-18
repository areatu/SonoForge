"""The contour-completed pipeline (extracted from MainWindow).

A finished viewer contour triggers the training-archive completion, then
fans out by chamber: AREA/VOL contours feed the comparison handlers or the
planimeter overlay, LV ED arms the ES contour of the same view, LV/LA/RA ES
format the chamber-volume overlay lines, RV toggles the FAC two-beat flow
— and the frame overlays plus the results overlay always refresh.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.training_archive_runtime import complete_archive
from echo_personal_tool.domain.measurement_catalog import format_measurement as _fmt
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.services.measurement_results_formatter import (
    chamber_volume_status_lines,
)
from echo_personal_tool.keyboard_shortcuts import shortcut_label
from echo_personal_tool.presentation.measurement_action import MeasurementAction
from echo_personal_tool.presentation.viewer_widget import spacing_for_points


def on_contour_completed(w: Any, contour: object) -> None:
    if not isinstance(contour, Contour):
        return
    complete_archive(w._controller, w._viewer.contours())
    chamber = contour.chamber.upper()
    if chamber not in {"LV", "LA", "RA", "RV", "AREA", "VOL"}:
        return
    extra_lines: tuple[str, ...] = ()
    if chamber in {"AREA", "VOL"}:
        if w._viewer._comparison_state.kind in {"area", "ar_jet_area"}:
            w._viewer._handle_area_compare_contour(contour)
            w._sync_results_overlay(w._controller.state_manager.snapshot)
            return
        if w._viewer._comparison_state.kind == "stenosis_area":
            w._viewer._handle_stenosis_area_contour(contour)
            w._sync_results_overlay(w._controller.state_manager.snapshot)
            return
        spacing, calibrated = spacing_for_points(w._viewer.current_state(), contour.points)
        from echo_personal_tool.domain.services.planimeter_formatter import (
            format_planimeter_overlay_line,
        )

        line = format_planimeter_overlay_line(
            contour,
            spacing,
            spacing_calibrated=calibrated,
        )
        if line:
            w._show_status(tr("status.ready_done", line=line))
        w._viewer._refresh_frame_overlays()
        w._sync_results_overlay(w._controller.state_manager.snapshot)
        return
    if not contour.is_open_arc:
        return

    if chamber == "LV" and contour.phase.upper() == "ED":
        mode = "mbs" if contour.source in {"model", "ai"} else "manual"
        view = contour.view.upper()
        es_action = MeasurementAction.MBS_SIMPSON if mode == "mbs" else MeasurementAction.MANUAL_SIMPSON
        w._tool_panel.measure.highlight_action(es_action, view=view, phase="ES")
        view_label = "4C" if view == "A4C" else "2C"
        es_name = "ESV Auto" if mode == "mbs" else "LVEF Simpson ESV"
        extra_lines = (tr("status.press_es", es_name=es_name, view_label=view_label),)
        status = tr("status.press_es", es_name=es_name, view_label=view_label)
        # Same chain for the volumes: after the ED contour the next click on
        # the systolic frame starts the ES contour, so «КДО · 4-кам.» and
        # «КСО · 4-кам.» live next to each other in Quick/Favorites (ТЗ п. 2).
        if not w._viewer.is_protocol_active():
            w._viewer.arm_next_contour(
                chamber="LV",
                view=view,
                phase="ES",
                model=mode == "mbs",
            )
            status = tr(
                "status.next_click_es",
                es_name=es_name,
                view_label=view_label,
            )
            extra_lines = (status,)
        if w._controller.state_manager.snapshot.effective_pixel_spacing is None:
            status += tr("status.lv_no_pixel_spacing", calibration_key=shortcut_label("calibration_toggle"))
        w._show_status(status)
    elif chamber == "LV" and contour.phase.upper() == "ES":
        w._tool_panel.measure.clear_action_highlight()
    elif chamber == "LA" and contour.phase.upper() == "ES":
        if w._lav_bi_active and contour.view.upper() == "A4C":
            w._tool_panel.measure.highlight_action(MeasurementAction.LAV_BI)
            extra_lines = (
                *extra_lines,
                tr("status.lavbi_go_2c"),
            )
        elif contour.view.upper() == "A2C":
            w._lav_bi_active = False
            w._tool_panel.measure.clear_action_highlight()

        spacing, spacing_calibrated = spacing_for_points(w._viewer.current_state(), contour.points)
        from echo_personal_tool.domain.calculations.lvef_simpson import format_contour_overlay

        line = format_contour_overlay(
            contour,
            spacing,
            spacing_calibrated=spacing_calibrated,
            finish_key=shortcut_label("finish_tool"),
        )
        w._show_status(line)
        snapshot = w._controller.state_manager.snapshot.measurement_snapshot
        if snapshot is not None:
            extra_lines = (
                *extra_lines,
                *chamber_volume_status_lines(snapshot, chamber="LA", view=contour.view),
            )
    elif chamber == "RA" and contour.phase.upper() == "ES":
        spacing, spacing_calibrated = spacing_for_points(w._viewer.current_state(), contour.points)
        from echo_personal_tool.domain.calculations.lvef_simpson import format_contour_overlay

        line = format_contour_overlay(
            contour, spacing, spacing_calibrated=spacing_calibrated, finish_key=shortcut_label("finish_tool")
        )
        w._show_status(line)
        snapshot = w._controller.state_manager.snapshot.measurement_snapshot
        if snapshot is not None:
            extra_lines = (
                *extra_lines,
                *chamber_volume_status_lines(snapshot, chamber="RA", view=contour.view),
            )
    elif chamber == "RV":
        spacing, spacing_calibrated = spacing_for_points(w._viewer.current_state(), contour.points)
        from echo_personal_tool.domain.calculations.rv_fac import format_rv_area_overlay_line

        line = format_rv_area_overlay_line(contour, spacing, spacing_calibrated=spacing_calibrated)
        w._show_status(line)
        phase = contour.phase.upper()
        if phase == "ED":
            w._rv_fac_awaiting_es = True
            w._tool_panel.measure.highlight_action(MeasurementAction.RV_FAC)
            extra_lines = (*extra_lines, tr("status.press_fac"))
        elif phase == "ES":
            w._rv_fac_awaiting_es = False
            w._tool_panel.measure.clear_action_highlight()
            overlay_snap = w._controller.compute_overlay_snapshot(w._controller.state_manager.snapshot)
            if overlay_snap is not None and overlay_snap.rv_fac_percent is not None:
                extra_lines = (*extra_lines, f"FAC: {_fmt('rv.fac', overlay_snap.rv_fac_percent, '%')} %")
            else:
                extra_lines = (*extra_lines, tr("status.fac_pair_required"))

    w._viewer._refresh_frame_overlays(extra_lines=extra_lines)
    w._sync_results_overlay(w._controller.state_manager.snapshot)
