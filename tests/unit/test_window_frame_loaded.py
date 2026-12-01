"""Unit tests for the frame-loaded handler (seam 77).

``presentation.window.frame_loaded`` routes every decoded frame: playback
and scroll take the fast path, an instance switch swaps atomically (strain
window closed, ED/ES pins reset, Doppler/M-mode restored, report frame
resumed), the plain path shows and arms the calibration when the controller
asks, and the prepared-anatomy render follows the displayed frame.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.presentation.window import frame_loaded

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeViewer:
    def __init__(self) -> None:
        self.log: list = []
        self.show_frame_fast = _recorder(self.log, "show_frame_fast")
        self.show_frame = _recorder(self.log, "show_frame")
        self.reposition_overlays = _recorder(self.log, "reposition_overlays")
        self.tags_overlay = SimpleNamespace(refresh=_recorder(self.log, "tags_refresh"))
        self._refresh_frame_overlays = _recorder(self.log, "refresh_frame_overlays")
        self._auto_calibration_succeeded = True
        self.show_calibration_ok_overlay = _recorder(self.log, "calibration_ok_overlay")
        self.start_calibration_caliper = _recorder(self.log, "start_calibration_caliper", False)
        self.frame_shape = (64, 64)


class FakeWindow:
    def __init__(self, *, playing: bool = False, scroll: bool = False) -> None:
        self.log: list = []
        self._click_to_frame_started_at = None
        self._slider_navigating = False
        self._viewer = FakeViewer()
        self._controller = SimpleNamespace(
            state_manager=SimpleNamespace(
                snapshot=SimpleNamespace(
                    is_playing=playing,
                    instance=SimpleNamespace(path="/x.dcm"),
                    current_frame_index=7,
                )
            ),
            is_scroll_active=lambda: scroll,
            toggle_playback=_recorder(self.log, "toggle_playback"),
            needs_manual_calibration=lambda: False,
            try_auto_depth_calibration=_recorder(self.log, "try_auto_calibration", False),
        )
        self._pending_swap_uid = "uid-9"
        self._strain_window = SimpleNamespace(close=_recorder(self.log, "strain_close"))
        self._manual_ed_frame = 3
        self._manual_es_frame = 9
        self._user_preferences = SimpleNamespace(auto_play=False)
        self._displayed_frame_source = None
        self._displayed_frame_index = None
        self._prepared_anatomy = SimpleNamespace(
            annotation=None,
            render=_recorder(self.log, "prepared_render"),
        )
        self._prepared_source_matches = _recorder(self.log, "prepared_matches", True)
        self._prepared_display_index = None
        self._clear_prepared_anatomy = _recorder(self.log, "clear_prepared")
        self._presenter = SimpleNamespace(forward_frame=_recorder(self.log, "forward_frame"))
        self.report_coordinator = SimpleNamespace(resume_pending_frame=_recorder(self.log, "resume_pending_frame"))
        self._show_status = _recorder(self.log, "show_status")
        self._restore_doppler_for_current_instance = _recorder(self.log, "restore_doppler")
        self._restore_mmode_for_current_instance = _recorder(self.log, "restore_mmode")
        self._sync_doppler_tool_availability = _recorder(self.log, "sync_doppler_tools")


def _image() -> np.ndarray:
    return np.zeros((4, 4), dtype=np.uint8)


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(frame_loaded, "tr", lambda key, **kw: f"TR[{key}]|{kw}" if kw else f"TR[{key}]")


def test_the_fast_path_serves_playback() -> None:
    w = FakeWindow(playing=True)
    frame_loaded.on_frame_loaded(w, _image())
    entries = [entry[0] for entry in w._viewer.log]
    assert "show_frame_fast" in entries
    assert "reposition_overlays" not in entries  # the fast path skips the full render


def test_the_fast_path_serves_scroll() -> None:
    w = FakeWindow(scroll=True)
    frame_loaded.on_frame_loaded(w, _image())
    entries = [entry[0] for entry in w._viewer.log]
    assert "show_frame_fast" in entries
    assert "reposition_overlays" not in entries


def test_the_instance_switch_swaps_atomically() -> None:
    w = FakeWindow()
    w._click_to_frame_started_at = 100.0  # perf_counter timestamp of the click
    w._pending_swap_uid = "uid-9"
    frame_loaded.on_frame_loaded(w, _image())
    assert ("strain_close", (), {}) in w.log
    assert w._strain_window is None
    assert w._manual_ed_frame is None and w._manual_es_frame is None
    assert w._pending_swap_uid is None
    entries = [entry[0] for entry in w._viewer.log]
    assert "show_frame" in entries
    assert "reposition_overlays" in entries
    assert ("restore_doppler", (), {}) in w.log
    assert ("restore_mmode", (), {}) in w.log
    assert ("sync_doppler_tools", (), {}) in w.log
    assert ("resume_pending_frame", (), {}) in w.log
    assert ("tags_refresh", (), {}) in w._viewer.log
    assert ("refresh_frame_overlays", (), {}) in w._viewer.log


def test_the_instance_switch_arms_auto_play_when_configured() -> None:
    w = FakeWindow()
    w._user_preferences = SimpleNamespace(auto_play=True)
    frame_loaded.on_frame_loaded(w, _image())
    assert ("toggle_playback", (), {}) in w.log


def test_the_plain_path_runs_the_full_render() -> None:
    w = FakeWindow()
    w._pending_swap_uid = None
    frame_loaded.on_frame_loaded(w, _image())
    entries = [entry[0] for entry in w._viewer.log]
    assert "show_frame" in entries
    assert "reposition_overlays" in entries
    assert ("restore_doppler", (), {}) in w.log
    assert ("resume_pending_frame", (), {}) not in w.log  # only on a swap


def test_the_plain_path_never_autoplays_after_slider_navigation() -> None:
    w = FakeWindow()
    w._pending_swap_uid = None
    w._user_preferences = SimpleNamespace(auto_play=True)
    w._slider_navigating = True
    frame_loaded.on_frame_loaded(w, _image())
    assert ("toggle_playback", (), {}) not in w.log
    assert w._slider_navigating is False  # consumed by the handler


def test_needing_manual_calibration_arms_the_caliper(monkeypatch) -> None:
    w = FakeWindow()
    w._pending_swap_uid = None
    w._controller.needs_manual_calibration = lambda: True
    w._controller.try_auto_depth_calibration = _recorder(w.log, "try_auto_calibration", False)
    w._viewer.start_calibration_caliper = _recorder(w._viewer.log, "start_calibration_caliper", True)
    frame_loaded.on_frame_loaded(w, _image())
    assert w._viewer._auto_calibration_succeeded is False
    assert ("start_calibration_caliper", (), {}) in w._viewer.log
    assert any("calibration_click" in str(entry) for entry in w.log)


def test_auto_depth_calibration_success_shows_the_overlay() -> None:
    w = FakeWindow()
    w._pending_swap_uid = None
    w._controller.needs_manual_calibration = lambda: True
    w._controller.try_auto_depth_calibration = _recorder(w.log, "try_auto_calibration", True)
    frame_loaded.on_frame_loaded(w, _image())
    assert ("calibration_ok_overlay", (), {}) in w._viewer.log
    assert ("start_calibration_caliper", (), {}) not in w._viewer.log


def test_the_displayed_frame_bookkeeping_follows_the_state() -> None:
    w = FakeWindow()
    frame_loaded.on_frame_loaded(w, _image())
    assert w._displayed_frame_index == 7
    assert str(w._displayed_frame_source) == "/x.dcm"


def test_the_prepared_anatomy_renders_when_the_source_matches() -> None:
    w = FakeWindow()
    w._prepared_anatomy = SimpleNamespace(annotation=object(), render=_recorder(w.log, "prepared_render"))
    frame_loaded.on_frame_loaded(w, _image())
    assert ("prepared_matches", (w._controller.state_manager.snapshot,), {}) in w.log
    assert ("prepared_render", (7, (64, 64)), {}) in w.log


def test_a_mismatching_prepared_source_is_cleared() -> None:
    w = FakeWindow()
    w._prepared_anatomy = SimpleNamespace(annotation=object(), render=_recorder(w.log, "prepared_render"))
    w._prepared_source_matches = _recorder(w.log, "prepared_matches", False)
    frame_loaded.on_frame_loaded(w, _image())
    assert ("clear_prepared", (), {}) in w.log
    assert [entry[0] for entry in w.log].count("prepared_render") == 0


def test_the_presenter_receives_the_pixels() -> None:
    w = FakeWindow()
    image = _image()
    frame_loaded.on_frame_loaded(w, image)
    assert ("forward_frame", (image,), {}) in w.log
