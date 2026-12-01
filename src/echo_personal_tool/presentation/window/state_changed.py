"""The controller state change handler (extracted from MainWindow).

A new :class:`ViewerState` applies the pending multiview view, keeps
prepared-anatomy teaching polygons off stale frames, forwards the state
to the presenter, syncs the phase timeline and the results overlay
(instance change restores the overlay position; content change rebuilds
it), refreshes the DICOM inspector, properties panel, focus view and
calculation plate, and mirrors the frame into the comparison panes.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.domain.models.viewer_state import ViewerState


def on_state_changed(w: Any, state: object) -> None:

    if not isinstance(state, ViewerState):
        return
    w._tab_coordinator.apply_pending_view(state)
    if w._prepared_anatomy.annotation is not None:
        if not w._prepared_source_matches(state):
            w._clear_prepared_anatomy()
        elif state.current_frame_index != w._prepared_display_index:
            w._prepared_draw.cancel()
            # State can lead pixels during cine navigation. Never show
            # a new frame's teaching polygons on the old image.
            w._prepared_anatomy.clear()
    w._presenter.forward_state(state)
    instance_uid = state.instance.sop_instance_uid if state.instance else None
    instance_changed = instance_uid != w._overlay_sync_instance_uid
    w._sync_phase_timeline(state, instance_uid)
    content_changed = False
    if w._last_overlay_state is not None:
        previous = w._last_overlay_state
        content_changed = (
            previous.contours != state.contours
            or previous.linear_measurements != state.linear_measurements
            or previous.measurement_snapshot != state.measurement_snapshot
        )
    if instance_changed:
        w._overlay_sync_instance_uid = instance_uid
        w._viewer.reset_results_overlay_cleared()
        w._restore_results_overlay_position(instance_uid)
        w._sync_results_overlay(state)
    elif content_changed:
        w._sync_results_overlay(state)
    if instance_changed or content_changed:
        # a measurement change rebuilds the sheet (debounced
        # 300 ms in the preview; a no-op while the tab shows the images).
        w.report_coordinator.request_refresh()
    w._last_overlay_state = state
    if instance_changed:
        w._refresh_dicom_inspector()
    w._update_properties_panel(state)
    # the strip and the floating plate mirror the same state the
    # built-in transport does; on a frame tick that is two labels and one
    # slider, not a rebuild.
    if w._focus_layout_active:
        w._sync_focus_view()
    snapshot = state.measurement_snapshot
    w._tool_panel.set_calculations(
        snapshot.calculations if snapshot is not None else None,
        has_study=state.instance is not None,
    )
    if w._multiview_enabled():
        w._comparison.sync_left_pane_from_controller()
        w._multiview.on_main_frame_changed(state.current_frame_index)
