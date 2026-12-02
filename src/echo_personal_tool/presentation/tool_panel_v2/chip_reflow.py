"""Responsive chip-grid and anatomy-board reflow helpers for ToolPanelV2.

Computes column counts and text elision for the context selector, quick
tiles, favourites and 2..4-column anatomy board at narrow widths or
scaled interface fonts.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.domain.tool_panel_view import PANEL_CONTEXTS
from echo_personal_tool.presentation.theme.controls import SPACE_SM, SPACE_XS

PANEL_REFERENCE_FONT_PX = 13
CONTEXT_MAX_COLUMNS = len(PANEL_CONTEXTS) + 1
QUICK_MAX_COLUMNS = 2
FAVORITE_MAX_COLUMNS = 3
ANATOMY_MIN_CELL_WIDTH = 100
CONTEXT_GRID_SPACING = SPACE_XS
CHIP_GRID_SPACING = SPACE_SM


def cell_width_at_font(reference_px: int, font_px: int) -> int:
    """Scale *reference_px* (measured at 13 px) proportionally to *font_px*."""
    if font_px <= 0:
        return reference_px
    return int(round(reference_px * max(1.0, font_px / PANEL_REFERENCE_FONT_PX)))


def reflow_tool_rows(w: Any) -> None:
    """Keep worksheet sections single-column and reflow the 2..4-col anatomy board."""
    viewport = getattr(w, "_scroll_viewport", None)
    width = viewport.width() if viewport is not None else w.width()
    for section in w._section_widgets:
        try:
            section.set_columns(1)
        except RuntimeError:  # pragma: no cover - a rebuild deleted the widget
            pass
    grid = getattr(w, "_anatomy_grid", None)
    buttons = getattr(w, "_anatomy_buttons", ())
    if grid is None or not buttons:
        return
    anatomy_cell = cell_width_at_font(ANATOMY_MIN_CELL_WIDTH, w.font().pixelSize())
    anatomy_columns = max(2, min(4, width // anatomy_cell))
    if anatomy_columns == w._anatomy_columns:
        return
    for button in buttons:
        grid.removeWidget(button)
    for column in range(4):
        grid.setColumnStretch(column, 1 if column < anatomy_columns else 0)
    for index, button in enumerate(buttons):
        grid.addWidget(button, index // anatomy_columns, index % anatomy_columns)
    grid.invalidate()
    grid.activate()
    board = grid.parentWidget()
    if board is not None:
        board.updateGeometry()
    w._sections_layout.invalidate()
    w._sections_layout.activate()
    w._anatomy_columns = anatomy_columns


def apply_chip_reflow(w: Any) -> None:
    """Reflow context, quick, favourite and anatomy grids for current width."""
    w._reflow_tool_rows()
    context_buttons = list(w._context_buttons.values())
    context_width = w._grid_available_width(w._context_grid)
    context_labels = [str(button.property("_panel_full_text") or button.text()) for button in context_buttons]
    w._context_columns = w._place_grid_widgets(
        w._context_grid,
        context_buttons,
        w._columns_for_texts(
            context_labels,
            available_width=context_width,
            max_columns=CONTEXT_MAX_COLUMNS,
            spacing=CONTEXT_GRID_SPACING,
        ),
        w._context_columns,
    )
    w._elide_grid_buttons(
        context_buttons,
        columns=w._context_columns,
        available_width=context_width,
        spacing=CONTEXT_GRID_SPACING,
    )

    quick_width = w._grid_available_width(w._quick_grid)
    quick_columns = w._columns_for_buttons(
        w._quick_buttons,
        available_width=quick_width,
        max_columns=QUICK_MAX_COLUMNS,
        spacing=CHIP_GRID_SPACING,
    )
    w._quick_columns = w._place_grid_widgets(
        w._quick_grid,
        w._quick_buttons,
        quick_columns,
        w._quick_columns,
    )
    w._elide_grid_buttons(
        w._quick_buttons,
        columns=w._quick_columns,
        available_width=quick_width,
        spacing=CHIP_GRID_SPACING,
    )

    favorite_width = w._grid_available_width(w._favorites_grid)
    favorite_columns = w._columns_for_buttons(
        w._favorite_buttons,
        available_width=favorite_width,
        max_columns=FAVORITE_MAX_COLUMNS,
        spacing=CHIP_GRID_SPACING,
    )
    w._favorite_columns = w._place_grid_widgets(
        w._favorites_grid,
        w._favorite_buttons,
        favorite_columns,
        w._favorite_columns,
    )
    w._elide_grid_buttons(
        w._favorite_buttons,
        columns=w._favorite_columns,
        available_width=favorite_width,
        spacing=CHIP_GRID_SPACING,
    )
