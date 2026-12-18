"""Capture the actual startup widget at 420×260 logical pixels (not a painted mock).

QT_QPA_PLATFORM=offscreen uv run python tools/design_mockups/splash_proposal.py
"""

from pathlib import Path

from PySide6.QtWidgets import QApplication

from echo_personal_tool.application.localization import set_language
from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.startup_splash import StartupSplash
from echo_personal_tool.presentation.theme.widget_style import apply_widget_style

ROOT = Path(__file__).resolve().parents[2]


def render() -> Path:
    app = QApplication.instance() or QApplication([])
    apply_widget_style(app)
    set_language("ru")
    splash = StartupSplash(UserPreferences(theme_mode="graphite", reduce_motion=True))
    try:
        splash.stage("workspace")
        splash.present()
        app.processEvents()
        output = ROOT / "docs/images/splash-runtime-420x260.png"
        output.parent.mkdir(parents=True, exist_ok=True)
        if not splash.grab().save(str(output)):
            raise RuntimeError(f"Could not save {output}")
        return output
    finally:
        splash.finish()
        splash.deleteLater()


if __name__ == "__main__":
    print(render())  # noqa: T201 - developer capture utility
