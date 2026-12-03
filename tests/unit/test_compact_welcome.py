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
