"""Installing window-level keyboard shortcuts (extracted from MainWindow).

Builds the shortcut handler dispatch table (shared with mode buttons on
the row and rail so a button and its key invoke the same target), hooks
application focus tracking and registers QShortcuts for the profile.
"""

from __future__ import annotations

from typing import Any, cast

from PySide6.QtWidgets import QApplication

from echo_personal_tool.keyboard_shortcuts import (
    install_qshortcuts,
    main_window_shortcuts,
)
from echo_personal_tool.presentation.coordinators.user_session_coordinator import (
    lock_window_session,
)


def install_shortcuts(w: Any) -> None:
    handlers = {
        "open_folder": w._open_folder,
        "load_server": w._open_orthanc_dialog,
        "caliper": w._viewer.toggle_linear_caliper,
        "manual_contour": w._start_manual_contour_shortcut,
        "model_contour": w._start_model_contour_shortcut,
        "auto_segment": w._request_auto_segment_shortcut,
        "finish_tool": w._finish_active_tool_shortcut,
        "cancel_tool": w._cancel_active_tool,
        "skip_step": w.protocol.skip,
        "delete_selection": w._delete_current_contour,
        "measurement_undo": w._undo_measurement,
        "measurement_redo": w._redo_measurement,
        "toggle_gallery": w._toggle_gallery_shortcut,
        "toggle_fullscreen": w._toggle_fullscreen_shortcut,
        "gallery_previous": w._gallery.select_previous_instance,
        "gallery_next": w._gallery.select_next_instance,
        "new_tab": w._open_empty_tab_shortcut,
        "command_field": w._open_command_palette,
        "next_tab": lambda: w._cycle_tab(1),
        "previous_tab": lambda: w._cycle_tab(-1),
        "close_tab": w._close_active_tab_shortcut,
        "presenter_toggle": w._presenter.toggle,
        "toggle_report_mode": w.report_coordinator.toggle_mode,
        "toggle_focus_mode": w.toggle_focus_mode,
        "lock_session": lambda: lock_window_session(w),
        "start_page_search": w._focus_start_page_search,
    }
    # the row and the rail dispatch mode buttons through the same
    # table, so a button and its key can never call different code.
    w._shortcut_handlers = handlers
    app = cast("QApplication | None", QApplication.instance())
    if app is not None:
        app.focusChanged.connect(w._on_application_focus_changed)
        w._on_application_focus_changed(None, app.focusWidget())
    for shortcut in main_window_shortcuts(w._profile_name):
        install_qshortcuts(w, shortcut.id, handlers[shortcut.id])
