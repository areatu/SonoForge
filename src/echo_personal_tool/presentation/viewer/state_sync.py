"""Synchronize a viewer state with the UI, preserving reentrant delivery (seam 127)."""

from __future__ import annotations

import logging
from typing import Any

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.presentation.loop_controls import LoopControls

logger = logging.getLogger("echo_personal_tool.presentation.viewer_widget")


def apply_viewer_state(v: Any, viewer_state: ViewerState) -> None:
    if v._syncing_state:
        v._pending_viewer_state = viewer_state
        return
    v._syncing_state = True
    # Reset overlay cleared flag so measurements can reappear after state changes
    v._results_overlay_controller.reset_cleared()
    previous_instance = v._current_state.instance if v._current_state else None
    previous_frame = v._current_state.current_frame_index if v._current_state else None
    frame_changed = previous_frame != viewer_state.current_frame_index
    # «Скрыть» is about the image on screen: the next clip — or the next frame
    # of this one — brings the box back, with that image's own results.
    if previous_instance != viewer_state.instance or frame_changed:
        v._results_overlay_controller.reset_hidden()
    if previous_instance != viewer_state.instance:
        # Save WL/DR for the old instance
        if previous_instance is not None:
            v.display.remember_instance(previous_instance.sop_instance_uid)
        v.clear_armed_next()
        v._clear_linear_caliper()
        v.dismiss_label_picker()
        v._clear_calibration_caliper()
        v._clear_persistent_linear_calipers()
        v._clear_contours()
        # Speckle kernels belong to the previous clip: drop them here, at
        # the swap (state for the new instance arrives with its first
        # frame), so nothing leaks onto the new cine and the old frame
        # keeps its graphics until the swap instead of popping early.
        v.clear_speckle_overlay()
        if (loop := v.findChild(LoopControls)) is not None:
            loop.clear()
        v._stored_linear_measurements = {}
        v._dist_serial = 1
        # S2-04: undo/redo belongs to the previous clip — clear on instance change.
        v.clear_undo_redo()
        v.doppler.on_instance_changed()
        # Restore WL/DR for the new instance if cached
        new_uid = viewer_state.instance.sop_instance_uid if viewer_state.instance else None
        v.display.restore_instance(new_uid)
    elif frame_changed:
        v.dismiss_label_picker()
        v.doppler.on_frame_changed(previous_frame, viewer_state.current_frame_index)
    comparison_keys = {("D1", -1), ("D2", -1)}
    if v._comparison_state.frame_index is not None:
        comparison_keys = {
            ("D1", v._comparison_state.frame_index),
            ("D2", v._comparison_state.frame_index),
        }
    preserved = {key: value for key, value in v._stored_linear_measurements.items() if key in comparison_keys}
    v._stored_linear_measurements = {
        v._linear_measurement_key(measurement): measurement for measurement in viewer_state.linear_measurements
    }
    v._stored_linear_measurements.update(preserved)
    v._current_state = viewer_state
    try:
        current = viewer_state.current_frame_index + 1 if viewer_state.total_frames > 0 else 0
        v.transport.apply_state(
            frame_index=viewer_state.current_frame_index,
            total_frames=viewer_state.total_frames,
            fps=viewer_state.fps,
            is_playing=viewer_state.is_playing,
            decode_in_progress=viewer_state.decode_in_progress,
            counter_current=current,
        )
        v._phase_annotation.set_total_frames(viewer_state.total_frames)
        v._phase_annotation.set_current_frame(viewer_state.current_frame_index)
        loop = v.findChild(LoopControls)
        if loop is not None:
            loop.set_total_frames(viewer_state.total_frames)
            loop.set_current_frame(viewer_state.current_frame_index)
        v._phase_annotation.update_caption(frame=viewer_state.current_frame_index)
        v._update_timeline_indicator(viewer_state)
        contours_updated = tuple(v.contour_state.stored) != viewer_state.contours
        if contours_updated:
            v.contour_state.stored = list(viewer_state.contours)
        if frame_changed or contours_updated:
            v._render_contours_for_current_frame()
        v._render_persistent_linear_calipers()
        v._update_linear_caliper_label_preview_from_state()
        if frame_changed or contours_updated:
            v._refresh_frame_overlays()
        v._refresh_speckle_overlay_for_current_frame()
        v._set_image_smooth(not viewer_state.is_playing)
        v._set_viewport_update_for_playback(viewer_state.is_playing)
        if not viewer_state.is_playing:
            v._refresh_frame_panel_layout()
            v._refresh_panel_frame_graphics()
            v.tags_overlay.refresh()
    finally:
        v._syncing_state = False
        # rebuild explicit context + propagate generation to controllers
        bump = previous_instance is not None and previous_instance != viewer_state.instance
        try:
            v._sync_viewer_context(bump_generation=bool(bump))
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "viewer.context_sync", exc, code="ui", level=logging.DEBUG)
        pending = v._pending_viewer_state
        v._pending_viewer_state = None
        if pending is not None:
            v.set_state(pending)
