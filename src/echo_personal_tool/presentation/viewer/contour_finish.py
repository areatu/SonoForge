"""Finishing a contour draw into a stored domain contour (extracted from ViewerWidget).

The ``finish`` pipelines are the commit-time half of contour drawing: the
operator placed the points (or traced a freehand stroke), and these functions
turn the in-progress drawing state into a stored :class:`Contour` — landmark
fit or arc resample for manual placement, dedupe/snap/reduce for closed and
freehand shapes — then clear the drawing, render, run the fresh-contour snap
and emit ``contour_completed``.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any, Final

from echo_personal_tool.application.localization import tr, tr_plural
from echo_personal_tool.domain.calculations.planimeter import (
    GENERIC_AREA_CHAMBER,
    GENERIC_VOLUME_CHAMBER,
    closed_polygon_area_cm2,
    next_area_label,
    next_volume_label,
)
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.services.contour_geometry import (
    DEFAULT_NODE_COUNT,
    freehand_open_arc_contour,
    resample_open_arc,
)
from echo_personal_tool.domain.services.mbs_lite_service import fit_contour_from_landmarks
from echo_personal_tool.presentation.viewer_measurement_helpers import with_measurement_identity

#: A closed contour needs at least this many distinct points to be measured.
MIN_POINTS_TO_CLOSE: Final = 3
#: Consecutive points closer than this are collapsed by :func:`dedupe_closed_polygon`.
MIN_POINT_SPACING_PX: Final = 0.5


def dedupe_closed_polygon(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Drop consecutive repeats (and a repeat of the first point at the end).

    Zero-length edges make the shoelace area unstable and confuse the
    magnetic snap, so a polygon is cleaned before it is measured.
    """
    cleaned: list[tuple[float, float]] = []
    for point in points:
        if not cleaned:
            cleaned.append(point)
            continue
        last = cleaned[-1]
        if math.hypot(point[0] - last[0], point[1] - last[1]) > MIN_POINT_SPACING_PX:
            cleaned.append(point)
    while len(cleaned) > 1:
        first, last = cleaned[0], cleaned[-1]
        if math.hypot(first[0] - last[0], first[1] - last[1]) > MIN_POINT_SPACING_PX:
            break
        cleaned.pop()
    return cleaned


def finish_closed_contour(v: Any) -> bool:
    """Commit a click-placed closed polygon (generic area/volume chambers)."""
    from echo_personal_tool.domain.services.contour_edge_snap import snap_closed_polygon

    points = dedupe_closed_polygon(list(v.contour_state.active_arc_points))
    if len(points) < MIN_POINTS_TO_CLOSE:
        # Not enough distinct points: keep the drawing so the operator can
        # add the missing point instead of losing the whole contour.
        v._measurement_label.setText(tr_plural("viewer.area_points_needed", MIN_POINTS_TO_CLOSE))
        return False

    if v._magnetic_snap_enabled:
        edge_map = v.get_edge_map()
        if edge_map is not None:
            points = snap_closed_polygon(points, edge_map)

    probe = Contour(
        phase=v.contour_state.active_phase or "GEN",
        view=v.contour_state.active_view,
        chamber=v.contour_state.active_chamber,
        points=list(points),
        frame_index=v._contour_frame_index(),
    )
    if closed_polygon_area_cm2(probe, (1.0, 1.0)) is None:
        # Collinear/degenerate polygon — the area would be meaningless.
        v._measurement_label.setText(tr("viewer.area_degenerate_polygon"))
        return False

    chamber = v.contour_state.active_chamber
    chamber_key = chamber.upper()
    measurement_label = None
    if chamber_key == GENERIC_AREA_CHAMBER:
        measurement_label = next_area_label(tuple(v.contour_state.stored))
    elif chamber_key == GENERIC_VOLUME_CHAMBER:
        measurement_label = next_volume_label(tuple(v.contour_state.stored))

    contour = Contour(
        phase=v.contour_state.active_phase or "GEN",
        view=v.contour_state.active_view,
        chamber=chamber,
        points=points,
        frame_index=v._contour_frame_index(),
        measurement_label=measurement_label,
    )
    contour = with_measurement_identity(contour)
    v._clear_active_contour_drawing()
    v.set_contour_from_domain(contour)
    v._open_label_picker_for_contour(contour)
    v.contour_completed.emit(contour)
    return True


def finish_freehand_contour(v: Any) -> bool:
    """Commit a freehand trace as a closed polygon (generic area/volume)."""
    from echo_personal_tool.domain.services.contour_edge_snap import (
        snap_closed_polygon,
    )
    from echo_personal_tool.domain.services.polygon_reduce import reduce_polygon_points

    if len(v.contour_state.freehand_points) < 3:
        v._clear_active_contour_drawing()
        return False

    unassisted = v._is_unassisted_freehand_trace()
    reduced = reduce_polygon_points(v.contour_state.freehand_points, epsilon=3.0, closed=False)
    if len(reduced) > 30:
        reduced = reduce_polygon_points(reduced, epsilon=5.0, closed=False)
    if len(reduced) > 30:
        reduced = reduce_polygon_points(reduced, epsilon=8.0, closed=False)
    if len(reduced) > 30:
        step = max(1, -(-len(reduced) // 30))
        reduced = reduced[::step]
    if reduced[0] != reduced[-1]:
        reduced.append(reduced[0])

    if v._magnetic_snap_enabled and not unassisted:
        edge_map = v.get_edge_map()
        if edge_map is not None:
            reduced = snap_closed_polygon(reduced, edge_map)

    chamber = v.contour_state.active_chamber
    chamber_key = chamber.upper()
    measurement_label = None
    if chamber_key == GENERIC_AREA_CHAMBER:
        measurement_label = next_area_label(tuple(v.contour_state.stored))
    elif chamber_key == GENERIC_VOLUME_CHAMBER:
        measurement_label = next_volume_label(tuple(v.contour_state.stored))

    contour = Contour(
        phase=v.contour_state.active_phase or "GEN",
        view=v.contour_state.active_view,
        chamber=chamber,
        points=reduced,
        frame_index=v._contour_frame_index(),
        measurement_label=measurement_label,
        unassisted=unassisted,
    )
    v.contour_state.freehand_recording = False
    v.contour_state.freehand_points = []
    contour = with_measurement_identity(contour)
    v._clear_active_contour_drawing()
    v.set_contour_from_domain(contour)
    v._open_label_picker_for_contour(contour)
    v.contour_completed.emit(contour)
    return True


def finish_freehand_open_arc(v: Any) -> bool:
    """Build an open-arc contour from a freehand trace (Variant B).

    The trace is the endocardium; the mitral annulus chord is the automatic
    closing line between the first (septal) and last (lateral) points.
    Simpson volume is independent of which end is septal, so only the strain
    numbering needs the trace to start at the septum (the prompt says so).
    """
    from echo_personal_tool.domain.services.polygon_reduce import reduce_polygon_points

    unassisted = v._is_unassisted_freehand_trace()
    points = dedupe_closed_polygon(list(v.contour_state.freehand_points))
    if len(points) < MIN_POINTS_TO_CLOSE:
        v._measurement_label.setText(tr_plural("viewer.area_points_needed", MIN_POINTS_TO_CLOSE))
        return False

    reduced = reduce_polygon_points(points, epsilon=3.0, closed=False)
    if len(reduced) < 3:
        reduced = points
    contour = freehand_open_arc_contour(
        reduced,
        chamber=v.contour_state.active_chamber,
        phase=v.contour_state.active_phase or "ED",
        view=v.contour_state.active_view,
        frame_index=v._contour_frame_index(),
        unassisted=unassisted,
    )
    v._clear_active_contour_drawing()
    v.set_contour_from_domain(contour)
    if not unassisted and contour.is_open_arc:
        v._auto_snap_new_contour(contour)
    v.contour_completed.emit(contour)
    return True


def finish_manual_contour(v: Any, *, apex: tuple[float, float]) -> bool:
    """Commit a manual three-landmark contour (annulus chord + apex)."""
    if v.contour_state.active_mitral_annulus is None:
        return False

    septal, lateral = v.contour_state.active_mitral_annulus
    chamber = v.contour_state.active_chamber.upper()
    # Captured before `_clear_active_contour_drawing()` resets `_active_contour_phase`
    # to None below — reading the instance attribute after that point always sees
    # None, which silently defeats the "ES" check in the LA-assist trigger further
    # down (issue 420 follow-up, slice 1: found while testing the refactor).
    phase = v.contour_state.active_phase or "ED"
    view = v.contour_state.active_view
    if chamber in {"LV", "LA", "RA", "RV"}:
        try:
            contour = fit_contour_from_landmarks(
                septal=septal,
                lateral=lateral,
                apex=apex,
                phase=phase,
                view=view,
                chamber=chamber,
            )
        except ValueError:
            v.contour_landmark_rejected.emit("invalid")
            return False
        contour = replace(
            contour,
            source="manual",
            frame_index=v._contour_frame_index(),
            apex_landmark=apex,
        )
    else:
        raw_arc = [septal, apex, lateral]
        resampled = resample_open_arc(raw_arc, num_nodes=DEFAULT_NODE_COUNT)
        contour = Contour(
            phase=phase,
            view=view,
            chamber=v.contour_state.active_chamber,
            mitral_annulus=v.contour_state.active_mitral_annulus,
            points=resampled,
            num_nodes=DEFAULT_NODE_COUNT,
            frame_index=v._contour_frame_index(),
        )
    v._clear_active_contour_drawing()
    v.set_contour_from_domain(contour)
    if contour.is_open_arc:
        v._auto_snap_new_contour(contour)
    v.contour_completed.emit(contour)

    # --- Trigger LA assist for A4C ES manual contour ---
    if chamber == "LA" and view == "A4C" and phase == "ES" and v._la_assist_request is not None:
        v._request_la_assist_for_manual(
            septal=septal,
            lateral=lateral,
            apex=apex,
            frame_index=v._contour_frame_index(),
        )
    # --- END NEW ---

    return True


def finish_contour(v: Any) -> bool:
    """Finish the active draw by stage: trace, polygon or landmark arc.

    The arc path resamples the placed nodes (septal → arc points → lateral)
    into ``DEFAULT_NODE_COUNT`` nodes and commits the contour through the
    widget's domain setter, which also emits ``contour_completed``.
    """
    if not v.contour_state.mode_active or v._active_contour_item is None:
        return False
    if v.contour_state.stage == "trace":
        return bool(v._finish_freehand_open_arc())
    if v.contour_state.stage == "polygon":
        return bool(v._finish_closed_contour())
    if (
        v.contour_state.stage != "arc"
        or v.contour_state.active_mitral_annulus is None
        or len(v.contour_state.active_arc_points) < 1
    ):
        return False

    septal, lateral = v.contour_state.active_mitral_annulus
    raw_arc = [septal, *v.contour_state.active_arc_points, lateral]
    resampled = resample_open_arc(raw_arc, num_nodes=DEFAULT_NODE_COUNT)
    apex_landmark = v.contour_state.active_arc_points[0] if v.contour_state.active_arc_points else None
    contour = Contour(
        phase=v.contour_state.active_phase or "GEN",
        view=v.contour_state.active_view,
        chamber=v.contour_state.active_chamber,
        mitral_annulus=v.contour_state.active_mitral_annulus,
        apex_landmark=apex_landmark,
        points=resampled,
        num_nodes=DEFAULT_NODE_COUNT,
        frame_index=v._contour_frame_index(),
    )
    v._clear_active_contour_drawing()
    v.set_contour_from_domain(contour)
    v.contour_completed.emit(contour)
    return True


def finish_model_contour(v: Any, *, apex: tuple[float, float]) -> bool:
    """Finish the model-reconstruction draw at the apex landmark.

    The atlas fit is validated by the mbs service; a degenerate landmark set
    is rejected through ``contour_landmark_rejected`` instead of committing.
    """
    if v.contour_state.active_mitral_annulus is None:
        return False
    septal, lateral = v.contour_state.active_mitral_annulus
    try:
        contour = fit_contour_from_landmarks(
            septal=septal,
            lateral=lateral,
            apex=apex,
            phase=v.contour_state.active_phase or "ED",
            view=v.contour_state.active_view,
            chamber=v.contour_state.active_chamber,
        )
        contour = replace(contour, frame_index=v._contour_frame_index())
    except ValueError:
        v.contour_landmark_rejected.emit("invalid")
        return False
    v._clear_active_contour_drawing()
    v.set_contour_from_domain(contour)
    v._auto_snap_new_contour(contour)
    v.contour_completed.emit(contour)
    return True


#: Sample points dropped per Backspace/right-click segment rollback.
FREEHAND_ROLLBACK_POINTS = 8


def rollback_freehand_segment(v: Any) -> bool:
    """Undo the last drawn segment of an in-progress freehand stroke.

    Bound to Backspace and right-click while a freehand stroke is being
    recorded (A+B). Returns False when no freehand stroke is active so the
    key/button can fall through to its normal handler.
    """
    if not v.contour_state.freehand_recording or not v.contour_state.mode_active:
        return False
    if len(v.contour_state.freehand_points) <= 3:
        # Nothing meaningful left: cancel the whole stroke.
        v.contour_state.freehand_points = []
        v.contour_state.freehand_recording = False
        v.contour_state.freehand_open_arc = False
        v.cancel_active_tool()
        return True
    del v.contour_state.freehand_points[-FREEHAND_ROLLBACK_POINTS:]
    v._update_freehand_preview()
    return True
