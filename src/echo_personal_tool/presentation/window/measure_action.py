"""The measurement-menu dispatcher (extracted from MainWindow).

Every measurement action funnels through one gate chain — coerce the
catalog payload to ``MeasurementAction`` (the tool row hands over a plain
string), the edit-measurements permission, the multiview tool block —
then cancels the prepared draw, sets the Simpson workflow context for the
LV volume actions, and dispatches: a handler table for most actions and
special cases for the caliper, the diameter comparison, the Doppler tools
and the vessel-measurement family (which carry their ``extra`` payload
and report through the status bar).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.user import Permission
from echo_personal_tool.presentation.auto_ef_dialog import launch_auto_ef
from echo_personal_tool.presentation.coordinators.user_session_coordinator import (
    check_window_permission,
)
from echo_personal_tool.presentation.free_wall_trace_action import start_rv_free_wall_trace
from echo_personal_tool.presentation.imt_editor import show_imt_editor
from echo_personal_tool.presentation.la_strain_trace_action import start_la_strain_trace
from echo_personal_tool.presentation.measurement_action import MeasurementAction
from echo_personal_tool.presentation.mode_caliper_actions import (
    start_mode_caliper,
    start_mode_caliper_hint,
)
from echo_personal_tool.presentation.window.chamber_contour import (
    on_lav_bi,
    start_chamber_contour,
)
from echo_personal_tool.presentation.window.mmode_surface import (
    start_mmode_frame_sequence_or_calibrate,
)


def _run_dialog_action(window: Any, opener: Callable[[Any], None]) -> None:
    window._tool_panel.measure.clear_action_highlight()
    opener(window)


def on_measure_action(
    w: Any,
    action: object,
    view: str,
    phase: str,
    extra: str = "",
) -> None:
    if not isinstance(action, MeasurementAction):
        # The tool row and the rail hand over the catalog payload as it is
        # written in the catalog — a plain string («caliper»), not the enum
        # member.  ``MeasurementAction`` *is* a string enum, so nothing
        # downstream ever noticed, but the ``isinstance`` gate above turned
        # every click of the first three buttons into a silent no-op while
        # the hotkeys (which call the handlers directly) kept working
        # (item 3 of the 2026-10-23 acceptance list).
        try:
            action = MeasurementAction(action)
        except ValueError:
            return
    if not check_window_permission(w, Permission.EDIT_MEASUREMENTS):
        return
    if w._multiview_tool_blocked(f"measure:{action}"):
        return
    w._prepared_draw.cancel()
    if action in {MeasurementAction.MANUAL_SIMPSON, MeasurementAction.MBS_SIMPSON}:
        w._controller.set_simpson_workflow_context(
            phase=phase,
            view=view,
            chamber="LV",
        )
    handlers: dict[MeasurementAction, Callable[[], object]] = {
        MeasurementAction.CALIBRATION: w._on_calibration_requested,
        MeasurementAction.RESET: w._on_reset_measurements_requested,
        MeasurementAction.SPLINE_AREA: w._on_spline_area_requested,
        MeasurementAction.SPLINE_VOLUME: w._on_spline_volume_requested,
        MeasurementAction.ORGAN_VOLUME: w._on_organ_volume_requested,
        MeasurementAction.IMT_SEMIAUTO: lambda: _run_dialog_action(w, show_imt_editor),
        MeasurementAction.MANUAL_SIMPSON: (lambda: w._on_manual_simpson_requested(view, phase)),
        MeasurementAction.MBS_SIMPSON: (lambda: w._on_mbs_simpson_requested(view, phase)),
        MeasurementAction.AUTO_EF: lambda: _run_dialog_action(w, launch_auto_ef),
        MeasurementAction.LV2D_ALL_DIASTOLE: w._on_lv2d_all_diastole,
        MeasurementAction.LV2D_ES: w._on_lv2d_es,
        MeasurementAction.LA_DIAMETER: w._on_la_diameter,
        MeasurementAction.LAV_4C: w._on_lav_4c,
        MeasurementAction.LAV_4C_AUTO: w._on_lav_4c_auto,
        MeasurementAction.LAV_4C_AI_PLUS: lambda: start_chamber_contour(
            w,
            "LA",
            "ES",
            "A4C",
            model=False,
            force_landmarks=True,
            overlay=tr("status.lav4c_ai_plus_overlay"),
            status=tr("status.lav4c_ai_plus_status"),
        ),
        MeasurementAction.LAV_BI: lambda: on_lav_bi(w),
        MeasurementAction.RA_DIAMETER: w._on_ra_diameter,
        MeasurementAction.RA_AREA: w._on_ra_area,
        MeasurementAction.RAV_VOLUME: w._on_rav_volume,
        MeasurementAction.RV_BASAL: w._on_rv_basal,
        MeasurementAction.RV_TAPSE: lambda: start_mode_caliper_hint(w, "TAPSE", "status.rv_tapse_tool"),
        MeasurementAction.RV_S_PRIME: w._on_rv_s_prime,
        MeasurementAction.RV_FAC: w._on_rv_fac,
        MeasurementAction.RV_FREE_WALL: lambda: start_rv_free_wall_trace(w),
        MeasurementAction.LA_STRAIN: lambda: start_la_strain_trace(w),
        MeasurementAction.IVC_MMODE_EXPIR: lambda: start_mode_caliper(w, "IVC-EXP", "menu.ivc_exp"),
        MeasurementAction.IVC_MMODE_INSP: lambda: start_mode_caliper(w, "IVC-INSP", "menu.ivc_insp"),
        MeasurementAction.AUTO_SEGMENT: w._request_auto_segment_shortcut,
        MeasurementAction.SPECKLE_TRACKING: w._on_speckle_tracking_requested,
        MeasurementAction.STRAIN_CURVES: w._on_strain_curves_requested,
        MeasurementAction.STE_VIEW_A4C: lambda: w._on_ste_view_selected("A4C"),
        MeasurementAction.STE_VIEW_A2C: lambda: w._on_ste_view_selected("A2C"),
        MeasurementAction.STE_VIEW_A3C: lambda: w._on_ste_view_selected("A3C"),
        MeasurementAction.MMODE: w._toggle_mmode,
        MeasurementAction.MMODE_CALIPER: w._on_mmode_caliper_requested,
        MeasurementAction.MMODE_TIME_HR: w._on_mmode_time_hr_from_menu,
        MeasurementAction.TEICHHOLZ_ED: lambda: start_mmode_frame_sequence_or_calibrate(
            w, ("IVSd", "LVEDD", "LVPWd"), ed=True
        ),
        MeasurementAction.TEICHHOLZ_ES: lambda: start_mmode_frame_sequence_or_calibrate(w, ("LVESD",), ed=False),
        MeasurementAction.AREA_COMPARE: lambda: w._viewer.start_area_compare(kind="area"),
        MeasurementAction.AR_JET_DIAMETER_COMPARE: (lambda: w._on_diameter_compare_requested("ar_jet_diameter")),
        MeasurementAction.AR_JET_AREA_COMPARE: lambda: w._viewer.start_area_compare(kind="ar_jet_area"),
        MeasurementAction.HEART_RATE: w._on_heart_rate_requested,
    }
    if action == MeasurementAction.CALIPER:
        w._on_caliper_requested(extra or None)
        return
    if action == MeasurementAction.DIAMETER_COMPARE:
        w._on_diameter_compare_requested()
        return
    if action == MeasurementAction.DOPPLER_PEAK:
        w._on_doppler_peak_tool(extra or None)
        return
    if action == MeasurementAction.DOPPLER_MITRAL_INFLOW:
        w._on_doppler_mitral_inflow()
        return
    if action == MeasurementAction.DOPPLER_INTERVAL:
        w._on_doppler_interval_tool(extra or None)
        return
    if action == MeasurementAction.DOPPLER_TRACE:
        w._on_doppler_trace_tool(extra or "VTI")
        return
    if action == MeasurementAction.DOPPLER_TRACE_AUTO:
        w._on_doppler_trace_auto()
        return
    if action == MeasurementAction.DOPPLER_TRACE_AUTO_REGION:
        w._on_doppler_trace_auto_region(extra or "VTI")
        return
    if action == MeasurementAction.VESSEL_PSV_EDV:
        if w._viewer.start_vessel_psv(extra or ""):
            w._show_status(tr("status.vessel_psv"))
        return
    if action == MeasurementAction.VESSEL_AUTO_TRACE_UP:
        preset = w._tool_panel.measure.vessel_preset()
        if w._viewer.start_vessel_auto_trace(preset, direction="up"):
            w._show_status(tr("status.vessel_auto_trace"))
        return
    if action == MeasurementAction.VESSEL_AUTO_TRACE_DOWN:
        preset = w._tool_panel.measure.vessel_preset()
        if w._viewer.start_vessel_auto_trace(preset, direction="down"):
            w._show_status(tr("status.vessel_auto_trace"))
        return
    if action == MeasurementAction.VESSEL_AVERAGE:
        if w._viewer.average_vessel_cycles():
            w._show_status(tr("status.vessel_average"))
        return
    if action == MeasurementAction.VESSEL_CLEAR:
        w._viewer.clear_vessel_measurement()
        return
    if action == MeasurementAction.VESSEL_ACCEPT:
        w._viewer.accept_vessel_measurement()
        return
    if action == MeasurementAction.VESSEL_STENOSIS_DIAMETER:
        if w._viewer.start_vessel_stenosis_diameter():
            w._show_status(tr("status.vessel_stenosis_diameter"))
        return
    if action == MeasurementAction.VESSEL_STENOSIS_AREA:
        if w._viewer.start_vessel_stenosis_area():
            w._show_status(tr("status.vessel_stenosis_area"))
        return
    handler = handlers.get(action)
    if handler is not None:
        handler()
