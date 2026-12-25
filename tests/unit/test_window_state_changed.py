"""Unit tests for the controller state change handler (seam 81).

``presentation.window.state_changed`` applies the pending multiview
view, clears or refreshes prepared-anatomy teaching polygons, forwards
the state to the presenter, syncs the phase timeline, rebuilds or
restores the results overlay on instance/content changes, refreshes the
DICOM inspector, properties panel, focus view, calculation plate and
mirrors the frame into the comparison panes.  Non-``ViewerState``
payloads are ignored.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.presentation.window import state_changed

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _instance(sop="sop-1") -> InstanceMetadata:
    return InstanceMetadata(
        sop_instance_uid=sop,
        series_uid="series-1",
        modality="US",
        number_of_frames=25,
        pixel_spacing=(0.8, 0.8),
        frame_time_ms=40.0,
        series_description="A4C",
        path=Path("/x.dcm"),
    )


def _state(**overrides) -> ViewerState:
    defaults: dict = {
        "instance": None,
        "current_frame_index": 5,
        "total_frames": 25,
        "frame_time_ms": 40.0,
        "is_playing": False,
    }
    defaults.update(overrides)
    return ViewerState(**defaults)


class FakeWindow:
    def __init__(
        self,
        *,
        annotation=None,
        prepared_matches=True,
        prepared_display_index=5,
        overlay_sync_uid=None,
        last_overlay_state=None,
        focus_layout_active=False,
        multiview_enabled=False,
        scroll_active=False,
    ) -> None:
        self.log: list = []
        self._tab_coordinator = SimpleNamespace(apply_pending_view=_recorder(self.log, "apply_pending_view"))
        self._prepared_anatomy = SimpleNamespace(
            annotation=annotation,
            clear=_recorder(self.log, "prepared_clear"),
        )
        self._prepared_source_matches = _recorder(self.log, "_prepared_source_matches", prepared_matches)
        self._prepared_display_index = prepared_display_index
        self._prepared_draw = SimpleNamespace(cancel=_recorder(self.log, "prepared_cancel"))
        self._clear_prepared_anatomy = _recorder(self.log, "_clear_prepared_anatomy")
        self._presenter = SimpleNamespace(forward_state=_recorder(self.log, "forward_state"))
        self._overlay_sync_instance_uid = overlay_sync_uid
        self._sync_phase_timeline = _recorder(self.log, "_sync_phase_timeline")
        self._last_overlay_state = last_overlay_state
        self._viewer = SimpleNamespace(
            reset_results_overlay_cleared=_recorder(self.log, "reset_results_overlay_cleared"),
        )
        self._restore_results_overlay_position = _recorder(self.log, "_restore_results_overlay_position")
        self._sync_results_overlay = _recorder(self.log, "_sync_results_overlay")
        self.report_coordinator = SimpleNamespace(request_refresh=_recorder(self.log, "request_refresh"))
        self._refresh_dicom_inspector = _recorder(self.log, "_refresh_dicom_inspector")
        self._update_properties_panel = _recorder(self.log, "_update_properties_panel")
        self._focus_layout_active = focus_layout_active
        self._sync_focus_view = _recorder(self.log, "_sync_focus_view")
        self._tool_panel = SimpleNamespace(set_calculations=_recorder(self.log, "set_calculations"))
        self._controller = SimpleNamespace(is_scroll_active=lambda: scroll_active)
        self._multiview_enabled = lambda: multiview_enabled
        self._comparison = SimpleNamespace(sync_left_pane_from_controller=_recorder(self.log, "sync_left_pane"))
        self._multiview = SimpleNamespace(on_main_frame_changed=_recorder(self.log, "on_main_frame_changed"))


def test_a_non_state_payload_is_ignored() -> None:
    w = FakeWindow()
    state_changed.on_state_changed(w, "not-a-state")
    assert w.log == []


def test_the_state_reaches_the_multiview_and_presenter() -> None:
    state = _state()
    w = FakeWindow()
    state_changed.on_state_changed(w, state)
    assert ("apply_pending_view", (state,), {}) in w.log
    assert ("forward_state", (state,), {}) in w.log
    assert ("_sync_phase_timeline", (state, None), {}) in w.log


def test_a_mismatched_prepared_source_is_cleared() -> None:
    w = FakeWindow(annotation="ann", prepared_matches=False)
    state_changed.on_state_changed(w, _state())
    assert ("_clear_prepared_anatomy", (), {}) in w.log
    assert ("prepared_cancel", (), {}) not in w.log


def test_a_new_frame_cancels_stale_teaching_polygons() -> None:
    w = FakeWindow(annotation="ann", prepared_matches=True, prepared_display_index=5)
    state_changed.on_state_changed(w, _state(current_frame_index=7))
    assert ("prepared_cancel", (), {}) in w.log
    assert ("prepared_clear", (), {}) in w.log


def test_the_same_prepared_frame_is_left_alone() -> None:
    w = FakeWindow(annotation="ann", prepared_matches=True, prepared_display_index=5)
    state_changed.on_state_changed(w, _state(current_frame_index=5))
    assert ("prepared_cancel", (), {}) not in w.log
    assert ("prepared_clear", (), {}) not in w.log


def test_an_instance_change_restores_and_syncs_the_overlay() -> None:
    state = _state(instance=_instance("sop-2"))
    w = FakeWindow(overlay_sync_uid="sop-1")
    state_changed.on_state_changed(w, state)
    assert ("reset_results_overlay_cleared", (), {}) in w.log
    assert ("_restore_results_overlay_position", ("sop-2",), {}) in w.log
    assert ("_sync_results_overlay", (state,), {}) in w.log
    assert ("_refresh_dicom_inspector", (), {}) in w.log
    assert ("request_refresh", (), {}) in w.log
    assert w._overlay_sync_instance_uid == "sop-2"


def test_a_content_change_rebuilds_the_overlay_without_reset() -> None:
    state = _state(contours=("c",))
    previous = _state()
    w = FakeWindow(overlay_sync_uid=None, last_overlay_state=previous)
    w._overlay_sync_instance_uid = None
    state_changed.on_state_changed(w, state)
    assert ("_sync_results_overlay", (state,), {}) in w.log
    assert ("reset_results_overlay_cleared", (), {}) not in w.log
    assert ("request_refresh", (), {}) in w.log


def test_a_repeated_frame_does_not_touch_the_overlay() -> None:
    state = _state()
    previous = _state()
    w = FakeWindow(overlay_sync_uid=None, last_overlay_state=previous)
    w._overlay_sync_instance_uid = None
    state_changed.on_state_changed(w, state)
    assert ("_sync_results_overlay", (), {}) not in w.log
    assert ("request_refresh", (), {}) not in w.log


def test_a_frame_change_rebuilds_the_overlay() -> None:
    """The box belongs to the image under it (2026-12-25, item 3)."""
    previous = _state(current_frame_index=5)
    state = _state(current_frame_index=6)
    w = FakeWindow(overlay_sync_uid=None, last_overlay_state=previous)
    w._overlay_sync_instance_uid = None
    state_changed.on_state_changed(w, state)
    assert ("_sync_results_overlay", (state,), {}) in w.log
    assert ("reset_results_overlay_cleared", (), {}) not in w.log
    assert ("request_refresh", (), {}) not in w.log


def test_playback_does_not_rebuild_the_overlay_on_every_frame() -> None:
    previous = _state(current_frame_index=5, is_playing=True)
    state = _state(current_frame_index=6, is_playing=True)
    w = FakeWindow(overlay_sync_uid=None, last_overlay_state=previous)
    w._overlay_sync_instance_uid = None
    state_changed.on_state_changed(w, state)
    assert ("_sync_results_overlay", (), {}) not in w.log


def test_stopping_playback_rebuilds_the_overlay_once() -> None:
    previous = _state(current_frame_index=6, is_playing=True)
    state = _state(current_frame_index=6, is_playing=False)
    w = FakeWindow(overlay_sync_uid=None, last_overlay_state=previous)
    w._overlay_sync_instance_uid = None
    state_changed.on_state_changed(w, state)
    assert ("_sync_results_overlay", (state,), {}) in w.log


def test_a_scroll_drag_defers_the_overlay() -> None:
    previous = _state(current_frame_index=5)
    state = _state(current_frame_index=9)
    w = FakeWindow(overlay_sync_uid=None, last_overlay_state=previous, scroll_active=True)
    w._overlay_sync_instance_uid = None
    state_changed.on_state_changed(w, state)
    assert ("_sync_results_overlay", (), {}) not in w.log


def test_the_last_overlay_state_is_updated() -> None:
    state = _state()
    w = FakeWindow()
    state_changed.on_state_changed(w, state)
    assert w._last_overlay_state is state


def test_the_focus_view_syncs_only_when_active() -> None:
    state = _state()
    w = FakeWindow(focus_layout_active=True)
    state_changed.on_state_changed(w, state)
    assert ("_sync_focus_view", (), {}) in w.log
    w2 = FakeWindow(focus_layout_active=False)
    state_changed.on_state_changed(w2, state)
    assert ("_sync_focus_view", (), {}) not in w2.log


def test_the_calculation_plate_mirrors_the_snapshot() -> None:
    snapshot = SimpleNamespace(calculations="CALC")
    state = _state(measurement_snapshot=snapshot)
    w = FakeWindow()
    state_changed.on_state_changed(w, state)
    assert ("set_calculations", ("CALC",), {"has_study": False}) in w.log


def test_a_missing_snapshot_clears_the_calculation_plate() -> None:
    state = _state()
    w = FakeWindow()
    state_changed.on_state_changed(w, state)
    assert ("set_calculations", (None,), {"has_study": False}) in w.log


def test_multiview_panes_mirror_the_frame() -> None:
    state = _state(current_frame_index=11)
    w = FakeWindow(multiview_enabled=True)
    state_changed.on_state_changed(w, state)
    assert ("sync_left_pane", (), {}) in w.log
    assert ("on_main_frame_changed", (11,), {}) in w.log


def test_multiview_is_skipped_outside_comparison() -> None:
    w = FakeWindow(multiview_enabled=False)
    state_changed.on_state_changed(w, _state())
    assert ("sync_left_pane", (), {}) not in w.log
    assert ("on_main_frame_changed", (), {}) not in w.log
