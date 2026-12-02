"""Building Quick-access and Favourite tile grids for ToolPanelV2.

Populates the ``_quick_grid`` and ``_favorites_grid`` ``PanelChipButton``
tiles with keyboard-shortcut badges, measurement-kind icons and edit-mode
removal tooltips.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QSizePolicy

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.tool_panel_view import FAVORITES_COUNT, PanelView
from echo_personal_tool.keyboard_shortcuts import shortcut_label
from echo_personal_tool.presentation.icon_loader import load_svg_icon
from echo_personal_tool.presentation.tool_panel_v2.chip import PanelChipButton
from echo_personal_tool.presentation.tool_panel_v2.chip_reflow import (
    FAVORITE_MAX_COLUMNS,
    QUICK_MAX_COLUMNS,
)
from echo_personal_tool.presentation.tool_panel_v2.sections_builder import clear_layout
from echo_personal_tool.presentation.ui_animations import HoverButtonMixin

FAVORITE_ICON_BY_KIND: Mapping[str, str] = {
    "distance": "activity_caliper",
    "area": "activity_area",
    "volume": "activity_lv2d",
    "trace": "show_chart",
    "interval": "activity_doppler_interval",
    "peak": "activity_auto_s",
}


def rebuild_quick_tiles(w: Any, view: PanelView, language: str) -> None:
    clear_layout(w._quick_grid)
    if not view.quick:
        w._quick_box.setVisible(False)
        return
    w._quick_box.setVisible(True)
    for index, tool in enumerate(view.quick):
        label = tool.label(language)
        raw_key = shortcut_label("caliper") if tool.id == "tool.caliper" else tool.default_key
        key = raw_key or ""
        display_text = w._tile_text(tool, language, key)
        button = PanelChipButton(
            label.short,
            key,
            object_name="panelTileButton",
            parent=w._quick_box,
        )
        button.setMinimumWidth(0)
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        button.setProperty("_panel_full_text", display_text)
        button.setToolTip(w._tooltip(tool, language))
        button.setAccessibleName(f"{label.full} ({key})" if key else label.full)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False, tool_id=tool.id: w._on_quick_tile_clicked(tool_id))
        HoverButtonMixin.install(button)
        w._quick_grid.addWidget(
            button,
            index // QUICK_MAX_COLUMNS,
            index % QUICK_MAX_COLUMNS,
        )
        button.show()
        w._quick_buttons.append(button)
        w._quick_ids.append(tool.id)
        w._tile_buttons[tool.id] = button
        if w._edit_mode:
            hint = tr("panel.edit_remove_quick")
            button.setToolTip(hint)
            button.setAccessibleName(hint)


def rebuild_favorite_tiles(w: Any, view: PanelView, language: str) -> None:
    clear_layout(w._favorites_grid)
    if not view.favorites:
        w._favorites_box.setVisible(False)
        return
    w._favorites_box.setVisible(True)
    for index, tool in enumerate(view.favorites[:FAVORITES_COUNT]):
        key = shortcut_label(f"favorite_{index + 1}") or ""
        label = tool.label(language)
        display_text = f"{label.short} · {key}"
        button = PanelChipButton(
            label.short,
            key,
            object_name="panelFavoriteButton",
            parent=w._favorites_box,
        )
        button.setIconSize(QSize(14, 14))
        icon_name = FAVORITE_ICON_BY_KIND.get(str(tool.kind), "activity_caliper")
        button.setIcon(load_svg_icon(icon_name))
        button.setMinimumWidth(0)
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        button.setProperty("_panel_full_text", display_text)
        button.setToolTip(w._tooltip(tool, language))
        button.setAccessibleName(f"{label.full} ({key})" if key else label.full)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False, tool_id=tool.id: w._on_favorite_tile_clicked(tool_id))
        HoverButtonMixin.install(button)
        w._favorites_grid.addWidget(
            button,
            index // FAVORITE_MAX_COLUMNS,
            index % FAVORITE_MAX_COLUMNS,
        )
        button.show()
        w._favorite_buttons.append(button)
        w._favorite_ids.append(tool.id)
        w._tile_buttons[tool.id] = button
        if w._edit_mode:
            hint = tr("panel.edit_remove_favorite")
            button.setToolTip(hint)
            button.setAccessibleName(hint)
