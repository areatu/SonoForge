"""The contour hover target and the zone press that starts a drag (extracted from ViewerWidget).

Hovering near a contour finds the best grab candidate: for every visible
contour the nearest unpinned control point is taken, the RBF influence tier
of the cursor distance is computed, and the contour with the smallest arc
distance wins.  A left-button press inside that zone starts the drag session
through the widget's drag machinery and records the hover triple.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from PySide6.QtCore import Qt

from echo_personal_tool.domain.services.contour_geometry import (
    nearest_control_point_index,
    rbf_influence_weights,
)


def compute_hover_target(
    v: Any,
    cursor: tuple[float, float],
) -> tuple[int, int, np.ndarray, float] | None:
    """Best (contour_index, grab_index, weights, tier) under the cursor, if any."""
    if v._contour_editing_blocked() or not v.contour_state.visible:
        return None

    range_width, viewport_w = v._view_metrics_for_rbf()
    best: tuple[float, int, int, np.ndarray, float] | None = None
    for contour_index, contour in enumerate(v.contour_state.visible):
        if len(contour.points) < 2:
            continue
        pinned = v._pinned_indices_for_contour(contour)
        grab_index = nearest_control_point_index(
            contour.points,
            cursor,
            pinned_indices=pinned,
        )
        weights, _arc_distance, tier = rbf_influence_weights(
            contour.points,
            cursor,
            grab_index,
            range_width,
            viewport_w,
            pinned_indices=pinned,
        )
        if tier is None:
            continue
        if best is None or _arc_distance < best[0]:
            best = (_arc_distance, contour_index, grab_index, weights, tier)
    if best is None:
        return None
    _, contour_index, grab_index, weights, _tier = best
    return contour_index, grab_index, weights, _tier


def handle_contour_zone_press(v: Any, ev: Any) -> bool:
    """Left press near a contour starts the drag session; anything else is refused."""
    if ev.button() != Qt.MouseButton.LeftButton:
        return False
    if v._contour_editing_blocked() or v._drag_session is not None:
        return False
    cursor = v._map_view_event(ev)
    if cursor is None:
        return False

    target = compute_hover_target(v, cursor)
    if target is None:
        return False

    contour_index, grab_index, _weights, tier = target
    v._zone_drag_active = True
    v._start_drag_session(contour_index, cursor[0], cursor[1], grab_index, tier)
    v._begin_drag_overlay(contour_index)
    v._hover_contour_index = contour_index
    v._hover_grab_index = grab_index
    v._hover_tier = tier
    return True


def update_contour_hover(v: Any, cursor: tuple[float, float]) -> bool:
    """Refresh the node highlights for the contour under the cursor."""
    target = compute_hover_target(v, cursor)
    if target is None:
        v._clear_contour_hover()
        return False

    contour_index, _grab_index, weights, tier = target
    if v._hover_contour_index not in (None, contour_index):
        v._clear_contour_node_highlights(v._hover_contour_index)
    v._hover_contour_index = contour_index
    v._hover_grab_index = _grab_index
    v._hover_tier = tier
    color = v._rbf_highlight_color(v.contour_state.visible[contour_index])
    v._update_contour_node_highlights(contour_index, weights, color=color)
    return True
