"""The gallery instance selection (extracted from MainWindow).

A click on an instance parks the click-to-frame timer, persists the
outgoing clip's state (results overlay text and position, the study-wide
pin, the Doppler DTO and its per-frame calibration, the M-mode
calibration), resets an active M-mode line, hides the properties tab,
arms the pending atomic swap when the clip actually changes, loads the
new instance and pulls focus to the main window.
"""

from __future__ import annotations

from time import perf_counter
from typing import Any

from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.presentation.coordinators.report_coordinator import (
    instance_label as _loaded_file_label,
)


def on_instance_selected(w: Any, selected: object) -> None:
    if not isinstance(selected, InstanceMetadata):
        return
    if w._multiview_route_gallery_click(selected):
        return
    w._click_to_frame_started_at = perf_counter()
    previous = w._controller.state_manager.snapshot.instance
    frame_index = w._controller.state_manager.snapshot.current_frame_index
    if previous is not None:
        # Remembered per (clip, frame): the text belongs to the image it was
        # shown over, never to the clip as a whole.
        w._instance_overlay_cache[(previous.sop_instance_uid, frame_index)] = w._viewer.results_overlay_text()
        if w._viewer.results_overlay_custom_position():
            x_ratio, y_ratio = w._viewer.results_overlay_position()
            w._instance_overlay_positions[previous.sop_instance_uid] = (x_ratio, y_ratio)
            if w._viewer.results_overlay_controller.is_pinned():
                study_uid = w._controller.resolve_study_uid(previous)
                w._study_overlay_positions[study_uid] = (x_ratio, y_ratio)
        w._controller.save_doppler_for_frame(
            previous.sop_instance_uid,
            frame_index,
            w._viewer.doppler.get_dto(),
        )
        calibration = w._viewer.doppler.get_calibration_state()
        w._controller.save_current_doppler_calibration(calibration)
        if calibration is not None:
            w._controller.save_doppler_calibration_for_frame(
                previous.sop_instance_uid,
                frame_index,
                calibration,
            )
        mmode_cal = w._viewer.mmode.calibration_state
        if mmode_cal is not None:
            w._controller.on_mmode_calibration_changed(mmode_cal)

    # Reset M-mode when switching files
    if w._mmode_active:
        w._controller.set_playing(False)
        w._viewer.mmode.cancel_line()
        if w._mmode_widget is not None:
            w._mmode_widget.clear_buffer()
            w._mmode_widget.clear_calibration()
        # Restart M-mode line placement for new file
        w._viewer.mmode.start_line()

    # Hide properties tab when switching files
    w._tool_panel.hide_properties_tab()

    label = _loaded_file_label(selected)
    w._system_bar.set_study_context(label)
    # Hold the old frame AND its overlays until the new file's first frame
    # is decoded: clearing here, on click, popped graphics off the still
    # visible old anatomy (a flicker before the actual swap). The results
    # text is re-synced by _on_state_changed at swap time; the STE reset
    # below is armed and runs once in _on_frame_loaded, atomically with
    # the new pixels. Re-selecting the same instance keeps its results.
    w._pending_swap_uid = (
        selected.sop_instance_uid
        if previous is None or previous.sop_instance_uid != selected.sop_instance_uid
        else None
    )
    w._controller.load_instance(selected)
    # clicking a thumbnail in the gallery must move focus to the main
    # window at once, so Space immediately plays/pauses and Up/Down arrows
    # switch files without an extra click on the viewer.
    w.setFocus()
    is_active = getattr(w, "isActiveWindow", None)
    if not (callable(is_active) and is_active() is True):
        w.activateWindow()
