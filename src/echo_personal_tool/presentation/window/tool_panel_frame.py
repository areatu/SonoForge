"""Tool-button refresh and font/layout-dependent panel geometry."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.user_preferences import UserPreferences
from echo_personal_tool.presentation.tool_buttons import buttons as tool_buttons
from echo_personal_tool.presentation.window.active_tool import armed_tool_button

_TOOL_PANEL_WIDTH = 280


def refresh_tool_buttons(self: Any) -> None:
    """Push the context facts into the views that are currently assembled."""
    state = self._tool_button_state()
    # The gates are part of the table, not of the per-frame state: a strip
    # built lazily (a preset switch to the rail, a focus-view exit) must get
    # the filtered list too, not the whole catalog (item 5).
    specs = tool_buttons.visible_buttons(state, self._user_preferences)
    for widget in (self._tool_row, self._tool_rail):
        if widget is not None:
            widget.set_specs(specs)
            widget.set_state(state)
    # Availability and the armed tool are separate questions: a repaint must
    # not drop the pressed look of the tool the clinician is using.
    armed = armed_tool_button(self)
    self._tool_button_active = armed
    latched = self._latched_tool_buttons()
    for widget in (self._tool_row, self._tool_rail):
        if widget is not None:
            widget.set_latched(latched)
            widget.set_active(armed)


def apply_tool_panel_frame(self: Any, preferences: UserPreferences) -> None:
    """Splitter-sized inside the splitter, pinned outside it (TP-2 §4.2).

    The 2.0 panel is resizable only where the splitter can move its edge.
    In a table slot (Multiview, side presets, the pinned rail panel) the
    width is the saved one: the panel must not stretch to its tab size
    hint and steal the space of the viewer and the Multiview panes.
    """
    panel = self._tool_panel
    v2 = bool(getattr(preferences, "tool_panel_v2", False))
    target = _TOOL_PANEL_WIDTH if not v2 else int(panel.preferred_width)
    in_splitter = self._content_splitter.indexOf(panel) >= 0
    if v2:
        panel.set_splitter_resizable(in_splitter)
    else:
        panel.set_splitter_resizable(False)
        panel.setFixedWidth(_TOOL_PANEL_WIDTH)
    if in_splitter:
        sizes = self._content_splitter.sizes()
        total = sum(sizes) if sum(sizes) > target else 800 + target
        self._content_splitter.blockSignals(True)
        self._content_splitter.setSizes([max(1, total - target), target])
        self._content_splitter.blockSignals(False)
    else:
        panel.resize(target, panel.height())
