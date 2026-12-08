"""Feature methods for WindowShortcuts (extracted)."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, QPoint, QTimer
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QWidget

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.training_archive_runtime import confirm_archive
from echo_personal_tool.keyboard_shortcuts import shortcut_label
from echo_personal_tool.presentation.presenter_view import TOP_EDGE_REVEAL_PX
from echo_personal_tool.presentation.window.active_tool import cancel_active_tool
from echo_personal_tool.presentation.window.fullscreen import exit_fullscreen_kiosk


class WindowShortcutsMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _fullscreen_chrome_timer: Any

    @property
    def _browser(self: Any) -> Any:
        """Backward-compatible alias (tests); thumbnail gallery replaces tree browser."""
        return self._gallery

    @_prof
    def _toggle_playback_shortcut(self: Any) -> None:
        if self._controller.state_manager.snapshot.decode_in_progress:
            return
        self._controller.toggle_playback()

    @_prof
    def _start_manual_contour_shortcut(self: Any) -> None:
        if self._multiview_tool_blocked("manual_contour"):
            return
        if self._viewer.start_contour():
            self._show_hint(tr("status.manual_contour"))
        else:
            self._show_status(tr("status.load_frame_or_finish_contour"))

    @_prof
    def _start_model_contour_shortcut(self: Any) -> None:
        if self._multiview_tool_blocked("model_contour"):
            return
        start_mode = self._viewer.start_model_contour()
        if start_mode:
            self._viewer.clear_frame_overlay()
            self._viewer.append_frame_overlay("MBS-lite: MA septal → lateral → apex")
            self._show_hint(tr("status.mbs_lite_contour"))
        else:
            self._show_status(tr("status.load_frame_or_finish_contour"))

    @_prof
    def _request_auto_segment_shortcut(self: Any) -> None:
        if self._multiview_tool_blocked("lv_auto"):
            return
        if self._viewer.doppler.get_tool_mode() != "none":
            return
        if not self._controller.is_lv_auto_session_active():
            self._show_hint(tr("status.select_lv_auto"))
            return
        if not self._controller.state_manager.snapshot.is_playing:
            self._controller.request_auto_segment()

    @_prof
    def _finish_active_tool_shortcut(self: Any) -> None:
        if self._viewer.is_label_picker_visible() and self._viewer.accept_label_picker():
            return
        pending = self._viewer.pending_ai_review_contour()
        if pending is not None:
            if self._controller.accept_ai_contour_review(pending.view, pending.phase):
                self._viewer.clear_frame_overlay()
                mode = "mbs" if pending.source in {"ai", "model"} else "manual"
                self._maybe_prompt_es_auto(pending.view, pending.phase, mode=mode)
            return
        if self._viewer.doppler.get_tool_mode() == "trace" and self._viewer.doppler.finish_trace():
            return
        if self._viewer.finish_contour():
            return
        confirm_archive(self._controller)
        # Manual protocol advance: Enter confirms the pending next step (the
        # auto timer is off by default — 2026-10-25, «ждать подтверждение»).
        self.protocol.advance_pending()

    @_prof
    def _cancel_active_tool(self: Any) -> None:
        return cancel_active_tool(self)

    @_prof
    def _delete_current_contour(self: Any) -> None:
        if self._viewer._delete_selected_caliper():
            self._show_status(tr("status.caliper_deleted"))
            self._sync_tool_button_active()
            return
        if self._viewer.delete_contour_for_current_phase():
            self._controller.on_contours_changed(self._viewer.contours())
            self._sync_tool_button_active()
            self._show_status(tr("status.contour_deleted"))

    def _undo_measurement(self: Any) -> None:
        """Undo the last measurement deletion (Ctrl+Z)."""
        if not self._viewer.can_undo():
            return
        if self._viewer.undo():
            self._controller.on_contours_changed(self._viewer.contours())
            self._sync_tool_button_active()
            self._show_status(tr("status.measurement_undone"))

    def _redo_measurement(self: Any) -> None:
        """Redo the last undone measurement deletion (Ctrl+Y)."""
        if not self._viewer.can_redo():
            return
        if self._viewer.redo():
            self._controller.on_contours_changed(self._viewer.contours())
            self._sync_tool_button_active()
            self._show_status(tr("status.measurement_redone"))

    def _toggle_gallery_shortcut(self: Any) -> None:
        self._gallery.toggle_collapse()

    def _toggle_fullscreen_shortcut(self: Any) -> None:
        if self.isFullScreen():
            self._exit_fullscreen_kiosk()
        else:
            self._enter_fullscreen_kiosk()

    def _enter_fullscreen_kiosk(self: Any) -> None:
        self._gallery.hide()
        self._tool_panel.hide()
        for widget in (self._tool_row, self._tool_rail):
            if widget is not None:
                widget.hide()
        self._title_bar.hide()
        self._tab_strip.hide()
        self._system_bar.hide()
        self.statusBar().hide()
        self.showFullScreen()
        self._show_status(tr("status.fullscreen_hint", shortcut=shortcut_label("toggle_fullscreen")))
        self._install_fullscreen_chrome_filter()

    def _exit_fullscreen_kiosk(self: Any) -> None:
        return exit_fullscreen_kiosk(self)

    def _fullscreen_hover_targets(self: Any) -> tuple[QWidget, ...]:
        targets: list[QWidget] = [self._title_bar, self._system_bar]
        graphics = getattr(self._viewer, "_graphics", None)
        viewport = graphics.viewport() if graphics is not None else None
        if viewport is not None:
            targets.append(viewport)
        return tuple(targets)

    def _install_fullscreen_chrome_filter(self: Any) -> None:
        # Local hover sources only.  A QApplication filter would also receive
        # QtWebEngine compositor events and can crash in Shiboken before Python
        # gets a chance to ignore them.
        for widget in self._fullscreen_hover_targets():
            widget.setMouseTracking(True)
            widget.installEventFilter(self)

    def _remove_fullscreen_chrome_filter(self: Any) -> None:
        for widget in self._fullscreen_hover_targets():
            widget.removeEventFilter(self)
        if self._fullscreen_chrome_timer is not None:
            self._fullscreen_chrome_timer.stop()

    def _fullscreen_reveal_chrome(self: Any, *, auto_hide: bool) -> None:
        """Slide the title bar and the system bar in while in fullscreen (top-edge hover)."""
        if not self.isFullScreen():
            return
        self._title_bar.show()
        self._system_bar.show()
        self._title_bar.set_tabs_visible(self._profile_capabilities.tabs and self._user_preferences.tabs_enabled)
        if auto_hide:
            if self._fullscreen_chrome_timer is None:
                self._fullscreen_chrome_timer = QTimer(self)
                self._fullscreen_chrome_timer.setSingleShot(True)
                self._fullscreen_chrome_timer.setInterval(2500)
                self._fullscreen_chrome_timer.timeout.connect(self._fullscreen_hide_chrome)
            self._fullscreen_chrome_timer.start()

    def _fullscreen_hide_chrome(self: Any) -> None:
        if not self.isFullScreen():
            return
        pos = QCursor.pos()
        if not self._fullscreen_cursor_over_chrome(pos):
            self._title_bar.hide()
            self._system_bar.hide()
            self._tab_strip.hide()

    def _fullscreen_cursor_over_chrome(self: Any, global_pos: QPoint) -> bool:
        """True while the pointer rests on a revealed bar of the kiosk chrome."""
        for bar in (self._title_bar, self._system_bar):
            if bar.isVisible() and bar.geometry().contains(bar.mapFromGlobal(global_pos)):
                return True
        return False

    def _fullscreen_handle_hover(self: Any, event: QEvent) -> None:
        """Top-edge hover reveal for the F11 kiosk mode (widget-local filters)."""
        try:
            global_pos = getattr(event, "globalPosition")().toPoint()
        except AttributeError:
            return
        window_top = self.mapToGlobal(QPoint(0, 0)).y()
        if global_pos.y() - window_top <= TOP_EDGE_REVEAL_PX:
            self._fullscreen_reveal_chrome(auto_hide=True)
            return
        if not self._fullscreen_cursor_over_chrome(global_pos) and self._system_bar.isVisible():
            if self._fullscreen_chrome_timer is None or not self._fullscreen_chrome_timer.isActive():
                self._fullscreen_reveal_chrome(auto_hide=True)
