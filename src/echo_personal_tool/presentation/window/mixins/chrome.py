"""Feature methods for WindowChrome (extracted)."""

from __future__ import annotations

from typing import Any, cast

from PySide6.QtCore import QPoint, QRect
from PySide6.QtWidgets import QApplication

from echo_personal_tool.presentation.window_chrome import (
    DEFAULT_RESIZE_BORDER_PX,
    Zone,
    collect_caption_geometry,
    hit_test,
    zone_to_cursor_shape,
)


class WindowChromeMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _resize_cursor_active: Any

    def is_native_window_frame(self: Any) -> bool:
        """Return ``True`` when the fallback operating-system window frame is active."""
        prefs = getattr(self, "_user_preferences", None)
        return bool(getattr(prefs, "native_window_frame", False))

    def _is_effectively_maximized(self: Any) -> bool:
        return bool(self.isMaximized() or getattr(self, "_user_maximized", False))

    def _sync_maximize_button_state(self: Any) -> None:
        title_bar = getattr(self, "_title_bar", None)
        if title_bar is not None:
            title_bar.update_maximize_button(self._is_effectively_maximized())

    def apply_window_frame_mode(self: Any, native: bool | None = None) -> None:
        """Switch between custom frameless chrome and the standard OS window frame."""
        if native is None:
            native = self.is_native_window_frame()
        else:
            self._user_preferences.native_window_frame = bool(native)
        self._apply_window_frame_flags(native=bool(native), preserve_visibility=True)

    def _install_win32_chrome(self: Any) -> bool:
        if self.is_native_window_frame():
            return False
        from echo_personal_tool.presentation.dark_theme import _is_dark_theme

        mode = getattr(self._user_preferences, "theme_mode", "graphite")
        return cast(bool, self._win32_chrome.install(dark=_is_dark_theme(mode), round_corners=True))

    def _chrome_geometry_provider(self: Any) -> tuple[QRect, dict[Zone, QRect], list[QRect]]:
        """Captions of the custom chrome: the title bar (UI-1 PR-2) and, until PR-3, the bar."""
        title_bar = getattr(self, "_title_bar", None)
        if title_bar is None:
            return QRect(), {}, []
        return collect_caption_geometry(
            self,
            [title_bar],
            button_widgets=title_bar.caption_buttons(),
        )

    def _chrome_button_lookup(self: Any) -> dict[str, Any]:
        title_bar = getattr(self, "_title_bar", None)
        if title_bar is None:
            return {}
        return cast(dict[str, Any], title_bar.caption_buttons())

    def chrome_hit_test(self: Any, pos: QPoint) -> Zone:
        """Classify ``pos`` (in window-local logical coordinates) into a :class:`Zone`."""
        if self.is_native_window_frame() or self.isFullScreen():
            return Zone.CLIENT
        caption_rect, buttons, interactive = self._chrome_geometry_provider()
        return hit_test(
            pos,
            self.size(),
            border=DEFAULT_RESIZE_BORDER_PX,
            caption=caption_rect,
            buttons=buttons,
            interactive=interactive,
            maximized=self._is_effectively_maximized(),
        )

    def _update_resize_cursor(self: Any, local_pos: QPoint) -> None:
        if self.is_native_window_frame() or self.isFullScreen() or self._is_effectively_maximized():
            if self._resize_cursor_active:
                self.unsetCursor()
                self._resize_cursor_active = False
            return
        zone = self.chrome_hit_test(local_pos)
        shape = zone_to_cursor_shape(zone)
        if shape is not None:
            self.setCursor(shape)
            self._resize_cursor_active = True
        elif self._resize_cursor_active:
            self.unsetCursor()
            self._resize_cursor_active = False

    def _on_screen_changed(self: Any, screen: Any) -> None:  # noqa: ANN001 - QScreen | None
        """Win32 ``WM_DPICHANGED`` analogue: re-apply the maximize geometry."""
        self._reapply_maximized_geometry(screen)
        self._sync_gallery_mode()

    def _reapply_maximized_geometry(self: Any, screen: Any | None = None) -> None:  # noqa: ANN001
        if not self._user_maximized:
            return
        screen = screen or self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        geo = screen.availableGeometry()
        if self.geometry() != geo:
            self.setGeometry(geo)
