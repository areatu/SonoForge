"""Unit tests for installing window-level keyboard shortcuts (seam 105).

``presentation.window.install_shortcuts.install_shortcuts`` builds the
shortcut dispatch table, hooks ``QApplication.focusChanged`` and
registers ``QShortcut`` bindings for the active profile;
``MainWindow._install_shortcuts`` delegates to it.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.keyboard_shortcuts import main_window_shortcuts
from echo_personal_tool.presentation.window.install_shortcuts import install_shortcuts

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class _FakeWindow:
    def __init__(self, profile: str = "full") -> None:
        self._profile_name = profile
        self._viewer = SimpleNamespace(toggle_linear_caliper=lambda: None)
        self._gallery = SimpleNamespace(
            select_previous_instance=lambda: None,
            select_next_instance=lambda: None,
        )
        self.protocol = SimpleNamespace(skip=lambda: None)
        self._presenter = SimpleNamespace(toggle=lambda: None)
        self.report_coordinator = SimpleNamespace(toggle_mode=lambda: None)
        self.toggle_focus_mode = lambda: None
        self.cycled: list[int] = []
        self.focus_events: list[tuple[object, object]] = []
        self._shortcut_handlers: dict = {}

        for attr in (
            "_open_folder",
            "_open_orthanc_dialog",
            "_start_manual_contour_shortcut",
            "_start_model_contour_shortcut",
            "_request_auto_segment_shortcut",
            "_finish_active_tool_shortcut",
            "_cancel_active_tool",
            "_delete_current_contour",
            "_undo_measurement",
            "_redo_measurement",
            "_toggle_gallery_shortcut",
            "_toggle_fullscreen_shortcut",
            "_open_empty_tab_shortcut",
            "_open_command_palette",
            "_close_active_tab_shortcut",
            "_focus_start_page_search",
        ):
            setattr(self, attr, lambda: None)

    def _cycle_tab(self, step: int) -> None:
        self.cycled.append(step)

    def _on_application_focus_changed(self, old: object, focused: object) -> None:
        self.focus_events.append((old, focused))


def test_the_window_delegates_installing_shortcuts(monkeypatch, make_main_window) -> None:
    import echo_personal_tool.presentation.main_window as main_window_module

    calls: list[object] = []

    def recorder(window):
        calls.append(window)
        return install_shortcuts(window)

    monkeypatch.setattr(main_window_module, "install_shortcuts", recorder)

    window = make_main_window()

    assert calls == [window]


def test_registers_every_profile_shortcut_and_hooks_focus(monkeypatch) -> None:
    import echo_personal_tool.presentation.window.install_shortcuts as mod

    installed: list[tuple[object, str, object]] = []
    locked: list[object] = []
    connected: list[object] = []
    fake_app = SimpleNamespace(
        focusChanged=SimpleNamespace(connect=connected.append),
        focusWidget=lambda: "FOCUSED",
    )

    monkeypatch.setattr(
        mod,
        "install_qshortcuts",
        lambda win, sid, handler: installed.append((win, sid, handler)),
    )
    monkeypatch.setattr(mod, "lock_window_session", locked.append)

    fake = _FakeWindow(profile="presenter")
    with monkeypatch.context() as m:
        m.setattr(mod.QApplication, "instance", staticmethod(lambda: fake_app))
        install_shortcuts(fake)

    expected_ids = [s.id for s in main_window_shortcuts("presenter")]
    assert [sid for _, sid, _ in installed] == expected_ids
    assert set(expected_ids) <= set(fake._shortcut_handlers)
    assert connected == [fake._on_application_focus_changed]
    assert fake.focus_events == [(None, "FOCUSED")]

    fake._shortcut_handlers["next_tab"]()
    fake._shortcut_handlers["previous_tab"]()
    fake._shortcut_handlers["lock_session"]()
    assert fake.cycled == [1, -1]
    assert locked == [fake]
