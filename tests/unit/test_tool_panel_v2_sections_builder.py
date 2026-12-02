"""Unit tests for rebuilding ToolPanelV2 anatomical sections (seam 113).

``presentation.tool_panel_v2.sections_builder`` builds the exclusive
``panelAnatomyBoard`` chip selector and ``ToolSection`` list while
reusing pooled ``ToolRow`` widgets; ``ToolPanelV2._rebuild_sections``
delegates to ``rebuild_sections``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from echo_personal_tool.domain.tool_panel_view import PanelView
from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.tool_panel_v2.panel import ToolPanelV2
from echo_personal_tool.presentation.tool_panel_v2.sections_builder import (
    clear_layout,
    rebuild_sections,
)

pytestmark = pytest.mark.gui


def test_the_panel_delegates_rebuilding_its_anatomical_sections(
    qtbot,
    monkeypatch,
) -> None:
    import echo_personal_tool.presentation.tool_panel_v2.panel as panel_module

    calls: list[tuple[object, str]] = []

    def recorder(target, view, language):
        calls.append((target, language))
        return rebuild_sections(target, view, language)

    monkeypatch.setattr(panel_module, "rebuild_sections", recorder)

    panel = ToolPanelV2(UserPreferences())
    qtbot.addWidget(panel)

    assert calls and calls[0][0] is panel
    board = panel.findChild(QWidget, "panelAnatomyBoard")
    assert board is not None
    anatomy_buttons = [btn for btn in board.findChildren(QPushButton) if btn.objectName() == "panelAnatomyButton"]
    assert len(anatomy_buttons) >= 1
    assert sum(1 for btn in anatomy_buttons if btn.isChecked()) == 1


def test_rebuild_sections_handles_an_empty_section_list(qtbot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    sections_layout = QVBoxLayout(host)
    sections_layout.addWidget(QLabel("stale"))
    fake_panel = SimpleNamespace(_sections_layout=sections_layout)
    empty_view = PanelView(
        context="2d",
        sections=(),
        quick=(),
        favorites=(),
        hidden_count=0,
        total_count=0,
        default_section="",
    )

    rebuild_sections(fake_panel, empty_view, "en")

    assert fake_panel._anatomy_buttons == []
    assert fake_panel._anatomy_columns == 4
    assert fake_panel._anatomy_grid is None
    assert sections_layout.count() == 1


def test_clear_layout_removes_widgets_and_nested_layouts(qtbot) -> None:
    host = QWidget()
    qtbot.addWidget(host)
    outer = QVBoxLayout(host)
    outer.addWidget(QLabel("top"))
    inner = QHBoxLayout()
    inner.addWidget(QLabel("nested"))
    outer.addLayout(inner)

    clear_layout(outer)

    assert outer.count() == 0
