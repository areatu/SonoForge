"""Teichholz ESV caliper completion (extracted from MainWindow).

The Teichholz ES handler reads the M-mode ED caliper triplet (IVSd,
LVEDd, LVPWd), computes LV volumes/EF with the recorded height and
weight, pushes the four linear measurements through the viewer (which
owns the caliper list), syncs the results overlay and reports the
full Teichholz set in the status bar.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.measurement_catalog import format_measurement as _fmt
from echo_personal_tool.presentation.window.mmode_surface import (
    start_mmode_frame_sequence_or_calibrate,
)


def on_teichholz_es_complete(w: Any, measurement) -> None:
    """Handle completion of Teichholz ESV caliper (КСР)."""
    if measurement.value_mm is None:
        return
    from echo_personal_tool.domain.calculations.teichholz_mmode import compute_teichholz_from_mmode
    from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement

    if w._mmode_widget is None:
        return
    ed_values = w._mmode_widget._measurement_tool.get_teichholz_ed_values()
    if ed_values is None:
        return
    ivsd, lvidd, lvpwd = ed_values
    lvesd = measurement.value_mm
    study_uid = w._controller._current_study_uid
    session = w._controller._measurement_session.get(study_uid) if study_uid else None
    height_cm = session.height_cm if session else None
    weight_kg = session.weight_kg if session else None
    result = compute_teichholz_from_mmode(
        ivsd_mm=ivsd,
        lvidd_mm=lvidd,
        lvpwd_mm=lvpwd,
        lvesd_mm=lvesd,
        height_cm=height_cm,
        weight_kg=weight_kg,
    )
    # Store as linear measurements for overlay integration
    instance = w._controller.state_manager.snapshot.instance
    instance_uid = instance.sop_instance_uid if instance else ""
    linear = (
        LinearMeasurement(label="IVSd", pixel_length=0, millimeter_length=ivsd, sop_instance_uid=instance_uid),
        LinearMeasurement(label="LVEDD", pixel_length=0, millimeter_length=lvidd, sop_instance_uid=instance_uid),
        LinearMeasurement(label="LVPWd", pixel_length=0, millimeter_length=lvpwd, sop_instance_uid=instance_uid),
        LinearMeasurement(label="LVESD", pixel_length=0, millimeter_length=lvesd, sop_instance_uid=instance_uid),
    )
    # Enter through the viewer: it owns the clip's caliper list, and its
    # report is what the study session treats as authoritative.
    w._viewer.add_linear_measurements(linear)
    w._sync_results_overlay(w._controller.state_manager.snapshot)
    lvmi_str = (
        f"  {tr('domain.report.lvmi')}={_fmt('lv.mass_i', result.lvmi_g_m2, 'g/m²')} g/m²" if result.lvmi_g_m2 else ""
    )
    w._show_status(
        f"{tr('mmode.teichholz')}: {tr('mmode.teich_ed_labels.0')}={_fmt('lv.ivsd', result.ivsd_mm, 'mm')} {tr('mmode.teich_ed_labels.2')}={_fmt('lv.lvpwd', result.lvpwd_mm, 'mm')} "
        f"{tr('mmode.teich_ed_labels.1')}={_fmt('lv.lvedd', result.lvidd_mm, 'mm')} {tr('mmode.label_es')}={_fmt('lv.lvesd', lvesd, 'mm')} "
        f"{tr('domain.report.kdo')}={_fmt('lv.edv_teich', result.edv_ml, 'mL')} {tr('domain.report.kso')}={_fmt('lv.esv_teich', result.esv_ml or 0.0, 'mL')} "
        f"{tr('domain.report.fv')}={_fmt('lv.ef_teich', result.lvef_percent or 0.0, '%')}%  "
        f"{tr('domain.report.rwt')}={_fmt('lv.rwt', result.rwt or 0.0, '')}  {tr('domain.report.lvm')}={_fmt('lv.mass', result.lvm_g or 0.0, 'g')} g{lvmi_str}"
    )


def cancel_conflicting_planar_tool(w: Any) -> None:
    """Cancel an active contour or Doppler tool before starting generic area/volume."""
    if w._viewer.is_contour_mode_active or w._viewer.doppler.get_tool_mode() != "none":
        w._viewer.cancel_active_tool()


def handle_mmode_lv_sequence_completed(w: Any, highlight_es_action: Any) -> bool:
    """If an M-mode LV diastole sequence just finished, immediately start LVESD on the same frame."""
    measure = getattr(w._tool_panel, "measure", None) if getattr(w._tool_panel, "is_v2", False) else None
    is_mmode_lv = "IVSd" in getattr(w._viewer, "_vertical_caliper_labels", set()) or (
        measure is not None and measure.effective_context() == "m" and w._viewer.mmode.is_calibrated()
    )
    if not is_mmode_lv:
        return False
    w._viewer.clear_armed_next()
    w._viewer.set_hint("")
    if measure is not None and hasattr(measure, "highlight_action"):
        measure.highlight_action(highlight_es_action)
    if not w._viewer.is_protocol_active():
        start_mmode_frame_sequence_or_calibrate(w, ("LVESD",), ed=False)
    return True
