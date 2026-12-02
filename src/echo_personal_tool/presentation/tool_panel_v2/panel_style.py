"""Theme-token QSS builder and restyle helper for ToolPanelV2.

Builds the panel-scoped stylesheet (context chips, Doppler mode combo,
search bar, group captions, hidden-tools bar, reserved vertical
scrollbar, search results list and delegated row/section rules) and
refreshes row norm-dot colours.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from echo_personal_tool.presentation.dark_theme import get_theme_tokens
from echo_personal_tool.presentation.theme.controls import SPACE_SM, type_scale
from echo_personal_tool.presentation.tool_panel_v2.sections import (
    tool_row_qss,
    tool_section_qss,
)

CHIP_HORIZONTAL_PADDING = 6
CHIP_BORDER_WIDTH = 1
CHIP_HEIGHT = 28
CHIP_RADIUS = 6
CONTROL_HEIGHT = 28
CHIP_TEXT_INSETS = 2 * (CHIP_HORIZONTAL_PADDING + CHIP_BORDER_WIDTH)


def build_panel_stylesheet(
    tokens: Mapping[str, str],
    scale: Mapping[str, int],
) -> str:
    return f"""
        #toolPanelV2 {{
            background: {tokens["surface.1"]};
        }}
        #toolPanelV2 QLabel {{
            color: {tokens["text.2"]};
        }}
        #panelContextButton {{
            min-height: {CHIP_HEIGHT}px;
            padding: 0 {CHIP_HORIZONTAL_PADDING}px;
            border: {CHIP_BORDER_WIDTH}px solid transparent;
            border-radius: {CHIP_RADIUS}px;
            background: {tokens["surface.2"]};
            color: {tokens["text.2"]};
            font-size: {scale["small"]}px;
        }}
        #panelContextButton:hover {{
            background: {tokens["surface.3"]};
            color: {tokens["text.1"]};
        }}
        #panelContextButton:pressed {{
            background: {tokens["surface.pressed"]};
        }}
        #panelContextButton:disabled {{
            background: {tokens["surface.1"]};
            color: {tokens["text.disabled"]};
        }}
        #panelContextButton:checked {{
            background: {tokens["accent.tint"]};
            color: {tokens["accent.text"]};
            border-color: {tokens["accent.line"]};
        }}
        #panelModeCombo, #panelSearch {{
            min-height: {CONTROL_HEIGHT}px;
            border: 1px solid {tokens["line.1"]};
            border-radius: {CHIP_RADIUS}px;
            background: {tokens["surface.2"]};
            color: {tokens["text.1"]};
            padding: 0 {SPACE_SM}px;
            font-size: {scale["body"]}px;
        }}
        #panelModeCombo:hover, #panelSearch:hover {{
            border-color: {tokens["line.2"]};
        }}
        #panelModeCombo:focus, #panelSearch:focus {{
            border-color: {tokens["focus.ring"]};
        }}
        #panelModeCombo:disabled, #panelSearch:disabled {{
            background: {tokens["surface.1"]};
            color: {tokens["text.disabled"]};
        }}
        #panelSearch:focus {{
            border-color: {tokens["focus.ring"]};
        }}
        #panelSearchHint {{
            color: {tokens["text.3"]};
            border: 1px solid {tokens["line.1"]};
            border-radius: 3px;
        }}
        #panelGroupTitle {{
            color: {tokens["text.2"]};
            font-size: {scale["meta"]}px;
            font-weight: 500;
            padding: 0 0;
        }}
        #panelHiddenLabel {{
            color: {tokens["text.3"]};
        }}
        #panelHiddenToggle {{
            color: {tokens["accent.text"]};
            border: none;
            padding: 0 2px;
        }}
        #panelNormsCheck {{
            color: {tokens["text.2"]};
        }}
        #toolPanelScroll QScrollBar:vertical {{
            background: transparent;
            width: 10px;
            margin: 0;
        }}
        #toolPanelScroll QScrollBar::handle:vertical {{
            background: {tokens["line.2"]};
            min-height: 28px;
            border-radius: 3px;
            margin: 2px;
        }}
        #toolPanelScroll QScrollBar::handle:vertical:hover {{
            background: {tokens["text.3"]};
        }}
        #toolPanelScroll QScrollBar::add-line:vertical, #toolPanelScroll QScrollBar::sub-line:vertical {{
            height: 0;
        }}
        #panelSearchResults {{
            border: none;
            background: {tokens["surface.1"]};
            color: {tokens["text.1"]};
        }}
        #panelSearchResults::item {{
            padding: 4px;
        }}
        #panelSearchResults::item:selected {{
            background: {tokens["surface.3"]};
            color: {tokens["text.1"]};
        }}
        {tool_row_qss(tokens, dict(scale))}
        {tool_section_qss(tokens, dict(scale))}
    """


def apply_panel_style(w: Any) -> None:
    tokens = get_theme_tokens()
    pixel_size = w.font().pixelSize()
    scale = type_scale(pixel_size if pixel_size > 0 else 13)
    w.setStyleSheet(build_panel_stylesheet(tokens, scale))
    w.refresh_norm_colors()
