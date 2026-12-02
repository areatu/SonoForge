"""Building anatomical chip board and ToolSection shells for ToolPanelV2.

Rebuilds the ``panelAnatomyBoard`` exclusive chip selector and its
collapsible ``ToolSection`` list while reusing pooled ``ToolRow`` widgets.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from PySide6.QtWidgets import (
    QButtonGroup,
    QGridLayout,
    QLabel,
    QLayout,
    QSizePolicy,
    QWidget,
)

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.tool_panel_view import PanelView
from echo_personal_tool.presentation.theme.controls import SPACE_MD, SPACE_SM, SPACE_XL
from echo_personal_tool.presentation.tool_panel_v2.chip import PanelChipButton
from echo_personal_tool.presentation.tool_panel_v2.sections import ToolRow, ToolSection

SHORT_ANATOMY_TITLES: Mapping[str, Mapping[str, str]] = {
    "ru": {
        "lv": "ЛЖ",
        "la": "ЛП",
        "rv": "ПЖ",
        "ra": "ПП",
        "lv_auto": "ЛЖ авто",
        "diastolic": "ДФ",
        "mv_av": "МК/АК",
        "tv_pv": "ТК/ЛК",
    },
    "en": {
        "lv": "LV",
        "la": "LA",
        "rv": "RV",
        "ra": "RA",
        "lv_auto": "LV Auto",
        "diastolic": "DF",
        "mv_av": "MV/AV",
        "tv_pv": "TV/PV",
    },
}


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item is None:
            continue
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.deleteLater()
            continue
        child = item.layout()
        if child is not None:
            clear_layout(child)


def _create_anatomy_board(w: Any) -> tuple[QLabel, QWidget, QGridLayout]:
    anatomy_title = QLabel(tr("panel.anatomy"))
    anatomy_title.setObjectName("panelGroupTitle")
    w._sections_layout.addWidget(anatomy_title)
    anatomy_board = QWidget(w._sections_host)
    anatomy_board.setObjectName("panelAnatomyBoard")
    anatomy_board.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    anatomy_grid = QGridLayout(anatomy_board)
    w._anatomy_grid = anatomy_grid
    anatomy_grid.setContentsMargins(0, SPACE_MD, 0, 0)
    anatomy_grid.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
    anatomy_grid.setSpacing(SPACE_SM)
    for column in range(4):
        anatomy_grid.setColumnStretch(column, 1)
    w._sections_layout.addWidget(anatomy_board)
    w._sections_layout.addSpacing(SPACE_XL)
    return anatomy_title, anatomy_board, anatomy_grid


def rebuild_sections(w: Any, view: PanelView, language: str) -> None:
    clear_layout(w._sections_layout)
    w._anatomy_buttons = []
    w._anatomy_columns = 4
    w._anatomy_grid = None
    if not view.sections:
        w._sections_layout.addStretch(1)
        return

    anatomy_title, anatomy_board, anatomy_grid = _create_anatomy_board(w)
    valid_keys = {block.key for block in view.sections}
    preferred = view.default_section if view.default_section in valid_keys else view.sections[0].key
    selected = next((key for key in w._open_sections if key in valid_keys), preferred)
    w._open_sections = {selected}
    anatomy_group = QButtonGroup(anatomy_board)
    anatomy_group.setExclusive(True)
    favorites = {tool.id for tool in view.favorites}
    lang_short = SHORT_ANATOMY_TITLES.get(language, SHORT_ANATOMY_TITLES["en"])

    for block_index, block in enumerate(view.sections):
        rows: list[ToolRow] = []
        for tool in block.items:
            row = w._row_for_tool(tool, language)
            row.set_norms_visible(w._norms_visible)
            row.set_edit_mode(
                w._edit_mode,
                favorite=tool.id in favorites,
                visible=w._tool_visible(tool.id),
            )
            rows.append(row)
            w._rows[tool.id] = row
        expanded = block.key == selected
        section = ToolSection(
            block.key,
            block.title,
            rows,
            expanded=expanded,
            parent=w._sections_host,
        )
        section.toggled.connect(lambda opened, key=block.key: w._remember_section(key, opened))
        section.tool_dropped.connect(lambda tool_id, index, key=block.key: w._on_edit_drop(tool_id, key, index))
        section.set_edit_mode(w._edit_mode)
        w._section_widgets.append(section)

        short_title = lang_short.get(block.key, block.title)
        anatomy_button = PanelChipButton(
            short_title,
            object_name="panelAnatomyButton",
            parent=anatomy_board,
        )
        anatomy_button.setAccessibleName(block.title)
        anatomy_button.setCheckable(True)
        anatomy_group.addButton(anatomy_button)
        anatomy_button.setChecked(expanded)
        anatomy_button.setMinimumWidth(0)
        anatomy_button.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Fixed,
        )
        anatomy_button.setToolTip(block.title)
        anatomy_button.clicked.connect(lambda _checked=False, sec=section: sec.set_expanded(True))
        section.toggled.connect(anatomy_button.setChecked)
        anatomy_grid.addWidget(anatomy_button, block_index // 4, block_index % 4)
        w._anatomy_buttons.append(anatomy_button)
        section.set_caption_mode(True)
        w._sections_layout.addWidget(section)
        section.setVisible(expanded)
        for row in rows:
            w._row_sections[row.tool.id] = section

    anatomy_title.show()
    anatomy_board.show()
    w._sections_layout.addStretch(1)
