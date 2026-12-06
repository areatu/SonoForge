"""Window event routing with explicit Qt base-handler fallbacks."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QHoverEvent, QKeyEvent
from shiboken6 import isValid as qobject_is_alive

from echo_personal_tool.keyboard_shortcuts import event_matches_shortcut


def handle_event_filter(self: Any, watched: object, event: QEvent, *, base_event: Callable[..., bool]) -> bool:
    if event.type() in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease) and isinstance(event, QKeyEvent):
        if event.key() == Qt.Key.Key_Alt and self.isActiveWindow():
            self._set_alt_key_hints(event.type() == QEvent.Type.KeyPress)
    if event.type() == QEvent.Type.MouseButtonPress:
        if watched in (self._viewer, self._viewer._graphics, self._viewer._view):
            self._active_viewer = self._viewer
        elif self._viewer2 is not None and watched in (
            self._viewer2,
            self._viewer2._graphics,
            self._viewer2._view,
        ):
            self._active_viewer = self._viewer2
    # Fullscreen kiosk: reveal the system bar when the pointer touches
    # the top edge of the window; auto-hide again once it moves away.
    # Installed on the viewer viewport and chrome bars only while F11-kiosk is active.
    if self.isFullScreen() and event.type() == QEvent.Type.MouseMove:
        self._fullscreen_handle_hover(event)
    if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
        if watched in (self._viewer, self._viewer._graphics, self._viewer._view):
            if self._handle_key_press(event):
                return True
        if self._viewer2 is not None and watched in (
            self._viewer2,
            self._viewer2._graphics,
            self._viewer2._view,
        ):
            if self._handle_key_press(event):
                return True
    return base_event(watched, event)


def handle_event(
    self: Any,
    event: QEvent,
    *,
    base_event: Callable[..., bool],
    qobject_is_alive: Callable[[object], bool] = qobject_is_alive,
) -> bool:
    # A deferred delete can leave a queued event addressed to a dead C++
    # QObject. Never call the Qt base handler in that state.
    if not qobject_is_alive(self):
        return False
    if event.type() == QEvent.Type.HoverMove:
        try:
            self._update_resize_cursor(cast("QHoverEvent", event).position().toPoint())
        except AttributeError:
            pass
    elif event.type() == QEvent.Type.HoverLeave and self._resize_cursor_active:
        self.unsetCursor()
        self._resize_cursor_active = False
    if event.type() == QEvent.Type.KeyPress and event_matches_shortcut(event, "cycle_caliper_label"):
        v = self._active_viewer or self._viewer
        v.cycle_caliper_label()
        event.accept()
        return True
    return base_event(event)
