"""The drag move gating and the release handlers (extracted from ViewerWidget).

A live zone drag only accepts left-button moves.  Releasing ends the drag:
the release resolves the cursor through the widget's view-event mapping,
cancels the drag when the cursor cannot be resolved, and otherwise
finalizes the grabbed point at the release position.  The global release
variant is used when the mouse leaves the viewport mid-drag; the zone
release delegates to the plain release once the zone guards pass.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt


def handle_contour_zone_drag(v: Any, ev: Any) -> bool:
    """Accept the move event only for a live left-button zone drag."""
    if not v._zone_drag_active or v._drag_session is None:
        return False
    if ev.button() != Qt.MouseButton.LeftButton:
        return False
    return True


def handle_contour_drag_release(v: Any, ev: Any) -> bool:
    """Finalize the drag at the release position; cancel when unresolvable."""
    if v._drag_session is None:
        return False
    if ev.button() != Qt.MouseButton.LeftButton:
        return False
    cursor = v._map_view_event(ev)
    if cursor is None:
        v._cancel_contour_drag()
        return True
    contour_index, _, _, grab_index, _ = v._drag_session
    v._finalize_contour_point_drag(
        contour_index,
        grab_index,
        cursor[0],
        cursor[1],
    )
    return True


def handle_contour_drag_release_from_global(v: Any, global_pos: Any) -> None:
    """Finalize the drag from a global position (release outside the viewport)."""
    if v._drag_session is None:
        return
    cursor = v._cursor_from_global(global_pos)
    if cursor is None:
        v._cancel_contour_drag()
        return
    contour_index, _, _, grab_index, _ = v._drag_session
    v._finalize_contour_point_drag(
        contour_index,
        grab_index,
        cursor[0],
        cursor[1],
    )


def handle_contour_zone_release(v: Any, ev: Any) -> bool:
    """Release inside the zone: guard, then delegate to the plain release."""
    if not v._zone_drag_active or v._drag_session is None:
        return False
    return bool(v._handle_contour_drag_release(ev))
