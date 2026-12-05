"""Unit tests for Quick-access and Favourite tile builders (seam 115).

``presentation.tool_panel_v2.tiles_builder`` populates ``_quick_grid``
and ``_favorites_grid`` with ``PanelChipButton`` tiles, shortcut badges,
measurement-kind icons and edit-mode removal tooltips;
``ToolPanelV2._rebuild_quick`` and ``_rebuild_favorites`` delegate to it.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QGridLayout, QPushButton, QWidget

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.tool_panel_view import PanelView
from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.tool_panel_v2.panel import ToolPanelV2
from echo_personal_tool.presentation.tool_panel_v2.tiles_builder import (
    rebuild_favorite_tiles,
    rebuild_quick_tiles,
)

pytestmark = pytest.mark.gui


def test_the_panel_delegates_building_quick_and_favorite_tiles(
    qtbot,
    monkeypatch,
) -> None:
    import echo_personal_tool.presentation.tool_panel_v2.panel as panel_module

    quick_calls: list[object] = []
    fav_calls: list[object] = []

    def quick_recorder(target, view, language):
        quick_calls.append(target)
        return rebuild_quick_tiles(target, view, language)

    def fav_recorder(target, view, language):
        fav_calls.append(target)
        return rebuild_favorite_tiles(target, view, language)

    monkeypatch.setattr(panel_module, "rebuild_quick_tiles", quick_recorder)
    monkeypatch.setattr(panel_module, "rebuild_favorite_tiles", fav_recorder)

    panel = ToolPanelV2(UserPreferences())
    qtbot.addWidget(panel)

    assert quick_calls == [panel]
    assert fav_calls == [panel]
    quick_buttons = [btn for btn in panel.findChildren(QPushButton) if btn.objectName() == "panelTileButton"]
    favorite_buttons = [btn for btn in panel.findChildren(QPushButton) if btn.objectName() == "panelFavoriteButton"]
    assert len(quick_buttons) >= 1
    assert len(favorite_buttons) >= 1


def test_edit_mode_switches_quick_and_favorite_tile_tooltips(qtbot) -> None:
    panel = ToolPanelV2(UserPreferences())
    qtbot.addWidget(panel)

    panel.set_edit_mode(True)

    quick_buttons = [
        btn for btn in panel.findChildren(QPushButton) if btn.objectName() == "panelTileButton" and not btn.isHidden()
    ]
    favorite_buttons = [
        btn
        for btn in panel.findChildren(QPushButton)
        if btn.objectName() == "panelFavoriteButton" and not btn.isHidden()
    ]
    assert quick_buttons[0].toolTip() == tr("panel.edit_remove_quick")
    assert favorite_buttons[0].toolTip() == tr("panel.edit_remove_favorite")


def test_empty_quick_and_favorite_lists_hide_their_group_boxes(qtbot) -> None:
    quick_box = QWidget()
    favorites_box = QWidget()
    qtbot.addWidget(quick_box)
    qtbot.addWidget(favorites_box)
    quick_box.setVisible(True)
    favorites_box.setVisible(True)
    fake_panel = SimpleNamespace(
        _quick_box=quick_box,
        _quick_grid=QGridLayout(quick_box),
        _favorites_box=favorites_box,
        _favorites_grid=QGridLayout(favorites_box),
    )
    empty_view = PanelView(
        context="2d",
        sections=(),
        quick=(),
        favorites=(),
        hidden_count=0,
        total_count=0,
        default_section="",
    )

    rebuild_quick_tiles(fake_panel, empty_view, "en")
    rebuild_favorite_tiles(fake_panel, empty_view, "en")

    assert quick_box.isHidden()
    assert favorites_box.isHidden()
