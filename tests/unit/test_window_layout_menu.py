"""Unit tests for building the «Компоновка» submenu (seam 104).

``presentation.window.layout_menu.build_layout_menu`` populates preset
radio actions, tool-button mode radio actions and the «Настроить…»
entry from ``_layout_document``; ``MainWindow._build_layout_menu``
delegates to it.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QMenu

from echo_personal_tool.presentation.layout.layout_settings import LayoutSettingsWidget
from echo_personal_tool.presentation.layout.presets import PRESETS
from echo_personal_tool.presentation.window.layout_menu import build_layout_menu

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class _FakeWindow:
    def __init__(self, preset: str, tool_buttons: str) -> None:
        self._layout_document = SimpleNamespace(preset=preset, tool_buttons=tool_buttons)
        self.selected_presets: list[str] = []
        self.selected_tool_modes: list[str] = []
        self.opened_settings = 0

    def _on_layout_preset_selected(self, preset: str) -> None:
        self.selected_presets.append(preset)

    def _on_layout_tool_buttons_selected(self, mode: str) -> None:
        self.selected_tool_modes.append(mode)

    def _open_layout_settings(self) -> None:
        self.opened_settings += 1


def test_the_window_delegates_building_the_layout_submenu(monkeypatch, make_main_window) -> None:
    import echo_personal_tool.presentation.main_window as main_window_module

    calls: list[tuple[object, object]] = []

    def recorder(window, parent=None):
        calls.append((window, parent))
        return build_layout_menu(window, parent)

    monkeypatch.setattr(main_window_module, "build_layout_menu", recorder)

    window = make_main_window()

    assert any(win is window for win, _ in calls)


def test_preset_radios_reflect_current_preset_and_dispatch_changes() -> None:
    first, second = PRESETS[0], PRESETS[1]
    fake = _FakeWindow(preset=first, tool_buttons=LayoutSettingsWidget.TOOL_BUTTON_MODES[0])

    menu = build_layout_menu(fake)

    assert menu.objectName() == "layoutMenu"
    preset_actions = {
        action.data()[1]: action
        for action in menu.actions()
        if isinstance(action.data(), tuple) and action.data()[0] == "preset"
    }
    assert set(preset_actions) == set(PRESETS)
    assert preset_actions[first].isChecked() is True
    assert preset_actions[second].isChecked() is False

    preset_actions[second].trigger()

    assert fake.selected_presets == [second]


def test_tool_button_modes_and_configure_entry_dispatch() -> None:
    modes = LayoutSettingsWidget.TOOL_BUTTON_MODES
    fake = _FakeWindow(preset=PRESETS[0], tool_buttons=modes[0])

    menu = build_layout_menu(fake)

    tools_menu = menu.findChild(QMenu, "layoutToolButtonsMenu")
    assert tools_menu is not None
    mode_actions = {
        action.data()[1]: action
        for action in tools_menu.actions()
        if isinstance(action.data(), tuple) and action.data()[0] == "tool_buttons"
    }
    assert set(mode_actions) == set(modes)
    assert mode_actions[modes[0]].isChecked() is True

    mode_actions[modes[1]].trigger()
    assert fake.selected_tool_modes == [modes[1]]

    configure = next(
        action for action in menu.actions() if isinstance(action.data(), tuple) and action.data()[0] == "configure"
    )
    configure.trigger()
    assert fake.opened_settings == 1
