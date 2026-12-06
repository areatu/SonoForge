"""Leaving the fullscreen kiosk and restoring the normal chrome."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.presentation.layout.presets import TOOL_BUTTONS_RAIL, TOOL_BUTTONS_ROW, resolve_buttons


def exit_fullscreen_kiosk(self: Any) -> None:
    self._remove_fullscreen_chrome_filter()
    self.showNormal()
    self._title_bar.show()
    self._title_bar.set_tabs_visible(self._profile_capabilities.tabs and self._user_preferences.tabs_enabled)
    self._system_bar.show()
    document = self._layout_document
    self.statusBar().setVisible(document.status_bar_visible)
    self._gallery.show()
    mode = resolve_buttons(document)
    if self._tool_row is not None:
        # In «panel» mode the strip lives inside the (re-shown) right
        # panel; hiding it here would blank the panel's tools block.
        self._tool_row.setVisible(mode == TOOL_BUTTONS_ROW or self._panel_tool_buttons(document, self._multiview_mode))
    if self._tool_rail is not None:
        self._tool_rail.setVisible(mode == TOOL_BUTTONS_RAIL)
    if mode == TOOL_BUTTONS_RAIL:
        # The rail keeps the wide panel hidden until its bottom button
        # asked for it (§4.2); kiosk exit restores exactly that state.
        self._tool_panel.setVisible(self._rail_panels_pinned)
    else:
        self._tool_panel.show()
    self._title_bar.set_window_controls_visible(not self.is_native_window_frame())
    self._sync_maximize_button_state()
