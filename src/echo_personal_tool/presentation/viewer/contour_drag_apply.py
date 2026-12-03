"""Apply and commit contour drags (seam 126)."""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

from echo_personal_tool.domain.calculations.planimeter import is_planimeter_polygon
from echo_personal_tool.domain.services.contour_geometry import (
    DEFAULT_NODE_COUNT,
    MIN_DELTA_NORM,
    apex_point,
    apply_gaussian_displacement,
    resample_open_arc,
    resample_open_arc_landmarks,
)
from echo_personal_tool.presentation.viewer.compare_recalc import recalculate_area_pair


def apply_rbf_drag_step(
    v: Any,
    contour_index: int,
    x: float,
    y: float,
    *,
    grab_index: int,
    force: bool = False,
) -> bool:
    """Return True if displacement was applied."""
    if contour_index < 0 or contour_index >= len(v.contour_state.visible):
        return False
    contour = v.contour_state.visible[contour_index]

    if v._drag_session is None or v._drag_session[0] != contour_index:
        locked_tier = v._resolve_locked_tier(contour_index, grab_index, (x, y))
        v._start_drag_session(contour_index, x, y, grab_index, locked_tier)
        return False

    last_x, last_y = v._drag_session[1], v._drag_session[2]
    session_grab = v._drag_session[3]
    locked_tier = v._drag_session[4]
    rounded_cursor = (round(x, 4), round(y, 4))
    if not force and v._last_drag_apply_pos == rounded_cursor:
        return False
    delta = (x - last_x, y - last_y)
    if not force and math.hypot(delta[0], delta[1]) < MIN_DELTA_NORM:
        return False

    last_index = len(contour.points) - 1
    if is_planimeter_polygon(contour):
        contour.points[session_grab] = (x, y)
        for idx, point in enumerate(contour.points):
            v._contour_nodes[contour_index][idx].setData([point[0]], [point[1]])
        v._refresh_rendered_contour_geometry(contour_index, during_drag=True)
        v._last_drag_apply_pos = rounded_cursor
        v._drag_session = (contour_index, x, y, session_grab, locked_tier)
        v._flush_drag_paint()
        return True

    if contour.is_open_arc and session_grab in (0, last_index):
        contour.points[session_grab] = (x, y)
        v._snap_open_arc_endpoints(contour)
        for idx, point in enumerate(contour.points):
            v._contour_nodes[contour_index][idx].setData([point[0]], [point[1]])
        v._refresh_rendered_contour_geometry(contour_index, during_drag=True)
        v._last_drag_apply_pos = rounded_cursor
        v._drag_session = (contour_index, x, y, session_grab, locked_tier)
        v._flush_drag_paint()
        return True

    weights = v._locked_drag_weights(contour, session_grab, locked_tier)
    updated = apply_gaussian_displacement(contour.points, delta, weights)
    contour.points[:] = updated
    v._snap_open_arc_endpoints(contour)

    color = v._rbf_highlight_color(contour)
    for idx, point in enumerate(contour.points):
        v._contour_nodes[contour_index][idx].setData([point[0]], [point[1]])
    v._update_contour_node_highlights(contour_index, weights, color=color)
    v._refresh_rendered_contour_geometry(contour_index, during_drag=True)
    v._last_drag_apply_pos = rounded_cursor
    v._drag_session = (contour_index, x, y, session_grab, locked_tier)
    v._flush_drag_paint()
    return True


def finalize_contour_point_drag(
    v: Any,
    contour_index: int,
    point_index: int,
    x: float,
    y: float,
) -> None:
    if v._drag_session is None:
        return
    if contour_index < 0 or contour_index >= len(v.contour_state.visible):
        v._cancel_contour_drag()
        return
    contour = v.contour_state.visible[contour_index]
    grab_index = point_index
    if v._drag_session is not None and v._drag_session[0] == contour_index:
        grab_index = v._drag_session[3]
    elif 0 <= point_index < len(contour.points):
        sx, sy = contour.points[point_index]
        locked_tier = v._resolve_locked_tier(
            contour_index,
            point_index,
            (x, y),
        )
        v._start_drag_session(contour_index, sx, sy, point_index, locked_tier)
    v._apply_rbf_drag_step(
        contour_index,
        x,
        y,
        grab_index=grab_index,
        force=True,
    )
    contour = v.contour_state.visible[contour_index]
    locked_tier = v._drag_session[4] if v._drag_session is not None else 1
    contour = replace(
        contour,
        refine_step=0,
        refine_locked_indices=(),
        auto_edited=contour.auto_edited or contour.auto_generated or contour.source != "manual",
    )
    if contour.is_open_arc:
        num_nodes = contour.num_nodes or DEFAULT_NODE_COUNT
        if contour.mitral_annulus is not None and len(contour.points) >= 2:
            septal = (float(contour.points[0][0]), float(contour.points[0][1]))
            lateral = (
                float(contour.points[-1][0]),
                float(contour.points[-1][1]),
            )
            contour = replace(contour, mitral_annulus=(septal, lateral))
            apex = contour.apex_landmark or apex_point(contour.points, contour.mitral_annulus)
            resampled = resample_open_arc_landmarks(
                contour.points,
                septal=septal,
                lateral=lateral,
                apex=apex,
                num_nodes=num_nodes,
            )
            contour.points[:] = resampled
            contour = replace(contour, mitral_annulus=(septal, lateral), apex_landmark=apex)
        else:
            resampled = resample_open_arc(contour.points, num_nodes=num_nodes)
            contour.points[:] = resampled
        v.contour_state.visible[contour_index] = contour
        weights = v._locked_drag_weights(contour, grab_index, locked_tier)
        v._apply_magnetic_snap_to_contour(
            contour_index,
            weights,
            grab_index=grab_index,
        )
        for idx, point in enumerate(contour.points):
            v._contour_nodes[contour_index][idx].setData([point[0]], [point[1]])
    v._end_drag_overlay(contour_index)
    v._refresh_rendered_contour_geometry(contour_index)
    v._refresh_mitral_annulus_line(contour_index)
    v._clear_contour_node_highlights(contour_index)
    v._clear_drag_session()
    v._clear_contour_hover()
    v.contour_state.upsert(contour)
    v.contours_changed.emit(v.contours())
    current_frame = v._contour_frame_index()
    if contour.is_open_arc and contour.frame_index == current_frame:
        v._refresh_frame_overlays()
    elif is_planimeter_polygon(contour) and contour.frame_index == current_frame:
        state = v._comparison_state
        state.contour1_area_cm2, state.contour2_area_cm2 = recalculate_area_pair(
            state.kind,
            v._stored_linear_measurements,
            v.contour_state.stored,
            v._current_state,
            state.frame_index,
            v.current_instance_uid() or "",
        )
        v._emit_stored_linear_measurements()
        v._refresh_frame_overlays()
