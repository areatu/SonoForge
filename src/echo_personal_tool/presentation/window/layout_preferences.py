"""Applying layout preferences without unnecessary content rebuilds."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from echo_personal_tool.application.user_preferences import UserPreferences
from echo_personal_tool.presentation.layout.presets import LayoutConfigV2, resolve_document
from echo_personal_tool.presentation.window.app_menu import (
    sync_layout_menu_selection,
)


def _layout_without_strip_knobs(document: LayoutConfigV2) -> LayoutConfigV2:
    """Ignore strip-only appearance knobs when deciding to rebuild content."""
    return replace(document, tool_labels="icons_labels", compact_row=True)


def apply_layout_preferences(self: Any, preferences: UserPreferences) -> None:
    """Rebuild when the settings changed the layout document (no restart, G-2).

    The settings dialog is the only writer besides this window, so an equal
    document means «nothing changed» — including the apply pass of ``__init__``,
    which runs before the first rebuild.
    """
    document = resolve_document(
        preferences.layout_state_v2_json,
        preferences.layout_state_json,
    )
    if document == self._layout_document:
        return
    previous = self._layout_document
    self._layout_document = document
    # Item 1 of the 2026-11-06 list: «Подписи кнопок» and «Компактный ряд»
    # are properties of the strip, not of the slot plan.  Rebuilding the
    # whole content row to change them made the settings dialog blink and
    # cost the jump of item 14; the two setters are enough.
    if _layout_without_strip_knobs(document) == _layout_without_strip_knobs(previous):
        self._apply_tool_strip_preferences(document)
        sync_layout_menu_selection(self)
        return
    self._rebuild_layout()
    sync_layout_menu_selection(self)
