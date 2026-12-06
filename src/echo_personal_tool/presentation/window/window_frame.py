"""Native/custom frame transitions with a shell-supplied maximize policy."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt


def apply_window_frame_flags(
    self: Any, *, native: bool, preserve_visibility: bool = True, apply_maximized_to_work_area: Callable[..., Any]
) -> None:
    was_visible = preserve_visibility and self.isVisible()
    was_maximized = self._is_effectively_maximized()
    saved_geo = self.geometry() if was_visible else None
    base_flags = (
        Qt.WindowType.Window
        | Qt.WindowType.WindowSystemMenuHint
        | Qt.WindowType.WindowMinMaxButtonsHint
        | Qt.WindowType.WindowCloseButtonHint
    )
    desired_flags = base_flags if native else (base_flags | Qt.WindowType.FramelessWindowHint)
    if self.windowFlags() != desired_flags:
        self.setWindowFlags(desired_flags)
    title_bar = getattr(self, "_title_bar", None)
    if title_bar is not None:
        title_bar.set_window_controls_visible(not native)
    if native and getattr(self, "_resize_cursor_active", False):
        self.unsetCursor()
        self._resize_cursor_active = False
    if was_visible:
        if saved_geo is not None and not was_maximized:
            self.setGeometry(saved_geo)
        self.show()
        if was_maximized:
            apply_maximized_to_work_area(self)
        if not native:
            self._install_win32_chrome()
    # Keep the preference-frame cache aligned with the flags actually applied.
    self._last_native_frame_applied = self.is_native_window_frame()
