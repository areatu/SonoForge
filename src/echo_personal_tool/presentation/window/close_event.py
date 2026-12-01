"""The main window close event (extracted from MainWindow).

A close attempt is refused while an Orthanc download is active or M-mode
is running or the user declines discarding prepared anatomy; the window
instead closes the M-mode tool or shows the download dialog.  Once the
data decision is settled it disposes prepared-anatomy tools, unwinds
multiview, shuts down the user session and worker pool, clears the
Orthanc cache on demand, disconnects the application focus hook and
lets the parent class finish the close.
"""

from __future__ import annotations

from typing import Any, cast

from PySide6.QtCore import QThreadPool
from PySide6.QtGui import QCloseEvent, QGuiApplication
from PySide6.QtWidgets import QApplication, QMainWindow

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.coordinators.user_session_coordinator import (
    shutdown_window_user_session,
)


def on_close_event(w: Any, event: QCloseEvent) -> None:

    if w._download_coordinator.has_active_download():
        w._download_coordinator.show_active_dialog()
        w._show_status(tr("orthanc.finish_download_before_exit"))
        event.ignore()
        return
    # If M-mode is active, close it instead of closing the app
    if w._mmode_active:
        w._toggle_mmode()
        event.ignore()
        w.setFocus()
        w.activateWindow()
        return
    if not w._confirm_prepared_discard():
        event.ignore()
        return
    w._download_coordinator.close_idle_dialog()
    persistence = getattr(w._controller, "measurement_persistence", None)
    if persistence is not None and not w._settle_unsaved_measurements():
        event.ignore()
        return
    if persistence is not None and not persistence.close():
        # The data decision is already settled above; only a repository
        # shutdown failure lands here. Do not delete the cache behind it.
        event.ignore()
        w._on_persistence_blocked()
        return
    if w._presenter.active:
        w._presenter.stop()
    if not w._prepared_cleanup_done:
        w._prepared_cleanup_done = True
        w._prepared_dirty = False
        w._prepared_draw.dispose()
        w._viewer._view._prepared_draw_tool = None
        w._prepared_anatomy.dispose()
    if w.isFullScreen():
        w._remove_fullscreen_chrome_filter()
    if w._multiview_mode:
        # Closing from Multiview: hand the interface back to the initial
        # single-view layout first (the window may stay visible for up to
        # 2 s while pending workers drain below). Do not start restoring a
        # gallery-only tab after persistence has already been closed.
        w._tab_coordinator.comparison_origin_tab_id = None
        w._on_multiview_button()
    shutdown_window_user_session(w)
    w._multiview.shutdown()
    w._viewer.disconnect_display_controls()
    # Wait briefly for pending workers to finish so signals don't fire
    # on destroyed C++ objects.  2s cap avoids hanging on stuck tasks.
    pool = QThreadPool.globalInstance()
    if pool.activeThreadCount() > 0:
        pool.waitForDone(2000)
    if getattr(w._user_preferences, "orthanc_cache_clear_on_exit", True):
        w._download_coordinator.clear_all()
    app = cast("QGuiApplication", QApplication.instance())
    if app is not None:
        try:
            app.focusChanged.disconnect(w._on_application_focus_changed)
        except RuntimeError:
            pass
    w._on_application_focus_changed(w._alt_focus_widget, None)
    QMainWindow.closeEvent(w, event)
