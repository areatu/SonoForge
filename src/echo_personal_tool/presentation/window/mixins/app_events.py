"""Feature methods for WindowAppEvents (extracted)."""

from __future__ import annotations

from typing import Any

from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QWidget

from echo_personal_tool.presentation.window.keyboard import handle_key_press


class WindowAppEventsMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _alt_focus_widget: Any

    def _on_application_focus_changed(self: Any, _old: QWidget | None, focused: QWidget | None) -> None:
        """Filter only the current focus widget; avoid an app-wide event-filter cost."""
        previous = self._alt_focus_widget
        if previous is not None:
            try:
                previous.removeEventFilter(self)
            except RuntimeError:
                # The focus widget can be deleted before the next focus change.
                pass
        self._alt_focus_widget = None
        if focused is not None and (focused is self or self.isAncestorOf(focused)):
            focused.installEventFilter(self)
            self._alt_focus_widget = focused
        else:
            self._set_alt_key_hints(False)

    def _set_alt_key_hints(self: Any, visible: bool) -> None:
        """Show/hide tool key badges while Alt (Option on macOS) is held."""
        for widget in (self._tool_row, self._tool_rail):
            if widget is not None:
                widget.set_key_hints_visible(visible)

    def _handle_key_press(self: Any, event: QKeyEvent) -> bool:
        return handle_key_press(self, event)
