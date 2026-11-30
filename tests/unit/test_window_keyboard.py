"""Unit tests for the MainWindow key-press routing chain (seam 68).

``presentation.window.keyboard`` decides which consumer gets a key press,
in order: the viewer's label picker, the multiview blocked-shortcut guard,
the tool-panel favourites, the panel search, playback gating, the
measurement/contour/doppler tool shortcuts, deletion and cancellation,
and the ghost-overlay keys.  Unmatched keys fall through (``False``).
The shortcut matching is monkeypatched; every consumer is a recorder.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.window import keyboard

pytestmark = pytest.mark.gui


class FakeEvent:
    def __init__(self, *, matches=(), key=Qt.Key.Key_Space, auto_repeat=False) -> None:
        self.matches = set(matches)
        self._key = key
        self._auto_repeat = auto_repeat
        self.accepted = False

    def isAutoRepeat(self) -> bool:
        return self._auto_repeat

    def key(self):
        return self._key

    def accept(self) -> None:
        self.accepted = True


class FakeCapabilities:
    def __init__(self, ai_segmentation: bool = False) -> None:
        self.ai_segmentation = ai_segmentation


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, *args))
        return result

    return call


class FakeViewer:
    def __init__(self, *, picker_visible: bool = False, picker_handled: bool = False) -> None:
        self.log: list = []
        self.is_label_picker_visible = lambda: picker_visible
        self.handle_label_picker_key = _recorder(self.log, "picker_key", picker_handled)
        self.toggle_linear_caliper = _recorder(self.log, "toggle_linear_caliper")
        self.cycle_caliper_label = _recorder(self.log, "cycle_caliper_label")
        self.start_contour = _recorder(self.log, "start_contour", True)
        self.start_model_contour = _recorder(self.log, "start_model_contour", True)
        self.finish_contour = _recorder(self.log, "finish_contour", False)
        self.rollback_freehand_segment = _recorder(self.log, "rollback_freehand", False)
        self._delete_selected_caliper = _recorder(self.log, "delete_caliper", False)
        self.delete_contour_for_current_phase = _recorder(self.log, "delete_contour", False)
        self.contours = _recorder(self.log, "contours", [])
        self.toggle_ghost_mode = _recorder(self.log, "toggle_ghost_mode", "off")
        self.set_ghost_mode = _recorder(self.log, "set_ghost_mode")
        self.cycle_neighbor_ghost = _recorder(self.log, "cycle_neighbor_ghost")
        self.ghost_mode = "off"
        self.doppler = SimpleNamespace(
            get_tool_mode=_recorder(self.log, "get_tool_mode", "none"),
            set_tool_mode=_recorder(self.log, "set_tool_mode"),
            finish_trace=_recorder(self.log, "finish_trace", False),
        )


def _viewer(**kw) -> FakeViewer:
    return FakeViewer(**kw)


class FakeWindow:
    def __init__(self, v: FakeViewer, *, multiview: bool = False) -> None:
        self.log: list = []
        self._active_viewer = None
        self._viewer = v
        self._multiview_enabled = lambda: multiview
        self._profile_name = "default"
        self._MULTIVIEW_BLOCKED_SHORTCUTS = ("block_me",)
        self._multiview_tool_blocked = _recorder(self.log, "multiview_tool_blocked", True)
        self._tool_panel = SimpleNamespace(
            is_v2=True,
            activate_favorite=_recorder(self.log, "activate_favorite", True),
        )
        self._focus_panel_search = _recorder(self.log, "focus_panel_search")
        self._controller = SimpleNamespace(
            state_manager=SimpleNamespace(snapshot=SimpleNamespace(decode_in_progress=False)),
            toggle_playback=_recorder(self.log, "toggle_playback"),
            clear_manual_calibration=_recorder(self.log, "clear_manual_calibration"),
            on_contours_changed=_recorder(self.log, "on_contours_changed"),
        )
        self._multiview = SimpleNamespace(
            toggle_play=_recorder(self.log, "toggle_play"),
            session=SimpleNamespace(active_pane="pane-1"),
        )
        self._sync_tool_button_active = _recorder(self.log, "sync_tool_button_active")
        self._toggle_calibration_tool = _recorder(self.log, "toggle_calibration_tool")
        self._show_hint = _recorder(self.log, "show_hint")
        self._show_status = _recorder(self.log, "show_status")
        self._start_doppler_interval_tool = _recorder(self.log, "start_doppler_interval_tool")
        self._ensure_doppler_ready = _recorder(self.log, "ensure_doppler_ready", True)
        self._on_doppler_trace_tool = _recorder(self.log, "on_doppler_trace_tool")
        self._refine_active_contour = _recorder(self.log, "refine_active_contour")
        self._profile_capabilities = FakeCapabilities()
        self._request_auto_segment_shortcut = _recorder(self.log, "request_auto_segment")
        self._cancel_active_tool = _recorder(self.log, "cancel_active_tool")


def _patch(monkeypatch) -> None:
    monkeypatch.setattr(keyboard, "event_matches_shortcut", lambda ev, sid, *, exact_modifiers=True: sid in ev.matches)
    monkeypatch.setattr(
        keyboard, "shortcuts_for_profile", lambda _profile: (SimpleNamespace(id="block_me"),)
    )
    monkeypatch.setattr(keyboard, "favorite_shortcut_index", lambda ev: getattr(ev, "favorite_index", None))
    monkeypatch.setattr(keyboard, "shortcut_label", lambda _sid, **_kw: "LBL")


@pytest.fixture(autouse=True)
def _patched(monkeypatch):
    _patch(monkeypatch)


def test_the_label_picker_consumes_the_key_first() -> None:
    v = _viewer(picker_visible=True, picker_handled=True)
    w = FakeWindow(v)
    ev = FakeEvent()
    assert keyboard.handle_key_press(w, ev) is True
    assert v.log == [("picker_key", ev)]
    assert ev.accepted is False  # the picker consumed it before the chain


def test_an_unhandled_label_picker_key_falls_through_the_chain() -> None:
    v = _viewer(picker_visible=True, picker_handled=False)
    w = FakeWindow(v)
    assert keyboard.handle_key_press(w, FakeEvent()) is False


def test_a_blocked_shortcut_is_swallowed_in_multiview() -> None:
    v = _viewer()
    w = FakeWindow(v, multiview=True)
    ev = FakeEvent(matches=("block_me",))
    assert keyboard.handle_key_press(w, ev) is True
    assert ev.accepted is True
    assert w.log == [("multiview_tool_blocked", "hotkey")]


def test_an_unblocked_shortcut_passes_multiview_guard() -> None:
    v = _viewer()
    w = FakeWindow(v, multiview=True)
    assert keyboard.handle_key_press(w, FakeEvent()) is False
    assert w.log == []


def test_multiview_mode_skips_the_panel_favourites() -> None:
    v = _viewer()
    w = FakeWindow(v, multiview=True)
    ev = FakeEvent()
    ev.favorite_index = 3
    assert keyboard.handle_key_press(w, ev) is False
    assert ("activate_favorite", 3) not in w.log


def test_the_favourite_shortcut_activates_the_v2_panel() -> None:
    v = _viewer()
    w = FakeWindow(v)
    ev = FakeEvent()
    ev.favorite_index = 3
    assert keyboard.handle_key_press(w, ev) is True
    assert w.log == [("activate_favorite", 3)]
    assert ev.accepted is True


def test_a_refusing_favourite_falls_through() -> None:
    v = _viewer()
    w = FakeWindow(v)
    ev = FakeEvent()
    ev.favorite_index = 3
    w._tool_panel.activate_favorite = _recorder(w.log, "activate_favorite", False)
    assert keyboard.handle_key_press(w, ev) is False


def test_an_auto_repeat_favourite_is_ignored() -> None:
    v = _viewer()
    w = FakeWindow(v)
    ev = FakeEvent(auto_repeat=True)
    ev.favorite_index = 3
    assert keyboard.handle_key_press(w, ev) is False
    assert w.log == []


def test_panel_search_focuses_the_v2_panel_search_box() -> None:
    v = _viewer()
    w = FakeWindow(v)
    ev = FakeEvent(matches=("panel_search",))
    assert keyboard.handle_key_press(w, ev) is True
    assert w.log == [("focus_panel_search",)]
    assert ev.accepted is True


def test_play_pause_is_swallowed_while_a_decode_is_running() -> None:
    v = _viewer()
    w = FakeWindow(v)
    w._controller.state_manager.snapshot.decode_in_progress = True
    ev = FakeEvent(matches=("play_pause",))
    assert keyboard.handle_key_press(w, ev) is True
    assert w.log == []


def test_play_pause_drives_shared_multiview_playback() -> None:
    v = _viewer()
    w = FakeWindow(v, multiview=True)
    ev = FakeEvent(matches=("play_pause",))
    assert keyboard.handle_key_press(w, ev) is True
    assert w.log == [("toggle_play", "pane-1")]


def test_play_pause_toggles_single_view_playback() -> None:
    v = _viewer()
    w = FakeWindow(v)
    ev = FakeEvent(matches=("play_pause",))
    assert keyboard.handle_key_press(w, ev) is True
    assert w.log == [("toggle_playback",)]


def test_the_caliper_shortcut_toggles_and_syncs() -> None:
    v = _viewer()
    w = FakeWindow(v)
    ev = FakeEvent(matches=("caliper",))
    assert keyboard.handle_key_press(w, ev) is True
    assert v.log == [("toggle_linear_caliper",)]
    assert w.log == [("sync_tool_button_active",)]


def test_the_calibration_shortcuts_route_to_the_tool_and_the_clear() -> None:
    v = _viewer()
    w = FakeWindow(v)
    assert keyboard.handle_key_press(w, FakeEvent(matches=("calibration_toggle",))) is True
    assert w.log == [("toggle_calibration_tool",)]
    w2 = FakeWindow(v)
    assert keyboard.handle_key_press(w2, FakeEvent(matches=("calibration_clear",))) is True
    assert w2.log == [("clear_manual_calibration",)]


def test_a_started_manual_contour_hints_the_ma_sequence() -> None:
    v = _viewer()
    w = FakeWindow(v)
    ev = FakeEvent(matches=("manual_contour",))
    assert keyboard.handle_key_press(w, ev) is True
    assert ("start_contour",) in v.log
    assert ("show_hint", "Manual contour: click MA septal, lateral, then arc") in w.log
    assert ("sync_tool_button_active",) in w.log


def test_a_refused_manual_contour_reports_status() -> None:
    v = _viewer()
    w = FakeWindow(v)
    v.start_contour = _recorder(v.log, "start_contour", False)
    assert keyboard.handle_key_press(w, FakeEvent(matches=("manual_contour",))) is True
    assert ("show_status", "Load a frame first (or finish the active contour)") in w.log


def test_an_active_doppler_tool_mode_switches_model_contour_to_peak() -> None:
    v = _viewer()
    w = FakeWindow(v)
    v.doppler.get_tool_mode = _recorder(v.log, "get_tool_mode", "trace")
    assert keyboard.handle_key_press(w, FakeEvent(matches=("model_contour",))) is True
    assert ("set_tool_mode", "peak") in v.log
    assert ("show_hint", "Doppler peak (LBL)") in w.log


def test_model_contour_starts_the_mbs_lite_flow() -> None:
    v = _viewer()
    w = FakeWindow(v)
    assert keyboard.handle_key_press(w, FakeEvent(matches=("model_contour",))) is True
    assert ("start_model_contour",) in v.log
    assert ("show_hint", "MBS-lite: click MA septal, lateral, then apex") in w.log


def test_the_vti_trace_shortcut_needs_a_ready_doppler() -> None:
    v = _viewer()
    w = FakeWindow(v)
    assert keyboard.handle_key_press(w, FakeEvent(matches=("vti_trace",))) is True
    assert ("ensure_doppler_ready",) in w.log
    assert ("on_doppler_trace_tool", "VTI") in w.log
    assert ("sync_tool_button_active",) in w.log


def test_auto_segment_requires_the_capability() -> None:
    v = _viewer()
    w = FakeWindow(v)
    assert keyboard.handle_key_press(w, FakeEvent(matches=("auto_segment",))) is False
    assert w.log == []
    w._profile_capabilities = FakeCapabilities(ai_segmentation=True)
    assert keyboard.handle_key_press(w, FakeEvent(matches=("auto_segment",))) is True
    assert w.log == [("request_auto_segment",)]


def test_finish_tool_finishes_an_active_trace_first() -> None:
    v = _viewer()
    w = FakeWindow(v)
    v.doppler.get_tool_mode = _recorder(v.log, "get_tool_mode", "trace")
    v.doppler.finish_trace = _recorder(v.log, "finish_trace", True)
    assert keyboard.handle_key_press(w, FakeEvent(matches=("finish_tool",))) is True
    assert ("finish_trace",) in v.log
    assert ("finish_contour",) not in v.log
    assert ("sync_tool_button_active",) in w.log


def test_backspace_rolls_back_the_freehand_segment() -> None:
    v = _viewer()
    w = FakeWindow(v)
    v.rollback_freehand_segment = _recorder(v.log, "rollback_freehand", True)
    ev = FakeEvent(matches=("delete_selection",), key=Qt.Key.Key_Backspace)
    assert keyboard.handle_key_press(w, ev) is True
    assert ("rollback_freehand",) in v.log
    assert ("delete_caliper",) not in v.log


def test_delete_selection_removes_the_selected_caliper_first() -> None:
    v = _viewer()
    w = FakeWindow(v)
    v._delete_selected_caliper = _recorder(v.log, "delete_caliper", True)
    ev = FakeEvent(matches=("delete_selection",))
    assert keyboard.handle_key_press(w, ev) is True
    assert ("delete_caliper",) in v.log
    assert ("show_status", tr("status.caliper_deleted")) in w.log


def test_delete_selection_falls_back_to_the_phase_contour() -> None:
    v = _viewer()
    w = FakeWindow(v)
    v.delete_contour_for_current_phase = _recorder(v.log, "delete_contour", True)
    assert keyboard.handle_key_press(w, FakeEvent(matches=("delete_selection",))) is True
    assert ("on_contours_changed", []) in w.log
    assert ("show_status", tr("status.contour_deleted")) in w.log


def test_cancel_tool_cancels_and_syncs() -> None:
    v = _viewer()
    w = FakeWindow(v)
    assert keyboard.handle_key_press(w, FakeEvent(matches=("cancel_tool",))) is True
    assert w.log == [("cancel_active_tool",), ("sync_tool_button_active",)]


def test_the_ghost_keys_drive_the_temporal_fusion_modes() -> None:
    v = _viewer()
    w = FakeWindow(v)
    assert keyboard.handle_key_press(w, FakeEvent(matches=("ghost_toggle",))) is True
    assert ("toggle_ghost_mode",) in v.log
    assert ("show_hint", "Ghost: off") in w.log

    w2 = FakeWindow(v)
    assert keyboard.handle_key_press(w2, FakeEvent(matches=("ghost_neighbor",))) is True
    assert ("set_ghost_mode", "neighbor") in v.log

    w3 = FakeWindow(v)
    assert keyboard.handle_key_press(w3, FakeEvent(matches=("ghost_previous",))) is True
    assert ("cycle_neighbor_ghost", -1) in v.log

    w4 = FakeWindow(v)
    assert keyboard.handle_key_press(w4, FakeEvent(matches=("ghost_next",))) is True
    assert ("cycle_neighbor_ghost", 1) in v.log


def test_an_unmatched_key_falls_through_to_qt() -> None:
    v = _viewer()
    w = FakeWindow(v)
    ev = FakeEvent()
    assert keyboard.handle_key_press(w, ev) is False
    assert w.log == [] and v.log == []
    assert ev.accepted is False
