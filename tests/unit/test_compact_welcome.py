"""Source-first startup, without changing the loaded workstation layout."""

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QListWidget, QStackedWidget, QWidget

from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.infrastructure.recent_store import RecentFolder, RecentStore
from echo_personal_tool.presentation.start_page import StartPage
from echo_personal_tool.presentation.system_bar import SystemBar
from echo_personal_tool.presentation.thumbnail_gallery import ThumbnailGalleryWidget
from echo_personal_tool.presentation.tool_panel import ToolPanel
from echo_personal_tool.presentation.window.welcome_surface import select_welcome_surface

pytestmark = pytest.mark.gui


def test_welcome_hides_workstation_and_restores_it(make_main_window, qtbot):
    win = make_main_window()
    win.resize(1200, 800)
    win.show()
    QApplication.processEvents()
    welcome = win.findChild(StartPage)
    gallery = win.findChild(ThumbnailGalleryWidget)
    tools = win.findChild(ToolPanel)
    system = win.findChild(SystemBar)
    assert welcome.isVisible()
    assert not gallery.isVisible() and not tools.isVisible() and not system.isVisible()
    assert welcome.width() >= win.width() - 8
    select_welcome_surface(win, False)
    QApplication.processEvents()
    assert not welcome.isVisible()
    assert gallery.isVisible() and tools.isVisible() and system.isVisible()
    select_welcome_surface(win, True)
    QApplication.processEvents()
    assert welcome.isVisible()
    assert not gallery.isVisible() and not tools.isVisible() and not system.isVisible()


def test_folder_history_shows_full_paths_and_expands(qtbot, tmp_path: Path):
    entries = [RecentFolder(str(tmp_path / str(i) / "same-name")) for i in range(9)]
    page = StartPage(recent_store=RecentStore(entries=entries), profile_name="full")
    qtbot.addWidget(page)
    page.resize(700, 650)
    page.show()
    listing = page.findChild(QListWidget, "startPageRecentPlacesList")
    assert listing.count() == 6
    assert listing.item(0).toolTip() == entries[0].path
    requested = []
    page.recent_folder_requested.connect(requested.append)
    # Missing folders remain actionable; the opener owns the missing-source message.
    listing.itemClicked.emit(listing.item(0))
    assert requested == [entries[0].path]
    page._welcome_all.setChecked(True)
    assert listing.count() == 9
    page._welcome_all.setChecked(False)
    assert listing.count() == 6


def test_removed_browser_stays_hidden_after_reload(qtbot):
    page = StartPage(profile_name="full")
    qtbot.addWidget(page)
    page.show()
    for language in ("ru", "en"):
        page.set_language(language)
        page.reload_text()
        assert not page.findChild(QWidget, "startPageStudiesTable").isVisible()
        assert not page.findChild(QWidget, "startPageDetailPanel").isVisible()
        assert page.open_folder_button.isVisible()
        assert page.load_server_button.isVisible()


def test_failed_load_restores_full_welcome(make_main_window, qtbot, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    monkeypatch.setattr(QMessageBox, "critical", lambda *args: None)
    controller = AppController()
    win = make_main_window(controller=controller)
    win.show()
    controller.open_folder = lambda *args, **kwargs: None
    win.open_folder_path(tmp_path)
    controller.scan_failed.emit("source")
    QApplication.processEvents()
    assert win.findChild(StartPage).isVisible()
    assert not win.findChild(ThumbnailGalleryWidget).isVisible()
    assert win.findChild(QStackedWidget, "viewerStack").currentWidget() is win.findChild(StartPage)


def test_folder_context_remove_updates_history_and_visible_list(qtbot, tmp_path, monkeypatch):
    from unittest.mock import Mock

    from echo_personal_tool.presentation import start_page_compact
    from echo_personal_tool.presentation.start_page_compact import FolderDelegate, folder_menu

    store = RecentStore(entries=[RecentFolder(str(tmp_path / "first")), RecentFolder(str(tmp_path / "second"))])
    page = StartPage(recent_store=store, profile_name="full")
    qtbot.addWidget(page)
    listing = page.findChild(QListWidget, "startPageRecentPlacesList")
    assert isinstance(listing.itemDelegate(), FolderDelegate)
    remove, location = object(), object()
    menu = Mock()
    menu.addAction.side_effect = [remove, location]
    menu.exec.return_value = remove
    monkeypatch.setattr(start_page_compact, "QMenu", lambda parent: menu)
    folder_menu(page, listing.visualItemRect(listing.item(0)).center())
    assert [entry.path for entry in store.entries()] == [str(tmp_path / "second")]
    assert listing.count() == 1
    assert listing.item(0).toolTip() == str(tmp_path / "second")


def test_layout_selected_on_welcome_is_saved_without_revealing_tools(make_main_window):
    from PySide6.QtWidgets import QMenu

    from echo_personal_tool.infrastructure.user_preferences import UserPreferences
    from echo_personal_tool.presentation.layout.presets import PRESET_FILMSTRIP, LayoutConfigV2

    preferences = UserPreferences()
    window = make_main_window(user_preferences=preferences)
    window.show()
    menu = window.findChild(QMenu, "appMenuLayout")
    preset = next(action for action in menu.actions() if action.data() == ("preset", PRESET_FILMSTRIP))
    preset.trigger()
    tools_menu = menu.findChild(QMenu, "layoutToolButtonsMenu")
    rail = next(action for action in tools_menu.actions() if action.data() == ("tool_buttons", "rail"))
    rail.trigger()
    saved = preferences.layout_state_v2_json
    assert LayoutConfigV2.from_json(saved) == LayoutConfigV2(preset=PRESET_FILMSTRIP, tool_buttons="rail")
    assert window.findChild(StartPage).isVisible()
    assert not window.findChild(ToolPanel).isVisible()
    select_welcome_surface(window, False)
    assert window.findChild(ToolPanel) is not None
    select_welcome_surface(window, True)
    assert preferences.layout_state_v2_json == saved
