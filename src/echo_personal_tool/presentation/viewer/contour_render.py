"""Rendering a committed contour into the view (extracted from ViewerWidget).

One committed contour becomes up to three layers: the contour line (z=20,
open arcs are drawn open — the MA chord closes them), the MA chord itself
(z=19) and a draggable node handle per point.  Confirmed LV open arcs
additionally get the Simpson lines; AI-review contours do not (they are not
measurements yet).
"""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer.graphics_items import _ContourNodeItem


def create_contour_render(
    v: Any,
    contour: Contour,
    contour_index: int,
) -> tuple[pg.PlotDataItem, pg.PlotDataItem | None, list[_ContourNodeItem]]:
    """Build the line, optional MA chord and node items for one contour."""
    pen = v._contour_pen_for(contour)
    line_item = pg.PlotDataItem(pen=pen)
    line_item.setZValue(20)
    x_values, y_values = v._contour_xy(contour, closed=not contour.is_open_arc)
    line_item.setData(x_values, y_values)
    v._view.addItem(line_item)

    ma_item: pg.PlotDataItem | None = None
    if contour.is_open_arc and contour.mitral_annulus is not None:
        septal, lateral = contour.mitral_annulus
        ma_item = pg.PlotDataItem(pen=v._contour_pen_ma)
        ma_item.setZValue(19)
        ma_item.setData([septal[0], lateral[0]], [septal[1], lateral[1]])
        v._view.addItem(ma_item)

    # Simpson visualization for confirmed LV contours
    if contour.chamber.upper() == "LV" and contour.is_open_arc and not contour.review_pending:
        v._append_simpson_lines(contour)

    node_items: list[_ContourNodeItem] = []
    for point_index, point in enumerate(contour.points):
        node = _ContourNodeItem(v, contour_index, point_index, point, pen)
        v._view.addItem(node)
        node_items.append(node)
    return line_item, ma_item, node_items
