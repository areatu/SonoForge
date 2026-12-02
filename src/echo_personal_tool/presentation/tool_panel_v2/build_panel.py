"""Constructing the widget tree of ToolPanelV2 (extracted from panel.py).

Assembles the context/Doppler-submode/search header rows, the scrollable
content page (quick tiles, favourites, protocol card, hidden-tools bar,
norms switch and anatomical sections host), the search-results page and
the anthropometric footer.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLineEdit,
    QListWidget,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.tool_panel_view import (
    PANEL_CONTEXT_2D,
    PANEL_CONTEXT_DOPPLER,
    PANEL_CONTEXT_M,
    PANEL_CONTEXT_VESSELS,
    PANEL_CONTEXTS,
)
from echo_personal_tool.presentation.theme.controls import (
    SPACE_LG,
    SPACE_MD,
    SPACE_SM,
    SPACE_XL,
    SPACE_XS,
)
from echo_personal_tool.presentation.tool_panel_v2.footer import PanelFooter
from echo_personal_tool.presentation.tool_panel_v2.protocol_card import ProtocolCard

PANEL_GUTTER = SPACE_LG
CONTEXT_GRID_SPACING = SPACE_XS

CONTEXT_KEYS: Mapping[str, str] = {
    "auto": "panel.context_auto",
    PANEL_CONTEXT_2D: "panel.context_2d",
    PANEL_CONTEXT_M: "panel.context_m",
    PANEL_CONTEXT_DOPPLER: "panel.context_doppler",
    PANEL_CONTEXT_VESSELS: "panel.context_vessels",
}

MODE_LABELS: Mapping[str, str] = {
    "": "panel.mode_auto",
    "PW": "panel.mode_pw",
    "CW": "panel.mode_cw",
    "TDI": "panel.mode_tdi",
}


def _build_header_rows(w: Any) -> tuple[QGridLayout, QHBoxLayout, QHBoxLayout]:
    w._context_buttons = {}
    w._context_group = QButtonGroup(w)
    w._context_group.setExclusive(True)
    context_row = QGridLayout()
    w._context_grid = context_row
    context_row.setContentsMargins(PANEL_GUTTER, SPACE_MD, PANEL_GUTTER, 0)
    context_row.setSpacing(CONTEXT_GRID_SPACING)
    for index, context in enumerate(("auto", *PANEL_CONTEXTS)):
        button = QPushButton(tr(CONTEXT_KEYS[context]))
        button.setObjectName("panelContextButton")
        button.setMinimumWidth(0)
        button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        button.setProperty("_panel_full_text", button.text())
        button.setToolTip(button.text())
        button.setAccessibleName(button.text())
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _checked=False, c=context: w._on_context_clicked(c))
        w._context_group.addButton(button)
        w._context_buttons[context] = button
        context_row.addWidget(button, 0, index)

    mode_row = QHBoxLayout()
    mode_row.setContentsMargins(PANEL_GUTTER, SPACE_SM, PANEL_GUTTER, 0)
    mode_row.setSpacing(4)
    w._mode_label = QLabel(tr("panel.doppler_submode"))
    w._mode_combo = QComboBox()
    w._mode_combo.setObjectName("panelModeCombo")
    w._mode_combo.setMinimumWidth(0)
    w._mode_combo.setSizePolicy(QSizePolicy.Policy.MinimumExpanding, QSizePolicy.Policy.Fixed)
    for data in ("", "PW", "CW", "TDI"):
        w._mode_combo.addItem(tr(MODE_LABELS[data]), data)
    w._mode_combo.currentIndexChanged.connect(w._on_mode_changed)
    mode_row.addWidget(w._mode_label)
    mode_row.addWidget(w._mode_combo)

    w._search = QLineEdit()
    w._search.setObjectName("panelSearch")
    w._search.setPlaceholderText(tr("panel.search_placeholder"))
    w._search.setClearButtonEnabled(True)
    w._search.setMinimumWidth(0)
    w._search.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    w._search.textChanged.connect(w._on_search_text_changed)
    w._search.returnPressed.connect(w._activate_first_match)
    w._search.installEventFilter(w)
    search_row = QHBoxLayout()
    search_row.setContentsMargins(PANEL_GUTTER, SPACE_MD, PANEL_GUTTER, SPACE_MD)
    search_row.addWidget(w._search)
    w._search_hint = QLabel("/")
    w._search_hint.setObjectName("panelSearchHint")
    w._search_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
    w._search_hint.setFixedWidth(18)
    search_row.addWidget(w._search_hint)
    w._edit_button = QPushButton("✎")
    w._edit_button.setObjectName("panelEditButton")
    w._edit_button.setToolTip(tr("panel.edit_tools"))
    w._edit_button.setAccessibleName(tr("panel.edit_tools"))
    w._edit_button.setFixedWidth(24)
    w._edit_button.setCursor(Qt.CursorShape.PointingHandCursor)
    w._edit_button.clicked.connect(w._on_edit_clicked)
    search_row.addWidget(w._edit_button)
    return context_row, mode_row, search_row


def _build_content_widget(w: Any) -> QWidget:
    content = QWidget()
    content_layout = QVBoxLayout(content)
    content_layout.setContentsMargins(0, 0, 0, 0)
    content_layout.setSpacing(SPACE_XL)
    content_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)

    w._quick_box = w._group_box("panel.quick")
    w._quick_grid = QGridLayout()
    w._quick_grid.setContentsMargins(PANEL_GUTTER, 0, PANEL_GUTTER, 0)
    w._quick_grid.setSpacing(SPACE_SM)
    quick_box_layout = w._quick_box.layout()
    assert isinstance(quick_box_layout, QVBoxLayout)
    quick_box_layout.addLayout(w._quick_grid)
    content_layout.addWidget(w._quick_box)

    w._favorites_box = w._group_box("panel.favorites")
    w._favorites_grid = QGridLayout()
    w._favorites_grid.setContentsMargins(PANEL_GUTTER, 0, PANEL_GUTTER, 0)
    w._favorites_grid.setSpacing(SPACE_SM)
    for column in range(3):
        w._favorites_grid.setColumnStretch(column, 1)
    fav_box_layout = w._favorites_box.layout()
    assert isinstance(fav_box_layout, QVBoxLayout)
    fav_box_layout.addLayout(w._favorites_grid)
    content_layout.addWidget(w._favorites_box)

    for drop_zone in (w._quick_box, w._favorites_box):
        drop_zone.setAcceptDrops(True)
        drop_zone.installEventFilter(w)

    w._protocol_card = ProtocolCard(w._language())
    w._protocol_card.protocol_selected.connect(w.protocol_selected.emit)
    w._protocol_card.step_activated.connect(w.protocol_step_activated.emit)
    w._protocol_card.stop_requested.connect(w.protocol_stop_requested.emit)
    w._protocol_card.auto_advance_toggled.connect(w.protocol_auto_advance_toggled.emit)
    w._protocol_card.skip_requested.connect(w.protocol_skip_requested.emit)
    w._protocol_card.rap_reference_requested.connect(w.open_reference_requested.emit)
    content_layout.addWidget(w._protocol_card)

    hidden_row = QHBoxLayout()
    hidden_row.setContentsMargins(PANEL_GUTTER, 0, PANEL_GUTTER, 0)
    w._hidden_label = QLabel()
    w._hidden_label.setWordWrap(True)
    w._hidden_label.setMinimumWidth(0)
    w._hidden_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    w._hidden_label.setObjectName("panelHiddenLabel")
    w._hidden_toggle = QPushButton()
    w._hidden_toggle.setObjectName("panelHiddenToggle")
    w._hidden_toggle.setMinimumWidth(0)
    w._hidden_toggle.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
    w._hidden_toggle.setFlat(True)
    w._hidden_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
    w._hidden_toggle.clicked.connect(w._toggle_hidden)
    hidden_row.addWidget(w._hidden_label, 1)
    hidden_row.addWidget(w._hidden_toggle)
    w._hidden_row = QWidget()
    w._hidden_row.setLayout(hidden_row)
    content_layout.addWidget(w._hidden_row)

    norms_row = QHBoxLayout()
    norms_row.setContentsMargins(PANEL_GUTTER, 0, PANEL_GUTTER, 0)
    norms_row.addStretch(1)
    w._norms_check = QCheckBox(tr("panel.norms"))
    w._norms_check.setObjectName("panelNormsCheck")
    w._norms_check.setToolTip(tr("panel.norms_hint"))
    w._norms_check.toggled.connect(w._on_norms_toggled)
    norms_row.addWidget(w._norms_check)
    content_layout.addLayout(norms_row)

    w._sections_host = QWidget()
    w._sections_host.setMinimumWidth(0)
    w._sections_layout = QVBoxLayout(w._sections_host)
    w._sections_layout.setContentsMargins(PANEL_GUTTER, 0, PANEL_GUTTER, SPACE_MD)
    w._sections_layout.setSpacing(0)
    w._sections_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    content_layout.addWidget(w._sections_host, 1)

    content.setMinimumWidth(0)
    return content


def build_panel(w: Any) -> None:
    context_row, mode_row, search_row = _build_header_rows(w)
    content = _build_content_widget(w)

    w._install_scroll_timer()
    w._scroll = QScrollArea()
    w._scroll.setObjectName("toolPanelScroll")
    w._scroll.setWidgetResizable(True)
    w._scroll.setFrameShape(QFrame.Shape.NoFrame)
    w._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    w._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
    w._scroll.setWidget(content)
    w._scroll_viewport = w._scroll.viewport()
    w._scroll_viewport.installEventFilter(w)

    w._results = QListWidget()
    w._results.setObjectName("panelSearchResults")
    w._results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    w._results.itemClicked.connect(w._on_result_clicked)
    w._results.itemActivated.connect(w._on_result_clicked)

    w._stack = QStackedWidget()
    w._stack.addWidget(w._scroll)
    w._stack.addWidget(w._results)

    w._footer = PanelFooter()
    w._footer.metrics_changed.connect(w._on_metrics_changed)
    w._footer.auto_play_changed.connect(w._on_auto_play_changed)
    w._footer.report_requested.connect(w.results_requested.emit)

    layout = QVBoxLayout(w)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(0)
    layout.addLayout(context_row)
    layout.addLayout(mode_row)
    layout.addLayout(search_row)
    layout.addWidget(w._stack, 1)
    layout.addWidget(w._footer)
    w._apply_style()
