"""Unit tests for constructing ToolPanelV2's widget tree (seam 111).

``presentation.tool_panel_v2.build_panel.build_panel`` assembles the
context/Doppler/search header rows, scrollable content page, search
results page and anthropometric footer; ``ToolPanelV2._build`` delegates
to it.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
)

from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.tool_panel_v2.build_panel import (
    CONTEXT_KEYS,
    MODE_LABELS,
    build_panel,
)
from echo_personal_tool.presentation.tool_panel_v2.footer import PanelFooter
from echo_personal_tool.presentation.tool_panel_v2.panel import ToolPanelV2
from echo_personal_tool.presentation.tool_panel_v2.protocol_card import ProtocolCard

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_the_panel_delegates_building_its_widget_tree(monkeypatch) -> None:
    import echo_personal_tool.presentation.tool_panel_v2.panel as panel_module

    calls: list[object] = []

    def recorder(target):
        calls.append(target)
        return build_panel(target)

    monkeypatch.setattr(panel_module, "build_panel", recorder)

    panel = ToolPanelV2(UserPreferences())

    assert calls == [panel]


def test_the_built_panel_contains_header_controls_pages_and_footer() -> None:
    panel = ToolPanelV2(UserPreferences())

    context_buttons = [btn for btn in panel.findChildren(QPushButton) if btn.objectName() == "panelContextButton"]
    assert len(context_buttons) == len(CONTEXT_KEYS)

    mode_combo = panel.findChild(QComboBox, "panelModeCombo")
    assert mode_combo is not None
    assert [mode_combo.itemData(i) for i in range(mode_combo.count())] == list(MODE_LABELS)

    search = panel.findChild(QLineEdit, "panelSearch")
    assert search is not None and search.isClearButtonEnabled()

    assert panel.findChild(QScrollArea, "toolPanelScroll") is not None
    assert panel.findChild(QListWidget, "panelSearchResults") is not None
    assert panel.findChild(QCheckBox, "panelNormsCheck") is not None
    assert panel.findChild(ProtocolCard) is not None
    assert panel.findChild(PanelFooter) is not None
