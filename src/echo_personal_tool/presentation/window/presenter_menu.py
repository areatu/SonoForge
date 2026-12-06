"""Presenter controls in the application menu."""

from __future__ import annotations

from typing import Any, cast

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QMenu

from echo_personal_tool.application.localization import tr
from echo_personal_tool.keyboard_shortcuts import shortcut_label


def build_presenter_menu(self: Any) -> QMenu:
    menu = cast("QMenu | None", self._system_bar._btn_presenter.menu())
    if menu is None:
        menu = QMenu(self._system_bar._btn_presenter)
        menu.setObjectName("presenterMenu")
    menu.clear()
    # clear() removes actions but not the submenu widget instances
    # (audience-display picker) — drop them explicitly.
    for submenu in menu.findChildren(QMenu, options=Qt.FindChildOption.FindDirectChildrenOnly):
        submenu.deleteLater()
    toggle_action = menu.addAction(tr("presenter.menu_toggle", shortcut=shortcut_label("presenter_toggle")))
    toggle_action.triggered.connect(self._presenter.toggle)

    base = self._presenter.prefs_for_options()
    screens_menu = menu.addMenu(tr("presenter.menu_screen"))
    app = cast("QApplication | None", QApplication.instance())
    screens = app.screens() if app is not None else []
    checked_name = self._presenter.screen_action_checked_name()
    for screen in screens:
        action = screens_menu.addAction(screen.name())
        action.setCheckable(True)
        action.setChecked(screen.name() == checked_name)
        action.triggered.connect(lambda _, s=screen: self._presenter.set_screen(s))

    preset_action = menu.addAction(tr("presenter.menu_visual_preset"))
    preset_action.setCheckable(True)
    preset_action.setChecked(bool(getattr(base, "presenter_visual_preset", True)))
    preset_action.triggered.connect(lambda checked: self._presenter.set_visual_preset_enabled(checked))

    pointer_action = menu.addAction(tr("presenter.menu_pointer"))
    pointer_action.setCheckable(True)
    pointer_action.setChecked(bool(getattr(base, "presenter_pointer", True)))
    pointer_action.triggered.connect(lambda checked: self._presenter.set_pointer_enabled(checked))
    return menu
