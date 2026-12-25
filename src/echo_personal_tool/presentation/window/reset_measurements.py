"""The measurement-reset request (extracted from MainWindow).

An ``EDIT_MEASUREMENTS``-gated reset, optionally confirmed by a dialog,
clears the session flags, the overlay caches, every viewer measurement
surface (caliper tool, results overlay, Doppler calibration and
measurements, speckle, distance serial), closes the strain window and
resets the controller's measurements, then re-runs auto depth
calibration or a Doppler scale calibration when the current frame needs
one.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QMessageBox

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.user import Permission
from echo_personal_tool.presentation.coordinators.user_session_coordinator import (
    check_window_permission,
)


def on_reset_measurements_requested(w: Any) -> None:

    if not check_window_permission(w, Permission.EDIT_MEASUREMENTS):
        return
    if w._user_preferences.confirm_reset:
        answer = QMessageBox.question(
            w,
            tr("status.reset_session_title"),
            tr("status.reset_session_body"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
    w._lav_bi_active = False
    w._rv_fac_awaiting_es = False
    # a reset is a new study for the protocol (S-02).
    w.protocol.study_changed()
    w._instance_overlay_cache.clear()
    w._viewer.cancel_active_tool()
    # A reset also lifts a hidden results box: the operator asked for a clean
    # sheet, so the next measurement must be visible again.
    w._viewer.results_overlay_controller.reset_hidden()
    w._viewer.set_results_overlay("")
    w._viewer.doppler.clear_calibration_display(keep_time_scale=True)
    w._viewer.doppler.clear_measurements()
    w._viewer.clear_speckle_overlay()
    if w._strain_window is not None:
        w._strain_window.close()
        w._strain_window = None
    w._viewer.reset_dist_caliper_serial()
    w._controller.reset_measurements_and_calibration()
    w._viewer.set_results_overlay("")
    w._last_overlay_state = None
    if w._viewer._current_frame is None:
        w._show_status(tr("status.measurements_reset"))
        return
    if w._controller.needs_manual_calibration():
        w._viewer._auto_calibration_succeeded = False
        if w._controller.try_auto_depth_calibration(w._viewer._current_frame):
            w._viewer.show_calibration_ok_overlay()
        else:
            w._viewer.start_calibration_caliper()
    elif w._viewer.doppler.is_context():
        if w._viewer.doppler.start_scale_calibration():
            w._show_status(w._viewer.doppler.calibration_prompt())
        else:
            w._show_status(tr("status.load_first_frame_doppler"))
    w._sync_doppler_tool_availability()
    w._show_status(tr("status.measurements_reset"))
