"""Lightweight desktop entry: paint feedback before importing the application.

Keep runtime composition and main_window out of this module's import graph.
CLI version and package smoke paths must never create a QApplication.
"""

from __future__ import annotations

import os
import sys
from importlib import import_module
from time import perf_counter
from typing import TYPE_CHECKING, Protocol, cast

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication

    from echo_personal_tool.application.preferences_contract import UserPreferences
    from echo_personal_tool.presentation.startup_splash import StartupSplash


class _RuntimeMain(Protocol):
    def __call__(
        self, *, profile: str, app: QApplication, preferences: UserPreferences, splash: StartupSplash
    ) -> int: ...


def main(*, profile: str | None = None) -> int:
    from echo_personal_tool import __version__
    from echo_personal_tool.infrastructure.profile import display_name
    from echo_personal_tool.infrastructure.profile import profile as selected_profile

    resolved_profile = profile or selected_profile()
    if "--version" in sys.argv or "-V" in sys.argv:
        sys.stdout.write(f"{display_name(resolved_profile)} {__version__}\n")
        return 0

    started = perf_counter()
    # Same pre-QApplication contracts as the runtime entry, before any window.
    os.environ.setdefault("QT_LOGGING_RULES", "kf.sonnet*=false;kf.sonnet.clients.hspell=false;kf.service.sycoca=false")
    from PySide6.QtCore import QCoreApplication, QEventLoop, Qt
    from PySide6.QtWidgets import QApplication

    from echo_personal_tool.infrastructure.ui_scale import apply_ui_scale_environment, configure_high_dpi_rounding
    from echo_personal_tool.infrastructure.user_preferences import load_user_preferences

    preferences = load_user_preferences()
    app = QApplication.instance()
    if app is None:
        apply_ui_scale_environment(preferences.ui_scale_percent)
        configure_high_dpi_rounding()
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
        app = QApplication(sys.argv)
    elif not isinstance(app, QApplication):
        raise RuntimeError("Desktop startup requires QApplication, not QCoreApplication")

    from echo_personal_tool.application.localization import set_language
    from echo_personal_tool.presentation.startup_splash import StartupSplash
    from echo_personal_tool.presentation.theme.widget_style import apply_widget_style

    app.setApplicationName(display_name(resolved_profile))
    apply_widget_style(app)
    set_language(preferences.language)
    splash = StartupSplash(preferences, profile=resolved_profile, started_at=started)
    try:
        splash.stage("components")
        splash.present()
        # Exactly one early event pass, before runtime objects exist. No input,
        # sockets or re-entrant application commands during window construction.
        app.processEvents(
            QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents | QEventLoop.ProcessEventsFlag.ExcludeSocketNotifiers
        )
        # The heavyweight runtime is a late-loaded boundary, not part of the
        # strict bootstrap import graph. Type its call contract here rather than
        # pulling unpromoted UI modules into the strict mypy target transitively.
        run_application = cast(_RuntimeMain, import_module("echo_personal_tool.main").main)

        return run_application(profile=resolved_profile, app=app, preferences=preferences, splash=splash)
    finally:
        # Also covers import failures, login cancellation and constructor errors.
        splash.finish()
        splash.deleteLater()
