"""Real runtime hand-off, plus modal startup paths with a controlled backend."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QDialog

from echo_personal_tool import launch
from echo_personal_tool.presentation.busy_indicator import BusySpinner
from echo_personal_tool.presentation.startup_splash import STAGES, StartupSplash

pytestmark = pytest.mark.gui


@pytest.fixture
def runtime(monkeypatch, make_app_services):
    import echo_personal_tool.main as runtime

    services = make_app_services()
    monkeypatch.setattr(sys, "argv", ["sonoforge"])
    monkeypatch.setattr(runtime, "build_app_services", lambda *args, **kwargs: services)
    monkeypatch.setattr(
        "echo_personal_tool.infrastructure.user_preferences.load_user_preferences", lambda: services.preferences
    )
    monkeypatch.setattr("echo_personal_tool.infrastructure.runtime_setup.check_models", lambda: True)
    for name in ("_schedule_ui_scale_hint", "_schedule_measurement_persistence_notice", "_schedule_reference_preload"):
        monkeypatch.setattr(runtime, name, lambda *args: None)
    monkeypatch.setattr(runtime, "_is_frozen", True)
    return runtime, services


def test_real_launch_paints_once_before_splash_finishes_and_restores_session(runtime, qapp, qtbot, monkeypatch):
    module, services = runtime
    windows = []
    events = []
    restored = []
    original = module.MainWindow

    class WindowEvents(QObject):
        def eventFilter(self, watched, event):
            if event.type() in (QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.Paint):
                events.append(event.type())
            return False

    recorder = WindowEvents()

    def create_window(**kwargs):
        window = original(**kwargs)
        qtbot.addWidget(window)
        window.installEventFilter(recorder)
        windows.append(window)
        return window

    def restore(window, preferences):
        splash = next(w for w in QApplication.topLevelWidgets() if isinstance(w, StartupSplash))
        assert not splash.isVisible()
        restored.append(window)
        return "none"

    def event_loop():
        qtbot.waitUntil(lambda: bool(restored), timeout=10000)
        assert windows[0].isVisible()
        assert events.count(QEvent.Type.Show) == 1
        assert QEvent.Type.Hide not in events
        assert QEvent.Type.Paint in events
        return 0

    monkeypatch.setattr(module, "MainWindow", create_window)
    monkeypatch.setattr(module, "_schedule_last_session", restore)
    monkeypatch.setattr(qapp, "exec", event_loop)
    assert launch.main() == 0
    assert restored == windows


def test_login_cancellation_hides_splash_before_constructing_dialog(runtime, monkeypatch):
    from dataclasses import replace

    module, services = runtime
    user_session = SimpleNamespace(is_multi_user_enabled=lambda: True, current_user=None)
    services = replace(services, user_session=user_session)
    monkeypatch.setattr(module, "build_app_services", lambda *args, **kwargs: services)
    observed = []

    def dialog(*args, **kwargs):
        splash = next(w for w in QApplication.topLevelWidgets() if isinstance(w, StartupSplash))
        observed.append(splash)
        assert not splash.isVisible()
        return SimpleNamespace(exec=lambda: QDialog.DialogCode.Rejected)

    monkeypatch.setattr("echo_personal_tool.presentation.user_login_dialog.UserLoginDialog", dialog)
    assert launch.main() == 0
    assert observed and not observed[0].isVisible()


def test_setup_dialog_is_not_covered_by_splash(runtime, qapp, monkeypatch):
    module, services = runtime
    observed = []
    monkeypatch.setattr("echo_personal_tool.infrastructure.runtime_setup.check_models", lambda: False)

    def setup():
        splash = next(w for w in QApplication.topLevelWidgets() if isinstance(w, StartupSplash))
        observed.append(splash)
        assert not splash.isVisible()
        raise OSError("setup unavailable")

    monkeypatch.setattr("echo_personal_tool.infrastructure.runtime_setup.show_setup_dialog", setup)
    # Stop before real construction; finally still dismisses the resumed splash.
    monkeypatch.setattr(module, "AppController", Mock(side_effect=RuntimeError("stop after setup")))
    with pytest.raises(RuntimeError, match="stop after setup"):
        launch.main()
    assert observed and not observed[0].isVisible()


def test_stage_sequence_follows_work_not_timers(runtime, qapp, qtbot, monkeypatch):
    module, services = runtime
    stages = []
    original = StartupSplash.stage

    def record(self, name):
        stages.append(name)
        original(self, name)

    monkeypatch.setattr(StartupSplash, "stage", record)
    monkeypatch.setattr(module, "AppController", Mock(side_effect=RuntimeError("workspace failed")))
    with pytest.raises(RuntimeError, match="workspace failed"):
        launch.main()
    # configure() repaints the current stage after a possible login.
    unique = list(dict.fromkeys(stages))
    assert unique == list(STAGES[:-1])
    assert "window" not in stages


def test_accepted_login_refreshes_splash_before_workspace_construction(runtime, monkeypatch):
    from dataclasses import replace

    from PySide6.QtWidgets import QLabel

    module, services = runtime
    selected = replace(services.preferences, language="en", theme_mode="light", reduce_motion=True)
    services = replace(
        services,
        user_session=SimpleNamespace(is_multi_user_enabled=lambda: True, current_user=None),
        io=replace(services.io, load_preferences=lambda: selected),
    )
    monkeypatch.setattr(module, "build_app_services", lambda *args, **kwargs: services)
    monkeypatch.setattr(
        "echo_personal_tool.presentation.user_login_dialog.UserLoginDialog",
        lambda *args, **kwargs: SimpleNamespace(exec=lambda: QDialog.DialogCode.Accepted),
    )
    observed = []

    def construct_controller(authenticated_services):
        splash = next(w for w in QApplication.topLevelWidgets() if isinstance(w, StartupSplash))
        assert splash.isVisible()
        assert splash.findChild(QLabel, "splashStage_workspace").text() == "Building workspace…"
        assert not any(ring.is_animating for ring in splash.findChildren(BusySpinner))
        observed.append(authenticated_services.preferences)
        raise RuntimeError("stop after authentication")

    monkeypatch.setattr(module, "AppController", construct_controller)
    with pytest.raises(RuntimeError, match="stop after authentication"):
        launch.main()
    assert observed and observed[0].language == "en" and observed[0].theme_mode == "light"
