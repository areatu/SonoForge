"""The drag repaint pass and the programmatic drag step (extracted from ViewerWidget).

While a contour node drag is live every frame repaints the scene, the
dragged contour item and its node items, then the view, the graphics
panel and its viewport.  ``drag_contour_point`` is the programmatic entry
used by tests and scripted paths: it opens a drag session for the contour
when none is live (or a different contour is being dragged) and then
applies the RBF drag step for the point.
"""

from __future__ import annotations

from typing import Any


def flush_drag_paint(v: Any) -> None:
    """Repaint the scene, the dragged contour, its nodes, view and viewport."""
    scene = v._view.scene()
    if scene is not None:
        scene.update()
    if v._drag_overlay_contour_index is not None:
        contour_index = v._drag_overlay_contour_index
        if 0 <= contour_index < len(v._contour_items):
            v._contour_items[contour_index].update()
        if 0 <= contour_index < len(v._contour_nodes):
            for node in v._contour_nodes[contour_index]:
                node.update()
    v._view.update()
    v._graphics.update()
    viewport = v._graphics.viewport()
    if viewport is not None:
        viewport.update()


def drag_contour_point(
    v: Any,
    contour_index: int,
    point_index: int,
    x: float,
    y: float,
) -> None:
    """Programmatic drag step (used by unit tests)."""
    if v._drag_session is None or v._drag_session[0] != contour_index:
        v._begin_contour_node_drag(contour_index, point_index, x, y)
    v._apply_rbf_drag_step(
        contour_index,
        x,
        y,
        grab_index=point_index,
    )
