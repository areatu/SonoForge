"""The speckle-tracking request and the result handover (extracted from MainWindow).

The request path resolves the ED contour of the Стрейн position (A4C
fallback), creates the epicardial contours first when they are missing,
pins ED/ES frames from the phase contours into the settings dialog, and
hands the accepted configuration to the controller.  The result path
formats the honest status line (GLS, QC score with the physiology check,
kernel acceptance, phase gating, drift, preset), pushes the strain window
and its session state, and attaches the DICOM provenance to the show call.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from PySide6.QtWidgets import QDialog

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.measurement_catalog import format_measurement as _fmt
from echo_personal_tool.domain.services.phase_source import store_forced_phase_source
from echo_personal_tool.presentation.display_formats import format_whole_pct
from echo_personal_tool.presentation.speckle_settings_dialog import (
    SpeckleSettingsDialog,
    phase_source_label,
    speckle_ed_es_hint,
)


def on_speckle_tracking_requested(w: Any) -> None:
    if w._viewer._current_frame is None:
        w._show_status("Load a frame first")
        return
    # Respect the position chosen with the Стрейн toolbar buttons: the ED
    # contour of that view is used when present (the A4C preference here is
    # only a fallback for the historical default).
    ste_view = (w._ste_position or "A4C").upper()
    contour = (
        w._viewer.get_lv_contour(phase="ED", view=ste_view)
        or w._viewer.get_lv_contour(phase="ED", view="A4C")
        or w._viewer.get_lv_contour()
    )
    if contour is None:
        w._show_status(tr("status.speckle_no_contour"))
        return
    created_epi = w._viewer.ensure_lv_epicardial_contours(
        view=contour.view,
        thickness_mm=w._ste_wall_thickness_mm,
    )
    if created_epi:
        w._controller.on_contours_changed(w._viewer.contours())
        w._show_status("Epicardial contours created — edit nodes if needed, then press STE again")
        return

    phase_contours = {
        item.phase.upper(): item
        for item in w._viewer.contours()
        if item.chamber == "LV" and item.view.upper() == contour.view.upper() and item.frame_index is not None
    }
    ed_from_contour = w._manual_ed_frame is None and phase_contours.get("ED") is not None
    es_from_contour = w._manual_es_frame is None and phase_contours.get("ES") is not None
    if ed_from_contour:
        w._manual_ed_frame = phase_contours["ED"].frame_index
    if es_from_contour:
        w._manual_es_frame = phase_contours["ES"].frame_index
    pins = (ed_from_contour, es_from_contour, w._manual_ed_frame is not None, w._manual_es_frame is not None)
    ed_es_hint = speckle_ed_es_hint(pins, last_result=w._strain_result_for_window)
    current_idx = w._get_current_frame_index() or 0
    n_frames = w._controller.frame_access.status().frame_count
    settings = SpeckleSettingsDialog(
        w,
        current_frame=current_idx,
        manual_ed=w._manual_ed_frame,
        manual_es=w._manual_es_frame,
        n_frames=n_frames,
        ed_es_hint=ed_es_hint,
        initial_view=contour.view,
    )
    from echo_personal_tool.presentation.ui_animations import exec_animated

    if exec_animated(settings) != QDialog.DialogCode.Accepted:
        w._show_status(tr("status.speckle_cancelled"))
        return
    config = settings.get_config()
    config_preset = settings.selected_preset_name()
    w._ste_wall_thickness_mm = float(config.wall_thickness_mm)
    w._ste_position = settings.selected_view()
    store_forced_phase_source(settings.phase_source_pref)
    w._manual_ed_frame = settings.manual_ed
    w._manual_es_frame = settings.manual_es
    w._viewer.clear_speckle_overlay()
    manual_both = w._manual_ed_frame is not None and w._manual_es_frame is not None
    phase_hint = f"ED={w._manual_ed_frame}, ES={w._manual_es_frame}" if manual_both else tr("status.speckle_phase_hint")
    w._show_status(tr("status.speckle_compute", phase_hint=phase_hint))
    w._controller.run_speckle_tracking(
        contour,
        config=config,
        config_preset=config_preset,
        manual_ed=w._manual_ed_frame,
        manual_es=w._manual_es_frame,
        view=w._ste_position,
    )


def on_speckle_result_ready(w: Any, result: object) -> None:
    from echo_personal_tool.domain.models.speckle import StrainResult

    if not isinstance(result, StrainResult):
        return
    gls = result.gls
    ncc_pct = result.tracking_quality_mean * 100.0
    qc_pct = result.qc_score * 100.0
    preset_name = w._format_speckle_preset_name(result.config_preset)

    # Quality gate info
    total = result.kernels_total_count
    accepted = result.kernels_accepted_count
    rejected = result.kernels_rejected_count
    if total > 0:
        accepted_pct = (accepted / total) * 100.0
        kernels_detail = f"{accepted}/{total} ({format_whole_pct(accepted_pct)}%)"
        quality_info = tr("status.speckle_kernels", detail=kernels_detail)
        if rejected > 0:
            quality_info += " " + tr("status.speckle_kernels_rejected", count=rejected)
    else:
        quality_info = ""

    # Honest QC: NCC alone can read >90% while the deformation is
    # implausible; show the score and the physiology check together (issue #3).
    qc_info = tr("status.speckle_qc", detail=format_whole_pct(qc_pct))
    if not result.qc_physiology_ok and result.qc_physiology_reasons:
        qc_info += f" [⚠ {result.qc_physiology_reasons[0]}]"

    drift_key = "status.speckle_drift_on" if result.drift_compensation_applied else "status.speckle_drift_off"
    status_parts = [
        f"GLS: {_fmt('lv.gls', gls, '%')}%",
        qc_info,
        tr("status.speckle_ncc", pct=format_whole_pct(ncc_pct)),
        quality_info,
        f"{tr('status.phase_gating')}: {phase_source_label(str(result.ed_es_source))}",
        tr("status.speckle_drift", mode=tr(drift_key)),
        tr("status.speckle_preset", name=preset_name),
    ]
    w._show_status(" | ".join(filter(None, status_parts)))
    w._viewer.show_speckle_result(result)

    # The cine frames the worker actually tracked on travel with the
    # result, so the results window can always animate kernels over the
    # ultrasound even when the main viewer's cache dropped frames. Falls
    # back to the cache for older result objects.
    frames: np.ndarray | None = getattr(result, "cine_frames", None)
    if frames is None:
        frames = w._controller.frame_access.full_cine()
    # Keep the last result so the "Strain curves" button can reopen it
    w._strain_result_for_window = result
    w._strain_frames_for_window = frames
    window = w._ensure_strain_window()
    window.set_position(w._ste_position)
    # One accumulation of analysed views for the window and the protocol:
    # the controller owns it, the window adopts it (plan §5.3 п.6).
    window.set_study(w._controller.strain_study())
    # Stress-echo WMSI is session state: start from what the session has (plan А.11).
    window.set_stress_echo(w._controller.stress_echo)
    # DICOM provenance for the gold-contour JSON (§11.2 п.1).
    snapshot = w._controller.state_manager.snapshot
    spacing = snapshot.effective_pixel_spacing or (1.0, 1.0)
    study_uid = ""
    sop_uid = ""
    instance = getattr(snapshot, "instance", None)
    if instance is not None:
        study_uid = str(getattr(instance, "study_instance_uid", "") or "")
        sop_uid = str(getattr(instance, "sop_instance_uid", "") or "")
    window.show_result(
        result,
        frames=frames,
        study_uid=study_uid,
        sop_instance_uid=sop_uid,
        pixel_spacing_mm=(float(spacing[0]), float(spacing[1])),
    )
