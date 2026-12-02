"""Unit tests for ToolPanelV2 stylesheet building and restyling (seam 112).

``presentation.tool_panel_v2.panel_style`` builds the theme-token QSS
for the panel controls and refreshes row norm colours;
``ToolPanelV2._apply_style`` delegates to ``apply_panel_style``.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.dark_theme import get_theme_tokens
from echo_personal_tool.presentation.theme.controls import type_scale
from echo_personal_tool.presentation.tool_panel_v2.panel import ToolPanelV2
from echo_personal_tool.presentation.tool_panel_v2.panel_style import (
    apply_panel_style,
    build_panel_stylesheet,
)

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_the_panel_delegates_applying_its_style(monkeypatch) -> None:
    import echo_personal_tool.presentation.tool_panel_v2.panel as panel_module

    calls: list[object] = []

    def recorder(target):
        calls.append(target)
        return apply_panel_style(target)

    monkeypatch.setattr(panel_module, "apply_panel_style", recorder)

    panel = ToolPanelV2(UserPreferences())

    assert panel in calls
    assert "#toolPanelV2" in panel.styleSheet()


def test_build_panel_stylesheet_includes_panel_row_and_section_rules() -> None:
    qss = build_panel_stylesheet(get_theme_tokens(), type_scale(15))

    for selector in (
        "#toolPanelV2",
        "#panelContextButton:checked",
        "#panelModeCombo, #panelSearch",
        "#toolPanelScroll QScrollBar:vertical",
        "#panelSearchResults::item:selected",
    ):
        assert selector in qss


def test_apply_panel_style_falls_back_to_13px_when_point_sized_and_refreshes_norms() -> None:
    applied: list[str] = []
    refreshed: list[bool] = []
    fake = SimpleNamespace(
        font=lambda: SimpleNamespace(pixelSize=lambda: -1),
        setStyleSheet=applied.append,
        refresh_norm_colors=lambda: refreshed.append(True),
    )

    apply_panel_style(fake)

    assert len(applied) == 1
    assert f"font-size: {type_scale(13)['body']}px;" in applied[0]
    assert refreshed == [True]
