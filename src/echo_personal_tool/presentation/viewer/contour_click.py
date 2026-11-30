"""The contour click pipeline (extracted from ViewerWidget).

Where a click lands while a contour draw is armed decides what it means: a
landmark is placed (MA septal → lateral → apex), a polygon point is added
(with magnetic edge snap once the polygon has enough points), a repeat click
in one spot is the finish gesture, a click on the first polygon point closes
it, and the right button undoes the last point instead of cancelling.
The repeat/duplicate/close helpers belong to this pipeline alone.
"""

from __future__ import annotations

import math
import time
from typing import Any

from PySide6.QtCore import Qt

from echo_personal_tool.presentation.viewer.contour_finish import (
    MIN_POINT_SPACING_PX,
    MIN_POINTS_TO_CLOSE,
)

#: Max time between two clicks of a deliberate finish double-click.
CONTOUR_FINISH_MAX_INTERVAL_MS = 400.0
#: Max on-screen distance between the two clicks of a finish double-click.
CONTOUR_FINISH_MAX_SCREEN_PX = 12.0
#: Clicking this close to the first point closes the polygon instead of adding.
CONTOUR_CLOSE_FIRST_POINT_PX = 16.0


def is_repeat_click(
    v: Any,
    screen_point: tuple[float, float] | None,
    *,
    qt_double: bool,
) -> bool:
    """True when this click lands on the previous one (a real double-click).

    Qt's ``double()`` flag is time-only, so it also fires when the user
    clicks two *different* contour points quickly. Requiring the clicks to
    be within :data:`CONTOUR_FINISH_MAX_SCREEN_PX` of each other is what
    separates "close the contour" from "next point, fast".
    """
    previous = v.contour_state.last_click_screen
    previous_ms = v.contour_state.last_click_ms
    if previous is None or previous_ms is None or screen_point is None:
        # Without a reference click the gesture cannot be verified — never
        # close a contour on a guess.
        return False
    elapsed = (time.monotonic() * 1000.0) - previous_ms
    if elapsed > CONTOUR_FINISH_MAX_INTERVAL_MS:
        return False
    distance = math.hypot(screen_point[0] - previous[0], screen_point[1] - previous[1])
    return distance <= CONTOUR_FINISH_MAX_SCREEN_PX


def is_close_first_point_click(v: Any, screen_point: tuple[float, float] | None) -> bool:
    """True when the click lands on the first polygon point (click-to-close)."""
    if screen_point is None or v.contour_state.first_point_screen is None:
        return False
    if len(v.contour_state.active_arc_points) < MIN_POINTS_TO_CLOSE:
        return False
    first = v.contour_state.first_point_screen
    distance = math.hypot(screen_point[0] - first[0], screen_point[1] - first[1])
    return distance <= CONTOUR_CLOSE_FIRST_POINT_PX


def is_duplicate_point(
    v: Any,
    view_point: tuple[float, float],
    screen_point: tuple[float, float] | None,
) -> bool:
    """True when the click repeats the previous point (trembling hand)."""
    if not v.contour_state.active_arc_points:
        return False
    last = v.contour_state.active_arc_points[-1]
    if math.hypot(view_point[0] - last[0], view_point[1] - last[1]) <= MIN_POINT_SPACING_PX:
        return True
    if screen_point is None or v.contour_state.last_point_screen is None:
        return False
    previous = v.contour_state.last_point_screen
    return math.hypot(screen_point[0] - previous[0], screen_point[1] - previous[1]) <= MIN_POINT_SPACING_PX


def handle_contour_click(v: Any, point: tuple[float, float]) -> bool:
    """Route a view-space click by the armed drawing stage."""
    if not v.contour_state.mode_active or v._active_contour_item is None:
        return False

    click = (float(point[0]), float(point[1]))
    if v.contour_state.stage == "ma_septal":
        v.contour_state.active_mitral_septal = click
        v.contour_state.stage = "ma_lateral"
    elif v.contour_state.stage == "ma_lateral":
        if v.contour_state.active_mitral_septal is None:
            return False
        v.contour_state.active_mitral_annulus = (v.contour_state.active_mitral_septal, click)
        v._show_active_ma_chord()
        v.contour_state.stage = "apex"
    elif v.contour_state.stage == "apex":
        v.contour_state.active_apex_landmark = click
        v._update_active_contour_item()
        if v.contour_state.mode_kind == "model":
            finished = v._finish_model_contour(apex=click)
        else:
            finished = v._finish_manual_contour(apex=click)
        if not finished:
            v.contour_state.stage = "apex"
        return True
    elif v.contour_state.stage == "arc":
        v.contour_state.active_arc_points.append(click)
    elif v.contour_state.stage == "polygon":
        v.contour_state.active_arc_points.append(click)
        if (
            v._magnetic_snap_enabled
            and not v._is_unassisted_freehand_trace()
            and len(v.contour_state.active_arc_points) >= 5
        ):
            edge_map = v.get_edge_map()
            if edge_map is not None:
                from echo_personal_tool.domain.services.contour_edge_snap import (
                    outward_normal_at_index_closed,
                    snap_magnetic_point,
                )

                idx = len(v.contour_state.active_arc_points) - 1
                normal = outward_normal_at_index_closed(v.contour_state.active_arc_points, idx)
                snapped = snap_magnetic_point(
                    edge_map,
                    v.contour_state.active_arc_points[idx][0],
                    v.contour_state.active_arc_points[idx][1],
                    normal,
                )
                if snapped is not None:
                    v.contour_state.active_arc_points[idx] = snapped
    v._update_active_contour_item()
    return True


def handle_contour_mouse_click(v: Any, ev: Any) -> bool:
    """Qt-level dispatch: right-click undoes, left-click routes by stage."""
    if not v.contour_state.mode_active:
        return False

    if ev.button() == Qt.MouseButton.RightButton:
        # Right-click = undo the last point instead of losing the whole contour.
        if v._undo_last_contour_point():
            ev.accept()
            return True
        return False

    if ev.button() != Qt.MouseButton.LeftButton:
        return False

    # Point placed (click): the hold drops unless the persistent (second
    # point in a linear caliper) mode is armed — owned by the controller.
    v._magnifier_controller.notify_point_placed()
    ev.accept()
    qt_double = bool(ev.double())
    screen_point = v._event_screen_point(ev)
    repeat_click = is_repeat_click(v, screen_point, qt_double=qt_double)

    if v.contour_state.freehand_recording and (
        v.contour_state.area_tool_mode == "freehand" or v.contour_state.freehand_open_arc
    ):
        # A repeat click in place is the finish gesture. Otherwise an
        # open-arc trace also lets a plain click drop a single node.
        v.contour_state.remember_click(screen_point)
        if repeat_click and len(v.contour_state.freehand_points) >= MIN_POINTS_TO_CLOSE:
            v._finish_active_freehand_contour()
            return True
        if v.contour_state.freehand_open_arc:
            point = v._view.mapSceneToView(ev.scenePos())
            view_point = (float(point.x()), float(point.y()))
            if (
                not v.contour_state.freehand_points
                or v._distance(v.contour_state.freehand_points[-1], view_point) > MIN_POINT_SPACING_PX
            ):
                v.contour_state.freehand_points.append(view_point)
                v._update_freehand_preview()
        return True

    point = v._view.mapSceneToView(ev.scenePos())
    view_point = (float(point.x()), float(point.y()))
    placed_points = v.contour_state.active_arc_points if v.contour_state.stage == "polygon" else None

    if placed_points is not None:
        if is_close_first_point_click(v, screen_point):
            # Click on the first point closes the polygon (no duplicate point).
            v.finish_contour()
            return True
        if repeat_click and len(placed_points) >= MIN_POINTS_TO_CLOSE:
            # Deliberate double-click in one spot: finish, do not add the
            # duplicate point that Qt folded into this event.
            v.finish_contour()
            return True
        if is_duplicate_point(v, view_point, screen_point):
            # Same spot twice — keep the polygon clean, but remember the
            # click so a following one still counts as a finish gesture.
            v.contour_state.remember_click(screen_point)
            return True
        if len(placed_points) == 0:
            v.contour_state.first_point_screen = screen_point
        v.contour_state.last_point_screen = screen_point
        v.contour_state.remember_click(screen_point)
        v.handle_contour_click(view_point)
        return True

    # Landmark stages (LV/LA contour: MA septal → MA lateral → apex → arc).
    # Only a double-click *in one spot* finishes; a Qt "double" that lands
    # elsewhere is the next landmark placed quickly.
    if repeat_click:
        v.finish_contour()
        return True
    v.contour_state.remember_click(screen_point)
    v.handle_contour_click(view_point)
    return True


def undo_last_contour_point(v: Any) -> bool:
    """Remove the most recently placed point of the active contour."""
    if v.contour_state.freehand_recording and v.contour_state.freehand_points:
        v.contour_state.freehand_points.pop()
        v._update_freehand_preview()
        return True
    if not v.contour_state.active_arc_points:
        return False
    v.contour_state.active_arc_points.pop()
    v.contour_state.last_point_screen = None
    if v.contour_state.stage == "polygon" and not v.contour_state.active_arc_points:
        v.contour_state.first_point_screen = None
    v._update_active_contour_item()
    v._update_planimeter_progress_label()
    return True
