"""The drag overlay marking and the begin/cancel entry points (extracted from ViewerWidget).

Beginning a contour node drag validates the grab against the editing
locks and the visible contours, resolves the RBF tier through the widget's
session machinery, drops the hover state and records the session before
marking the contour as actively dragged so geometry updates hit the
visible items.  The overlay begin also paints the tier-locked node
highlights; cancelling ends the overlay, clears the session and the hover.
"""

from __future__ import annotations

from typing import Any


def begin_contour_node_drag(
    v: Any,
    contour_index: int,
    point_index: int,
    x: float,
    y: float,
) -> None:
    """Start dragging a contour node, guarded by the editing locks."""
    if v._contour_editing_blocked():
        return
    if contour_index < 0 or contour_index >= len(v.contour_state.visible):
        return
    contour = v.contour_state.visible[contour_index]
    if point_index < 0 or point_index >= len(contour.points):
        return
    locked_tier = v._resolve_locked_tier(contour_index, point_index, (x, y))
    v._clear_contour_hover()
    sx, sy = contour.points[point_index]
    v._start_drag_session(contour_index, sx, sy, point_index, locked_tier)
    v._begin_drag_overlay(contour_index)


def begin_drag_overlay(v: Any, contour_index: int) -> None:
    """Mark contour as actively dragged; geometry updates hit visible items."""
    if contour_index < 0 or contour_index >= len(v.contour_state.visible):
        return
    v._drag_overlay_contour_index = contour_index
    contour = v.contour_state.visible[contour_index]
    if v._drag_session is None:
        return
    weights = v._locked_drag_weights(
        contour,
        v._drag_session[3],
        v._drag_session[4],
    )
    v._update_contour_node_highlights(
        contour_index,
        weights,
        color=v._rbf_highlight_color(contour),
    )


def end_drag_overlay(v: Any, contour_index: int) -> None:
    v._drag_overlay_contour_index = None
    del contour_index


def cancel_contour_drag(v: Any) -> None:
    if v._drag_session is not None:
        v._end_drag_overlay(v._drag_session[0])
    v._clear_drag_session()
    v._clear_contour_hover()
