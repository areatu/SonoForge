"""The drag session lifecycle and the locked RBF tier resolution (extracted from ViewerWidget).

Starting a drag records the grabbed contour point together with the RBF
influence tier resolved for it: the tier is taken from the cached hover
triple when it still matches, otherwise it is recomputed through
``rbf_influence_weights`` against the current view metrics.  The weights
locked for that tier feed the node highlights during the drag.  Clearing
the session resets the zone flag and the last apply position so a finished
or cancelled drag cannot leak state into the next one.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.domain.services.contour_geometry import (
    rbf_influence_weights,
    tiered_influence_weights,
)


def start_drag_session(
    v: Any,
    contour_index: int,
    x: float,
    y: float,
    grab_index: int,
    locked_tier: int,
) -> None:
    """Record the grabbed contour point and the tier locked for the drag."""
    v._last_drag_apply_pos = None
    v._drag_session = (
        contour_index,
        float(x),
        float(y),
        grab_index,
        locked_tier,
    )


def resolve_locked_tier(
    v: Any,
    contour_index: int,
    grab_index: int,
    cursor: tuple[float, float],
) -> int:
    """Return the RBF influence tier for the grab, preferring the hover cache."""
    if v._hover_contour_index == contour_index and v._hover_tier is not None and v._hover_grab_index == grab_index:
        return int(v._hover_tier)

    contour = v.contour_state.visible[contour_index]
    pinned = v._pinned_indices_for_contour(contour)
    range_width, viewport_w = v._view_metrics_for_rbf()
    _weights, _arc_distance, tier = rbf_influence_weights(
        contour.points,
        cursor,
        grab_index,
        range_width,
        viewport_w,
        pinned_indices=pinned,
    )
    return tier or 1


def locked_drag_weights(
    v: Any,
    contour: Contour,
    grab_index: int,
    locked_tier: int,
) -> np.ndarray:
    """Influence weights for the tier locked when the drag started."""
    pinned = v._pinned_indices_for_contour(contour)
    return tiered_influence_weights(
        contour.points,
        grab_index,
        tier=locked_tier,
        pinned_indices=pinned,
    )


def clear_drag_session(v: Any) -> None:
    """Drop the session, the zone flag and the last apply position."""
    v._drag_session = None
    v._zone_drag_active = False
    v._last_drag_apply_pos = None
