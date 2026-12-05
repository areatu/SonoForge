"""Empty tabs have their own full-width surface, not an empty workstation."""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QApplication


def is_welcome_surface(w: Any) -> bool:
    return w._viewer_stack.currentWidget() is w._start_page and not w._has_loaded_study and not w._ctmr.is_active


def mount_welcome_surface(w: Any) -> bool:
    """Called after layout teardown; leave stored workspace preferences intact."""
    welcome = is_welcome_surface(w)
    w._welcome_surface_active = welcome
    w._system_bar.setVisible(not welcome)
    if not welcome:
        return False
    column = getattr(w, "_viewer_column", None)
    if column is not None:
        column.set_center(None)
        column.set_top(None)
        column.set_bottom(None)
        column.hide()
    w._content_layout.addWidget(w._viewer_stack, stretch=1)
    w._viewer_stack.show()
    for name in (
        "_gallery",
        "_tool_panel",
        "_tool_row",
        "_tool_rail",
        "_pane_left",
        "_pane_right",
        "_content_splitter",
    ):
        widget = getattr(w, name, None)
        if widget is not None:
            widget.hide()
            if widget.parentWidget() is None:
                widget.setParent(w._content_widget)
    return True


def select_welcome_surface(w: Any, visible: bool) -> None:
    """Switch and reassemble only when crossing the welcome/workstation boundary."""
    before = getattr(w, "_welcome_surface_active", is_welcome_surface(w))
    if w._ctmr.is_active:
        w._ctmr.show_stack_viewer()
    elif w._viewer_stack.indexOf(w._start_page) >= 0 and w._viewer_stack.indexOf(w._viewer) >= 0:
        w._viewer_stack.setCurrentWidget(w._start_page if visible else w._viewer)
    if before != is_welcome_surface(w):
        w._rebuild_layout()


def restore_window_activation(w: Any) -> None:
    """Reparenting can drop activation; never steal it from a dialog/other window."""
    if w.isVisible() and QApplication.activeWindow() in (None, w):
        w.activateWindow()
