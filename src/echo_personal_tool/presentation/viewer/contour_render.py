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
from echo_personal_tool.domain.services.contour_geometry import sample_spline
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


def contour_xy(
    contour: Contour,
    *,
    closed: bool = False,
) -> tuple[list[float], list[float]]:
    """Line coordinates for one contour: raw polygons, sampled splines otherwise."""
    from echo_personal_tool.domain.calculations.planimeter import is_planimeter_polygon

    points = list(contour.points)
    if not points:
        return [], []
    if is_planimeter_polygon(contour) or (contour.is_open_arc and len(points) >= 2):
        if closed and points:
            points = [*points, points[0]]
        return [point[0] for point in points], [point[1] for point in points]
    if closed and points:
        points = sample_spline(points + [points[0]], num_samples=max(len(points) * 8, 128))
    elif len(points) >= 3:
        points = sample_spline(points, num_samples=max(len(points) * 8, 128))
    return [point[0] for point in points], [point[1] for point in points]


def rebuild_contour_pens(v: Any, preferences: Any) -> None:
    """Rebuild the pen set from the user preferences (widths change)."""
    from PySide6.QtCore import Qt

    from echo_personal_tool.presentation import dark_theme

    manual_width = preferences.contour_pen_manual_width
    ai_width = preferences.contour_pen_ai_width
    simpson_width = preferences.contour_pen_simpson_width
    v._contour_pen_manual = pg.mkPen(dark_theme.get_theme_tokens()["overlay.contour.manual"], width=manual_width)
    v._contour_pen_ai = pg.mkPen(dark_theme.get_theme_tokens()["overlay.contour.auto"], width=ai_width)
    v._contour_pen_ai_pending = pg.mkPen(
        dark_theme.get_theme_tokens()["overlay.contour.auto"], width=ai_width, style=Qt.PenStyle.DashLine
    )
    v._contour_pen_model = pg.mkPen(dark_theme.get_theme_tokens()["overlay.contour.model"], width=simpson_width)
    ma_width = max(1.0, manual_width * 0.5)
    v._contour_pen_ma = pg.mkPen(
        dark_theme.get_theme_tokens()["overlay.contour.manual"], width=ma_width, style=Qt.PenStyle.DashLine
    )


def refresh_rendered_contour_pens(v: Any) -> None:
    """Re-apply the current pens to every rendered contour layer."""
    if v._active_contour_item is not None:
        v._active_contour_item.setPen(v._contour_pen_manual)
    if v._active_ma_chord_item is not None:
        v._active_ma_chord_item.setPen(v._contour_pen_ma)
    for contour_index, contour in enumerate(v.contour_state.visible):
        if contour_index >= len(v._contour_items):
            continue
        pen = v._contour_pen_for(contour)
        v._contour_items[contour_index].setPen(pen)
        if contour_index < len(v._contour_ma_items):
            ma_item = v._contour_ma_items[contour_index]
            if ma_item is not None:
                ma_item.setPen(v._contour_pen_ma)
        if contour_index < len(v._contour_nodes):
            for node in v._contour_nodes[contour_index]:
                node.setPen(pen)
                node.setBrush(pg.mkBrush(pen.color()))


def refresh_rendered_contour_geometry(v: Any, contour_index: int, *, during_drag: bool = False) -> None:
    """Update one rendered contour line (raw while dragging, sampled otherwise)."""
    from echo_personal_tool.domain.calculations.planimeter import is_planimeter_polygon

    if contour_index < 0 or contour_index >= len(v.contour_state.visible):
        return
    if contour_index >= len(v._contour_items):
        return
    contour = v.contour_state.visible[contour_index]
    closed = not contour.is_open_arc
    if during_drag:
        if not contour.is_open_arc and is_planimeter_polygon(contour) and contour.points:
            closed_points = [*contour.points, contour.points[0]]
            x_values = [point[0] for point in closed_points]
            y_values = [point[1] for point in closed_points]
        else:
            x_values = [point[0] for point in contour.points]
            y_values = [point[1] for point in contour.points]
    else:
        x_values, y_values = contour_xy(contour, closed=closed)
    v._contour_items[contour_index].setData(x_values, y_values)
    # Update Simpson lines if this is a confirmed LV contour
    if not during_drag and contour.chamber.upper() == "LV" and contour.is_open_arc and not contour.review_pending:
        v._update_simpson_lines(contour_index, contour)


def clear_rendered_contours(v: Any) -> None:
    """Remove every rendered contour layer and reset the visible list."""
    for nodes in v._contour_nodes:
        for node in nodes:
            v._view.removeItem(node)
    for item in v._contour_items:
        v._view.removeItem(item)
    for ma_item in v._contour_ma_items:
        if ma_item is not None:
            v._view.removeItem(ma_item)
    for simpson_item in v._contour_simpson_items:
        v._view.removeItem(simpson_item)
    v._contour_items.clear()
    v._contour_nodes.clear()
    v._contour_ma_items.clear()
    v._contour_simpson_items.clear()
    v.contour_state.visible.clear()


def append_rendered_contour(v: Any, contour: Contour) -> None:
    """Render one more stored contour at the next visible index."""
    contour_index = len(v.contour_state.visible)
    v.contour_state.visible.append(contour)
    line_item, ma_item, node_items = v._create_contour_render(contour, contour_index)
    v._contour_items.append(line_item)
    v._contour_ma_items.append(ma_item)
    v._contour_nodes.append(node_items)
    v._reindex_contour_nodes()


def render_contours_for_current_frame(v: Any) -> None:
    """Show only the stored contours of the frame on screen (and instance)."""
    if v._current_state is None:
        visible = list(v.contour_state.stored)
    else:
        frame_index = v._current_state.current_frame_index
        instance_uid = v.current_instance_uid()
        visible = [
            contour
            for contour in v.contour_state.stored
            if contour.frame_index == frame_index
            and (instance_uid is None or contour.sop_instance_uid is None or contour.sop_instance_uid == instance_uid)
        ]
    clear_rendered_contours(v)
    for contour in visible:
        append_rendered_contour(v, contour)
