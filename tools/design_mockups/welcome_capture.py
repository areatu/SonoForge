"""Capture the real compact welcome page with fictional folder history.

Run from the repository root with QT_QPA_PLATFORM=offscreen.
"""

from pathlib import Path

from PySide6.QtWidgets import QApplication

from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.application.composition import in_memory_app_services
from echo_personal_tool.application.localization import set_language
from echo_personal_tool.infrastructure.recent_store import RecentFolder
from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.main_window import MainWindow
from echo_personal_tool.presentation.start_page import StartPage
from echo_personal_tool.resources.bundled_fonts import ensure_bundled_fonts_loaded, ui_font


def capture() -> None:
    app = QApplication([])
    ensure_bundled_fonts_loaded()
    app.setFont(ui_font(pixel_size=13))
    set_language("ru")
    preferences = UserPreferences(
        theme_mode="graphite", language="ru", layout_state_json="", measurement_persistence_enabled=False
    )
    services = in_memory_app_services(preferences=preferences)
    window = MainWindow(controller=AppController(services), user_preferences=preferences, services=services)
    try:
        window.resize(1366, 768)
        window.show()
        app.processEvents()
        page = window.findChild(StartPage)
        page.refresh_recent_places(
            [
                RecentFolder("/data/Учебные материалы"),
                RecentFolder("/data/Примеры DICOM"),
                RecentFolder("/data/Видео"),
            ]
        )
        # Flush nested Qt layout requests for the newly populated list.
        for _ in range(4):
            app.processEvents()
        output = Path(__file__).resolve().parents[2] / "docs/images/start-page-compact.png"
        output.parent.mkdir(parents=True, exist_ok=True)
        if not window.grab().save(str(output)):
            raise RuntimeError(f"Cannot save {output}")
    finally:
        window.close()
        services.persistence.close()


if __name__ == "__main__":
    capture()
