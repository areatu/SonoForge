"""The fusion ghost contour overlay (extracted from ViewerWidget).

When a fusion result is available the previous/next cavity outline can be
painted under the live drawing as a "ghost": the centre contour of the
neighbouring frame (``ghost_mode == "center"``) or one of its neighbouring
contours (``"neighbor"``).  Open arcs additionally get their mitral-annulus
chord painted with the centre ghost pen so the ghost reads like the live
contour geometry.
"""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg


def render_ghost_overlay(v: Any) -> None:
    """Render the ghost contour line(s) for the current ghost mode."""
    v._clear_ghost_overlay()
    if v._ghost_mode == "off":
        return
    result = v._get_fusion_result()
    if result is None:
        return

    if v._ghost_mode == "center":
        contour = result.center_contour
        pen = v._contour_pen_ghost_center
    elif v._ghost_mode == "neighbor":
        contour = result.neighbor_contours.get(v._ghost_neighbor_index)
        pen = v._contour_pen_ghost_neighbor
    else:
        return

    if contour is None:
        return

    x_values, y_values = v._contour_xy(contour, closed=not contour.is_open_arc)
    line_item = pg.PlotDataItem(pen=pen)
    line_item.setZValue(18)
    line_item.setAlpha(0.5, auto=False)
    line_item.setData(x_values, y_values)
    v._view.addItem(line_item)
    v._ghost_items.append(line_item)

    if contour.is_open_arc and contour.mitral_annulus is not None:
        septal, lateral = contour.mitral_annulus
        ma_item = pg.PlotDataItem(pen=v._contour_pen_ghost_center)
        ma_item.setZValue(17)
        ma_item.setAlpha(0.3, auto=False)
        ma_item.setData([septal[0], lateral[0]], [septal[1], lateral[1]])
        v._view.addItem(ma_item)
        v._ghost_items.append(ma_item)
