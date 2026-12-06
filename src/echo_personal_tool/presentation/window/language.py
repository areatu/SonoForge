"""Refreshing localized window captions and user-session actions."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import get_language, tr
from echo_personal_tool.presentation.coordinators.user_session_coordinator import sync_window_user_session_ui
from echo_personal_tool.presentation.window.app_menu import build_app_menu


def reload_ui_language(self: Any) -> None:
    self._system_bar.reload_text()
    self._title_bar.reload_text()
    self._title_bar.set_app_menu(build_app_menu(self))
    sync_window_user_session_ui(self)
    self._sync_command_choices()
    for widget in (self._tool_row, self._tool_rail):
        if widget is not None:
            widget.set_language(get_language())
            widget.reload_text()
    self._viewer.reload_text()
    self._tool_panel.reload_text()
    if self._prepared_dirty:
        self._mark_prepared_dirty()
    self.protocol.apply_step_bar_labels()
    self._gallery.reload_text()
    self.report_coordinator.reload_text()
    start_page = getattr(self, "_start_page", None)
    if start_page is not None:
        start_page.reload_text()
    # the focus strip, the card and the cine plate are shell strings too.
    if self._focus_header is not None:
        self._focus_header.reload_text()
        self._focus_header.update_geometry()
        self._focus_header.set_info(self._focus_header_info())
    if self._focus_layer is not None:
        self._focus_layer.reload_text()
    self._reload_status_labels()
    self._show_status(tr("status.startup"))
    self._sync_results_overlay(self._controller.state_manager.snapshot)
    # the handbook window is built in the language it was opened in;
    # a language switch rebuilds it (the cached one is dropped, not patched).
    self._reset_reference_window()
    # The strain window names every panel it builds, so it follows the same
    # rule: dropping it is cheaper and safer than patching a screenful of
    # captions, and the next open speaks the new language.
    self._reset_strain_window()
