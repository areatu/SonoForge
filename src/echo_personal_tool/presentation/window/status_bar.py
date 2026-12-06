"""Applying theme tokens to the status-bar labels."""

from __future__ import annotations

from typing import Any


def apply_status_bar_tokens(self: Any) -> None:
    """Paint the permanent status-bar labels with the theme tokens (UI-0, PR-3).

    The «Только для исследований» warning takes ``state.warn`` and the
    version label ``text.3``; both used to be raw colour literals inside
    this window, so they ignored the theme. Called on creation and after
    every theme change, next to ``SystemBar.reload_icons()``. The window
    applies the stored preferences once before its status bar exists (the
    labels are built further down in ``__init__``), so the call is a no-op
    until then.
    """
    research_warning = getattr(self, "_research_warning", None)
    version_label = getattr(self, "_version_label", None)
    if research_warning is None or version_label is None:
        return
    from echo_personal_tool.presentation.dark_theme import get_theme_tokens

    tokens = get_theme_tokens()
    research_warning.setStyleSheet(f"color: {tokens['state.warn']}; font-weight: bold; padding-right: 10px;")
    version_label.setStyleSheet(f"color: {tokens['text.3']}; padding-right: 10px;")
