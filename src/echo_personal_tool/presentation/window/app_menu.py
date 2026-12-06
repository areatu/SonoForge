"""Application menu composition and layout selection markers."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QMenu

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.coordinators.user_session_coordinator import populate_window_user_menu
from echo_personal_tool.presentation.doppler_repeats import show_doppler_repeats
from echo_personal_tool.presentation.imt_editor import show_imt_editor
from echo_personal_tool.presentation.key_images import show_key_images
from echo_personal_tool.presentation.study_comparison import open_previous_study_comparison


def sync_layout_menu_selection(self: Any) -> None:
    """Re-read the radio checks of the logo menu after a change made elsewhere.

    The settings dialog and the ``layout`` command change the same document
    behind the open menu's back: without the sync the menu would keep showing
    the previous choice.
    """
    app_menu = self._title_bar.app_button.menu()
    if app_menu is None:
        return
    layout_menu = app_menu.findChild(QMenu, "appMenuLayout")
    if layout_menu is None:
        return
    for action in layout_menu.actions():
        data = action.data()
        if isinstance(data, tuple) and len(data) == 2 and data[0] == "preset":
            action.setChecked(self._layout_document.preset == data[1])
    tools_menu = layout_menu.findChild(QMenu, "layoutToolButtonsMenu")
    if tools_menu is not None:
        for action in tools_menu.actions():
            data = action.data()
            if isinstance(data, tuple) and len(data) == 2 and data[0] == "tool_buttons":
                action.setChecked(self._layout_document.tool_buttons == data[1])


def build_app_menu(self: Any) -> QMenu:
    """Logo menu: settings, local tools, layout, references and help (§4.1)."""
    from echo_personal_tool.presentation.ml_workbench_dialog import populate_local_tools_menu

    menu = QMenu(self)
    menu.setObjectName("appMenu")
    populate_local_tools_menu(self, menu, self._show_user_preferences, self._profile_name, self._controller)
    populate_window_user_menu(self, menu)
    layout_menu = self._build_layout_menu(menu)
    layout_menu.setObjectName("appMenuLayout")
    layout_menu.setTitle(tr("app_menu.layout"))
    menu.addMenu(layout_menu)
    menu.addSeparator()
    menu.addAction(tr("app_menu.references")).triggered.connect(self._show_references)
    menu.addAction(tr("imt.open")).triggered.connect(lambda: show_imt_editor(self))
    menu.addAction(tr("key_images.open")).triggered.connect(lambda: show_key_images(self))
    menu.addAction(tr("app_menu.compare_previous")).triggered.connect(lambda: open_previous_study_comparison(self))
    menu.addAction(tr("doppler_repeats.open")).triggered.connect(lambda: show_doppler_repeats(self))
    menu.addAction(tr("app_menu.help")).triggered.connect(self._show_help)
    menu.addAction(tr("app_menu.guide")).triggered.connect(self._open_user_guide)
    menu.addSeparator()
    menu.addAction(tr("app_menu.about")).triggered.connect(self._show_about)
    menu.addAction(tr("app_menu.quit")).triggered.connect(self.close)
    return menu
