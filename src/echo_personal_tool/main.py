"""Launch the desktop application."""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from echo_personal_tool.infrastructure.user_preferences import UserPreferences
    from echo_personal_tool.presentation.startup_splash import StartupSplash

_LOG = logging.getLogger(__name__)


def _begin_winmm() -> None:
    """Request 1ms timer resolution for Qt PreciseTimer on Windows."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.winmm.timeBeginPeriod(1)
    except (AttributeError, OSError) as exc:
        from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure

        log_boundary_failure(_LOG, "runtime.startup", exc, code="unexpected", level=logging.DEBUG)


# Memory diagnostics: log top allocations every 10s when ECHO_FREEZE_DIAG=1
if os.environ.get("ECHO_FREEZE_DIAG") == "1":
    import tracemalloc

    tracemalloc.start(25)  # 25 frames deep for useful traces
    import threading as _thr

    _mem_log = logging.getLogger("echo_freeze_diag")

    def _mem_dump() -> None:
        import gc

        gc.collect()
        snap = tracemalloc.take_snapshot()
        top = snap.statistics("lineno")
        _mem_log.warning("[mem_top] === Top 10 allocations ===")
        for stat in top[:10]:
            _mem_log.warning("[mem_top] %s", stat)
        from echo_personal_tool.infrastructure.playback_diagnostics import (
            peak_rss_mb,
            process_rss_mb,
        )

        # `resource` does not exist on Windows: psutil covers both (see peak_rss_mb).
        rss_mb = process_rss_mb()
        peak_mb = peak_rss_mb()
        # Count live numpy arrays and their total size
        import numpy as _np

        np_arrays = [o for o in gc.get_objects() if isinstance(o, _np.ndarray)]
        np_bytes = sum(a.nbytes for a in np_arrays)
        _mem_log.warning(
            "[mem_top] RSS=%.0f MB peak_RSS=%.0f MB numpy_arrays=%d numpy_MB=%.0f GC_objects=%d",
            rss_mb,
            peak_mb,
            len(np_arrays),
            np_bytes / (1024 * 1024),
            len(gc.get_objects()),
        )
        _thr.Timer(10.0, _mem_dump).start()

    _thr.Timer(10.0, _mem_dump).start()

# KDE Sonnet tries to load hspell (Hebrew) on some Linux desktops; ignore if missing.
# KDE sycoca warns about Cursor's custom MIME type when launched from Cursor terminal.
os.environ.setdefault(
    "QT_LOGGING_RULES",
    "kf.sonnet*=false;kf.sonnet.clients.hspell=false;kf.service.sycoca=false",
)

# ── First-run environment check ──
# When running outside PyInstaller and outside a venv, check if deps/models
# are available.  The bash launcher (sonoforge) handles this for normal installs;
# this is a safety net for direct execution.  The Presenter profile has a
# reduced dependency set, so the full-profile check does not apply to it.
_is_frozen = getattr(sys, "frozen", False)
from echo_personal_tool.infrastructure.profile import has_ai_segmentation

if not _is_frozen and has_ai_segmentation():
    try:
        from echo_personal_tool.infrastructure.runtime_setup import (
            WINDOW_REQUIRED_MODULES,
            check_deps,
        )

        # Only the window profile here: the rest of the dependencies (PDF
        # export, spreadsheets, credentials) is verified after the first paint
        # by _check_late_dependencies, so its import cost never delays it.
        if not check_deps(WINDOW_REQUIRED_MODULES):
            print(  # noqa: T201 - CLI dependency error is written to stderr
                "SonoForge: missing Python dependencies.\n"
                "Run the launcher: /opt/sonoforge/sonoforge\n"
                "Or install: pip install -e .",
                file=sys.stderr,
            )
            raise SystemExit(1)
    except ImportError:
        pass

from PySide6.QtCore import QCoreApplication, Qt, QTimer
from PySide6.QtWidgets import QApplication

from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.application.composition import AppServices, build_app_services
from echo_personal_tool.application.profile_settings import ProfileName
from echo_personal_tool.application.view_recognition_coordinator import (
    ViewRecognitionCoordinator,
)
from echo_personal_tool.infrastructure.i18n import tr
from echo_personal_tool.infrastructure.profile import display_name
from echo_personal_tool.infrastructure.profile import profile as get_profile
from echo_personal_tool.infrastructure.profiler import is_enabled, print_summary
from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure
from echo_personal_tool.infrastructure.ui_scale import (
    UI_SCALE_AUTO,
    apply_ui_scale_environment,
    configure_high_dpi_rounding,
    mark_ui_scale_hint_shown,
    physical_screen_width,
    should_suggest_scale,
    ui_scale_hint_shown,
)
from echo_personal_tool.infrastructure.user_preferences import (
    load_user_preferences,
    mark_measurement_persistence_notice_shown,
    measurement_persistence_notice_shown,
)
from echo_personal_tool.presentation.main_window import MainWindow, apply_maximized_to_work_area
from echo_personal_tool.presentation.pyqtgraph_export import patch_pyqtgraph_export_dialog
from echo_personal_tool.presentation.theme.widget_style import apply_widget_style
from echo_personal_tool.resources.bundled_fonts import ensure_bundled_fonts_loaded, ui_font


def _cleanup_winmm() -> None:
    """Restore Windows timer resolution to default on exit."""
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.winmm.timeEndPeriod(1)
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(_LOG, "runtime.startup", exc, code="cleanup", level=logging.DEBUG)


def _schedule_reference_preload(window: MainWindow) -> None:
    """Warm up the web reference dialog during application idle time.

    QtWebEngine takes a few seconds to load, which delays the first open of the
    reference. We preload the dialog hidden once the event loop is idle so the
    cached dialog appears instantly when the user opens it.
    """

    def _preload_when_idle(attempt: int = 0) -> None:
        app = QApplication.instance()
        if app is not None and hasattr(app, "hasPendingEvents") and app.hasPendingEvents() and attempt < 120:
            # The app is busy (e.g. still handling startup or playback) — retry.
            QTimer.singleShot(1000, lambda: _preload_when_idle(attempt + 1))
            return
        from echo_personal_tool.presentation.ase_reference_dialog import (
            preload_reference_dialog,
        )

        preload_reference_dialog(window)

    # 8 s, not 1.5: the preload pulls QtWebEngine, and at 1.5 s it fought the
    # first paint for seconds on the owner's machine (slow-Win10 start).
    QTimer.singleShot(8000, _preload_when_idle)


def _check_late_dependencies() -> None:
    """Verify the dependencies the first frame does not need, once it is up.

    The window profile of the check ran before the first paint (a broken
    install fails with the friendly message instead of a traceback); the rest —
    PDF export, spreadsheets, credentials, JSON schemas — is verified here so
    its import cost never delays the startup.
    """
    try:
        from echo_personal_tool.infrastructure.runtime_setup import (
            LATE_REQUIRED_MODULES,
            check_deps,
        )
    except ImportError:
        return
    if not check_deps(LATE_REQUIRED_MODULES):
        print(  # noqa: T201 - CLI dependency error is written to stderr
            "SonoForge: missing Python dependencies.\n"
            "Run the launcher: /opt/sonoforge/sonoforge\n"
            "Or install: pip install -e .",
            file=sys.stderr,
        )
        QCoreApplication.exit(1)


def _schedule_last_session(window: MainWindow, preferences) -> str:
    """Reopen the last session for ``startup_mode="last_folder"`` (Q-05/D-27).

    Returns what was scheduled ("server", "folder", "missing_folder", "none") —
    the value exists for tests and for the startup log line.

    A study downloaded from a PACS is *not* reopened from disk: the cache is
    cleared on exit (and after 7 days at startup), so "Last session" opens the
    server dialog and the images are fetched again. Measurements are restored
    from the local measurement store once the same study is loaded, so the
    user's work is not lost by that round trip.
    """
    from echo_personal_tool.infrastructure.profile import capabilities_for
    from echo_personal_tool.infrastructure.user_preferences import SESSION_SOURCE_SERVER

    if not capabilities_for().continue_last_session:
        return "none"
    if getattr(preferences, "startup_mode", "empty") != "last_folder":
        return "none"

    source = getattr(preferences, "last_session_source", "") or ""
    if source == SESSION_SOURCE_SERVER:
        QTimer.singleShot(200, window.open_server_dialog)
        return "server"

    last_folder_text = getattr(preferences, "last_opened_folder", "") or ""
    if not last_folder_text:
        return "none"
    last_folder = Path(last_folder_text)
    if not last_folder.is_dir():
        # The path itself is not logged: a patient folder name is PHI.
        _LOG.info("Startup: last folder is no longer available")
        return "missing_folder"
    QTimer.singleShot(200, lambda: window.open_folder_path(last_folder))
    return "folder"


def _schedule_ui_scale_hint(window: MainWindow) -> None:
    """Offer the multiplier once on a 4K-class screen that the OS leaves at 100 %."""
    QTimer.singleShot(2500, lambda: _maybe_show_ui_scale_hint(window))


def _schedule_measurement_persistence_notice(window: MainWindow) -> None:
    """One-time notice that measurement autosave is on (W41-02, WP4.1 §10.1)."""
    QTimer.singleShot(1500, lambda: _maybe_show_measurement_persistence_notice(window))


def _maybe_show_measurement_persistence_notice(window: MainWindow) -> None:
    """Inform, once, that measurements are stored locally until explicit deletion.

    Shown only when autosave is actually enabled; Presenter sees it only after
    the user opts in. Users who enabled autosave explicitly before the default
    flip see it once as well. The text is the §10.1 privacy summary they never got.
    """
    try:
        persistence = getattr(getattr(window, "_controller", None), "measurement_persistence", None)
        if persistence is None or not persistence.enabled:
            return
        if measurement_persistence_notice_shown():
            return
        mark_measurement_persistence_notice_shown()
        _LOG.info("Startup: measurement autosave notice shown")
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox(window)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("persistence.notice_title"))
        box.setText(tr("persistence.notice_text"))
        settings_button = box.addButton(tr("persistence.notice_open_settings"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("button.ok"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is settings_button:
            window._show_user_preferences()
    except Exception as exc:  # a notice must never break startup  # noqa: BLE001
        log_boundary_failure(_LOG, "runtime.startup", exc, code="unexpected", level=logging.DEBUG)


def _maybe_show_ui_scale_hint(window: MainWindow) -> None:
    try:
        if ui_scale_hint_shown():
            return
        app = QApplication.instance()
        screen = window.screen() if window is not None else None
        if screen is None and app is not None:
            screen = app.primaryScreen()
        percent = getattr(getattr(window, "_user_preferences", None), "ui_scale_percent", UI_SCALE_AUTO)
        if not should_suggest_scale(screen, percent):
            return
        mark_ui_scale_hint_shown()
        physical_width = physical_screen_width(screen)
        _LOG.info("UI scale hint: physical screen width %s px at 100%%", physical_width)
        from PySide6.QtWidgets import QMessageBox

        box = QMessageBox(window)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("ui_scale.hint_title"))
        box.setText(tr("ui_scale.hint_text", width=physical_width))
        open_button = box.addButton(tr("ui_scale.hint_open_settings"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(tr("ui_scale.hint_later"), QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is open_button:
            window._show_user_preferences()
    except Exception as exc:  # a hint must never break startup  # noqa: BLE001
        log_boundary_failure(_LOG, "runtime.startup", exc, code="unexpected", level=logging.DEBUG)


def main(
    *,
    profile: ProfileName | None = None,
    services: AppServices | None = None,
    app: QApplication | None = None,
    preferences: UserPreferences | None = None,
    splash: StartupSplash | None = None,
) -> int:
    resolved_profile: ProfileName = (
        services.profile if services is not None else (profile if profile is not None else get_profile())
    )

    if "--version" in sys.argv or "-V" in sys.argv:
        from echo_personal_tool import __version__

        title = services.display_name if services is not None else display_name(resolved_profile)
        print(f"{title} {__version__}")  # noqa: T201 - CLI output
        return 0

    # Read preferences before QApplication: the UI scale multiplier is an
    # environment variable that only has an effect before the first window
    # system call, and the DPI rounding policy is a static property.
    preferences = services.preferences if services is not None else (preferences or load_user_preferences())
    if app is None:
        apply_ui_scale_environment(getattr(preferences, "ui_scale_percent", UI_SCALE_AUTO))
        configure_high_dpi_rounding()
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
        app = QApplication(sys.argv)
    if splash is not None:
        splash.stage("services")
    resolved_services = (
        services if services is not None else build_app_services(resolved_profile, preferences=preferences)
    )
    app.setApplicationName(resolved_services.display_name)
    # One widget style on every platform (UI-0 §5.3): our stylesheet paints the
    # surfaces, Fusion decides the metrics the sheet does not cover.  The Windows
    # style adds its own bevels, focus rectangles and a different default icon
    # size, so the same QSS came out with different buttons, paddings and glyph
    # alignment on Windows than on Linux.
    apply_widget_style(app)

    from echo_personal_tool.infrastructure.logging_setup import (
        configure_logging,
        shutdown_logging,
    )

    configure_logging(app)
    _begin_winmm()
    try:
        return _run_application(app, resolved_services, splash=splash)
    finally:
        resolved_services.persistence.close()
        _cleanup_winmm()
        # Deterministic teardown: flush/close the rotating session log and
        # restore root/logger levels. Relying on atexit alone leaves the active
        # logging session behind when main() returns in-process (e.g. in tests),
        # which corrupts logger levels for any code that runs afterwards.
        shutdown_logging()


def _run_application(app: QApplication, services: AppServices, *, splash: StartupSplash | None = None) -> int:
    """Configure optional features and enter Qt's event loop."""
    capabilities = services.capabilities
    preferences = services.preferences
    if splash is not None:
        splash.stage("appearance")
    ensure_bundled_fonts_loaded()
    from echo_personal_tool.infrastructure.i18n import set_language

    set_language(preferences.language)
    app.setFont(ui_font(pixel_size=preferences.ui_font_size))
    if splash is not None:
        splash.stage("graphics")
    patch_pyqtgraph_export_dialog()

    # OpenGL for the pyqtgraph viewport - only when a real GPU backs it. On software GL
    # (llvmpipe in a VM, WARP over RDP, GDI Generic without a driver) the GL viewport is
    # slower than Qt's raster paint engine for the 2D blits this viewer does, and in
    # pyqtgraph 0.13/0.14 `useOpenGL` only changes the viewport: ImageItem keeps going
    # through QImage + QPainter either way. ECHO_USE_OPENGL=0|1 overrides the probe.
    try:
        import pyqtgraph as pg

        from echo_personal_tool.infrastructure.system_profiler import (
            detect_opengl_capability,
        )

        use_opengl, _reason = detect_opengl_capability()
        pg.setConfigOptions(useOpenGL=use_opengl)
    except Exception as exc:  # noqa: BLE001
        log_boundary_failure(_LOG, "runtime.opengl", exc, code="unexpected", level=logging.WARNING)

    # Set application icon (window icon + taskbar)
    from PySide6.QtGui import QIcon

    from echo_personal_tool.presentation.dark_theme import get_logo_path

    app.setWindowIcon(QIcon(str(get_logo_path())))

    # Check models after QApplication exists (can show Qt dialog).
    # In frozen (PyInstaller) builds, deps are bundled — only check models.
    # The Presenter profile ships without ONNX/models — nothing to download.
    #
    # The gate is deliberately the cheap filesystem check: probing every
    # required import here costs ~1.5 s of startup on a warm cache, and the
    # dependency install only has to happen on a fresh launcher-managed data
    # dir — where the models are missing too, so this branch fires and
    # show_setup_dialog() runs install_deps() before download_models()
    # (runtime_setup.run_setup_tasks, issue 326).
    if capabilities.ai_segmentation:
        try:
            from echo_personal_tool.infrastructure.runtime_setup import (
                check_models,
                show_setup_dialog,
            )

            if not check_models():
                if splash is not None:
                    splash.hide()
                show_setup_dialog()
                if splash is not None:
                    splash.present()
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(_LOG, "runtime.setup", exc, code="unexpected", level=logging.WARNING)
    user_session = services.user_session
    if user_session is not None and user_session.is_multi_user_enabled() and user_session.current_user is None:
        from dataclasses import replace

        from PySide6.QtWidgets import QDialog

        from echo_personal_tool.application.composition import clamp_preferences_for_capabilities
        from echo_personal_tool.presentation.user_login_dialog import UserLoginDialog

        if splash is not None:
            splash.hide()
        login_dialog = UserLoginDialog(user_session, base_preferences=preferences)
        if login_dialog.exec() != QDialog.DialogCode.Accepted:
            return 0
        preferences = clamp_preferences_for_capabilities(services.io.load_preferences(), capabilities)
        services = replace(services, preferences=preferences)
        set_language(preferences.language)
        app.setFont(ui_font(pixel_size=preferences.ui_font_size))
        services.persistence.enabled = bool(
            getattr(preferences, "measurement_persistence_enabled", capabilities.measurement_storage_default)
        )
    if splash is not None:
        splash.configure(preferences)
        splash.stage("workspace")
        splash.present()
    controller = AppController(services)
    view_coordinator = ViewRecognitionCoordinator(
        services.view_workflow,
        controller._thread_pool,  # composition-owned wiring
        controller._resolve_study_uid,
        lambda: controller._current_instance,
        services.frame_cache,
        lambda: controller._current_frame_pixels,
    )
    controller.frame_loaded.connect(view_coordinator.on_frame_loaded)
    from echo_personal_tool.application.training_archive_runtime import bind_view_confirmer

    bind_view_confirmer(controller, view_coordinator.confirm_material_view)
    window = MainWindow(
        controller=controller,
        user_preferences=preferences,
        services=services,
        view_coordinator=view_coordinator,
    )
    if splash is not None:
        splash.stage("window")
        splash.finish_after_paint(window)
    scheduled = "deferred" if splash is not None else _schedule_last_session(window, preferences)
    if splash is not None:
        splash.ready.connect(lambda: _schedule_last_session(window, preferences))
    if scheduled not in ("none", "deferred"):
        _LOG.info("Startup: last session restored (%s)", scheduled)
    # Deferred maximize: reliable on Windows (showMaximized in __init__ often leaves a small window).
    QTimer.singleShot(0, lambda: apply_maximized_to_work_area(window))
    _schedule_ui_scale_hint(window)
    _schedule_measurement_persistence_notice(window)
    if capabilities.reference_ui:
        _schedule_reference_preload(window)
    if not _is_frozen and capabilities.ai_segmentation:
        # After the window is painted: pymupdf & co. cost ~0.6 s of import and
        # the first paint must not wait for them (slow-Win10 start).
        QTimer.singleShot(4000, _check_late_dependencies)
    result = app.exec()
    if is_enabled():
        print_summary()
    return result


if __name__ == "__main__":
    raise SystemExit(main())
