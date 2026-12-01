"""Unit tests for the main window close event (seam 79).

``presentation.window.close_event`` refuses the close while an Orthanc
download is active, while M-mode runs, when prepared anatomy discard is
declined, when unsaved measurements cannot settle or when the
measurement persistence repository fails to shut down.  On success it
disposes prepared-anatomy tools once, unwinds multiview, shuts the user
session and worker pool down, clears the Orthanc cache on demand,
disconnects the application focus hook and defers to the parent class.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.window import close_event

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeWindow:
    def __init__(
        self,
        *,
        persistence="repo",
        mmode_active=False,
        fullscreen=False,
        multiview=False,
        presenter_active=False,
        clear_on_exit=True,
    ) -> None:
        self.log: list = []
        self._download_coordinator = SimpleNamespace(
            has_active_download=_recorder(self.log, "has_active_download", False),
            show_active_dialog=_recorder(self.log, "show_active_dialog"),
            close_idle_dialog=_recorder(self.log, "close_idle_dialog"),
            clear_all=_recorder(self.log, "clear_all"),
        )
        self._show_status = _recorder(self.log, "_show_status")
        self._mmode_active = mmode_active
        self._toggle_mmode = _recorder(self.log, "_toggle_mmode")
        self.setFocus = _recorder(self.log, "setFocus")
        self.activateWindow = _recorder(self.log, "activateWindow")
        self._confirm_prepared_discard = _recorder(self.log, "_confirm_prepared_discard", True)
        if persistence == "repo":
            persistence = SimpleNamespace(close=_recorder(self.log, "persistence_close", True))
        self._controller = SimpleNamespace(measurement_persistence=persistence)
        self._settle_unsaved_measurements = _recorder(self.log, "_settle_unsaved_measurements", True)
        self._on_persistence_blocked = _recorder(self.log, "_on_persistence_blocked")
        self._presenter = SimpleNamespace(
            active=presenter_active,
            stop=_recorder(self.log, "presenter_stop"),
        )
        self._prepared_cleanup_done = False
        self._prepared_dirty = True
        self._prepared_draw = SimpleNamespace(dispose=_recorder(self.log, "prepared_draw_dispose"))
        self._prepared_anatomy = SimpleNamespace(dispose=_recorder(self.log, "prepared_anatomy_dispose"))
        self._viewer = SimpleNamespace(
            _view=SimpleNamespace(_prepared_draw_tool="tool"),
            disconnect_display_controls=_recorder(self.log, "disconnect_display_controls"),
        )
        self._is_fullscreen = fullscreen
        self.isFullScreen = lambda: self._is_fullscreen
        self._remove_fullscreen_chrome_filter = _recorder(self.log, "_remove_fullscreen_chrome_filter")
        self._multiview_mode = multiview
        self._tab_coordinator = SimpleNamespace(comparison_origin_tab_id="tab-3")
        self._on_multiview_button = _recorder(self.log, "_on_multiview_button")
        self._multiview = SimpleNamespace(shutdown=_recorder(self.log, "multiview_shutdown"))
        self._user_preferences = SimpleNamespace(orthanc_cache_clear_on_exit=clear_on_exit)
        self._alt_focus_widget = "ALT"
        self._on_application_focus_changed = _recorder(self.log, "_on_application_focus_changed")


class FakeEvent:
    def __init__(self) -> None:
        self.log: list = []

    def ignore(self) -> None:
        self.log.append(("ignore", (), {}))


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(close_event, "tr", lambda key: f"TR[{key}]")
    session_log: list = []
    monkeypatch.setattr(
        close_event,
        "shutdown_window_user_session",
        _recorder(session_log, "shutdown_user_session"),
    )
    super_log: list = []
    fake_main = SimpleNamespace(closeEvent=lambda w, event: super_log.append(("closeEvent", (w, event))))
    monkeypatch.setattr(close_event, "QMainWindow", fake_main)
    return {"super": super_log, "session": session_log}


def test_an_active_download_blocks_the_close() -> None:
    w = FakeWindow()
    w._download_coordinator.has_active_download = _recorder(w.log, "has_active_download", True)
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert ("has_active_download", (), {}) in w.log
    assert ("show_active_dialog", (), {}) in w.log
    assert ("_show_status", ("TR[orthanc.finish_download_before_exit]",), {}) in w.log
    assert ("ignore", (), {}) in event.log
    assert ("close_idle_dialog", (), {}) not in w.log


def test_an_active_mmode_line_closes_the_tool_instead() -> None:
    w = FakeWindow(mmode_active=True)
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert ("_toggle_mmode", (), {}) in w.log
    assert ("setFocus", (), {}) in w.log
    assert ("activateWindow", (), {}) in w.log
    assert ("ignore", (), {}) in event.log
    assert ("_confirm_prepared_discard", (), {}) not in w.log


def test_declining_the_prepared_discard_blocks_the_close() -> None:
    w = FakeWindow()
    w._confirm_prepared_discard = _recorder(w.log, "_confirm_prepared_discard", False)
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert ("ignore", (), {}) in event.log
    assert ("close_idle_dialog", (), {}) not in w.log


def test_unsettled_measurements_block_the_close() -> None:
    persistence_close: list = []
    persistence = SimpleNamespace(close=_recorder(persistence_close, "persistence_close", True))
    w = FakeWindow(persistence=persistence)
    w._settle_unsaved_measurements = _recorder(w.log, "_settle_unsaved_measurements", False)
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert ("_settle_unsaved_measurements", (), {}) in w.log
    assert ("ignore", (), {}) in event.log
    assert persistence_close == []


def test_a_persistence_shutdown_failure_keeps_the_data() -> None:
    persistence = SimpleNamespace(close=_recorder([], "persistence_close", False))
    w = FakeWindow(persistence=persistence)
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert ("_on_persistence_blocked", (), {}) in w.log
    assert ("ignore", (), {}) in event.log
    assert ("clear_all", (), {}) not in w.log


def test_the_happy_path_shuts_everything_down(_patch) -> None:
    w = FakeWindow(multiview=True, presenter_active=True)
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert ("close_idle_dialog", (), {}) in w.log
    assert ("presenter_stop", (), {}) in w.log
    assert ("prepared_draw_dispose", (), {}) in w.log
    assert ("prepared_anatomy_dispose", (), {}) in w.log
    assert w._prepared_cleanup_done is True
    assert w._prepared_dirty is False
    assert w._viewer._view._prepared_draw_tool is None
    assert w._tab_coordinator.comparison_origin_tab_id is None
    assert ("_on_multiview_button", (), {}) in w.log
    assert ("multiview_shutdown", (), {}) in w.log
    assert ("disconnect_display_controls", (), {}) in w.log
    assert ("clear_all", (), {}) in w.log
    assert ("shutdown_user_session", (w,), {}) in _patch["session"]
    assert ("_on_application_focus_changed", ("ALT", None), {}) in w.log
    assert ("_remove_fullscreen_chrome_filter", (), {}) not in w.log


def test_the_parent_class_finishes_the_close(_patch) -> None:
    w = FakeWindow()
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert _patch["super"] == [("closeEvent", (w, event))]


def test_prepared_cleanup_runs_only_once(_patch) -> None:
    w = FakeWindow()
    event = FakeEvent()
    close_event.on_close_event(w, event)
    close_event.on_close_event(w, event)
    assert [e for e in w.log if e[0] == "prepared_draw_dispose"].count(("prepared_draw_dispose", (), {})) == 1


def test_fullscreen_removes_the_chrome_filter(_patch) -> None:
    w = FakeWindow(fullscreen=True)
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert ("_remove_fullscreen_chrome_filter", (), {}) in w.log


def test_the_orthanc_cache_survives_when_clear_on_exit_is_false(_patch) -> None:
    w = FakeWindow(clear_on_exit=False)
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert ("clear_all", (), {}) not in w.log
    assert ("multiview_shutdown", (), {}) in w.log


def test_the_application_focus_hook_is_disconnected(monkeypatch, _patch) -> None:
    disconnect_log: list = []

    def disconnect(*args, **kwargs):
        disconnect_log.append(("disconnect", args, kwargs))
        raise RuntimeError("not connected")

    app = SimpleNamespace(focusChanged=SimpleNamespace(disconnect=disconnect))
    monkeypatch.setattr(close_event, "QApplication", SimpleNamespace(instance=lambda: app))
    w = FakeWindow()
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert ("disconnect", (w._on_application_focus_changed,), {}) in disconnect_log
    assert ("_on_application_focus_changed", ("ALT", None), {}) in w.log


def test_a_busy_worker_pool_is_joined(monkeypatch, _patch) -> None:
    pool_log: list = []
    pool = SimpleNamespace(
        activeThreadCount=lambda: 1,
        waitForDone=_recorder(pool_log, "waitForDone"),
    )
    monkeypatch.setattr(close_event, "QThreadPool", SimpleNamespace(globalInstance=lambda: pool))
    w = FakeWindow()
    event = FakeEvent()
    close_event.on_close_event(w, event)
    assert ("waitForDone", (2000,), {}) in pool_log
