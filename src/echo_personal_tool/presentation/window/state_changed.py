"""The controller state change handler (extracted from MainWindow).

A new :class:`ViewerState` applies the pending multiview view, keeps
prepared-anatomy teaching polygons off stale frames, forwards the state
to the presenter, syncs the phase timeline and the results overlay
(instance change restores the overlay position; content change rebuilds
it; a frame change rebuilds it too, because the box may only show the
measurements of the image on screen), refreshes the DICOM inspector,
properties panel, focus view and calculation plate, and mirrors the
frame into the comparison panes.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.domain.models.viewer_state import ViewerState


def _overlay_may_follow_the_frame(w: Any, state: ViewerState) -> bool:
    """False while the frames fly past (cine playback, scroll drag).

    Rebuilding the overlay recomputes every metric of the clip, so it runs
    when the image stands still: on a single frame step and once playback or
    the scroll settles, not thirty times a second.
    """
    if state.is_playing:
        return False
    controller = getattr(w, "_controller", None)
    is_scroll_active = getattr(controller, "is_scroll_active", None)
    return not (callable(is_scroll_active) and is_scroll_active() is True)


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
    frame_changed = False
    playback_stopped = False
    if w._last_overlay_state is not None:
        previous = w._last_overlay_state
        content_changed = (
            previous.contours != state.contours
            or previous.linear_measurements != state.linear_measurements
            or previous.measurement_snapshot != state.measurement_snapshot
        )
        frame_changed = previous.current_frame_index != state.current_frame_index
        playback_stopped = previous.is_playing and not state.is_playing
    if instance_changed:
        w._overlay_sync_instance_uid = instance_uid
        w._viewer.reset_results_overlay_cleared()
        w._restore_results_overlay_position(instance_uid)
        w._sync_results_overlay(state)
    elif content_changed:
        w._sync_results_overlay(state)
    elif (frame_changed or playback_stopped) and _overlay_may_follow_the_frame(w, state):
        # The results box belongs to the image under it: stepping to another
        # frame has to rebuild it, or the previous frame's numbers stay on
        # screen (2026-12-25).  Playback and a scroll drag stay on the cheap
        # path — the rebuild happens once, when they stop.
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
