"""Unit tests for responsive chip-grid and anatomy-board reflow (seam 114).

``presentation.tool_panel_v2.chip_reflow`` computes column counts and
text elision for the context selector, quick tiles, favourites and
2..4-column anatomy board; ``ToolPanelV2._apply_chip_reflow`` and
``_reflow_tool_rows`` delegate to it.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QGridLayout, QWidget

from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.tool_panel_v2.chip_reflow import (
    apply_chip_reflow,
    cell_width_at_font,
    reflow_tool_rows,
)
from echo_personal_tool.presentation.tool_panel_v2.panel import ToolPanelV2

pytestmark = pytest.mark.gui


def test_cell_width_at_font_scales_proportionally_above_reference_size() -> None:
    assert cell_width_at_font(100, -1) == 100
    assert cell_width_at_font(100, 10) == 100
    assert cell_width_at_font(100, 13) == 100
    assert cell_width_at_font(100, 26) == 200


def test_the_panel_delegates_chip_and_row_reflow(qtbot, monkeypatch) -> None:
    import echo_personal_tool.presentation.tool_panel_v2.panel as panel_module

    chip_calls: list[object] = []
    row_calls: list[object] = []

    def chip_recorder(target):
        chip_calls.append(target)
        return apply_chip_reflow(target)

    def row_recorder(target):
        row_calls.append(target)
        return reflow_tool_rows(target)

    monkeypatch.setattr(panel_module, "apply_chip_reflow", chip_recorder)
    monkeypatch.setattr(panel_module, "reflow_tool_rows", row_recorder)

    panel = ToolPanelV2(UserPreferences())
    qtbot.addWidget(panel)
    panel.resize(260, 640)
    panel.show()
    qtbot.wait(20)

    assert panel in chip_calls
    assert panel in row_calls
    board = panel.findChild(QWidget, "panelAnatomyBoard")
    assert board is not None
    grid = board.layout()
    assert isinstance(grid, QGridLayout)
    assert grid.columnStretch(0) == 1
    assert grid.columnStretch(1) == 1
    assert grid.columnStretch(3) == 0
