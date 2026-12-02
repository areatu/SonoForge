"""Building the «Компоновка» submenu (extracted from MainWindow).

Shared by the logo menu and the ``layout`` command; both build a fresh
menu from the current layout document (preset radios, tool-button mode
radios and «Настроить…») so no stale checks survive a rebuild.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtGui import QActionGroup
from PySide6.QtWidgets import QMenu, QWidget

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.layout.presets import PRESETS


def build_layout_menu(w: Any, parent: QWidget | None = None) -> QMenu:
    from echo_personal_tool.presentation.layout.layout_settings import LayoutSettingsWidget

    menu = QMenu(parent)
    menu.setObjectName("layoutMenu")
    preset_group = QActionGroup(menu)
    preset_group.setExclusive(True)
    for preset in PRESETS:
        action = menu.addAction(tr(f"layout.preset_{preset}"))
        action.setCheckable(True)
        action.setData(("preset", preset))
        action.setChecked(w._layout_document.preset == preset)
        action.triggered.connect(lambda checked, p=preset: w._on_layout_preset_selected(p) if checked else None)
        preset_group.addAction(action)
    menu.addSeparator()
    tools_menu = menu.addMenu(tr("layout.tool_buttons"))
    tools_menu.setObjectName("layoutToolButtonsMenu")
    tools_group = QActionGroup(tools_menu)
    tools_group.setExclusive(True)
    for mode in LayoutSettingsWidget.TOOL_BUTTON_MODES:
        action = tools_menu.addAction(tr(f"layout.tool_buttons_{mode}"))
        action.setCheckable(True)
        action.setData(("tool_buttons", mode))
        action.setChecked(w._layout_document.tool_buttons == mode)
        action.triggered.connect(lambda checked, m=mode: w._on_layout_tool_buttons_selected(m) if checked else None)
        tools_group.addAction(action)
    menu.addSeparator()
    configure = menu.addAction(tr("layout.configure"))
    configure.setData(("configure", ""))
    configure.triggered.connect(w._open_layout_settings)
    return menu
