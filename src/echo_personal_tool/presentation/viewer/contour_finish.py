"""Finishing a contour draw into a stored domain contour (extracted from ViewerWidget).

The ``finish`` pipelines are the commit-time half of contour drawing: the
operator placed the points (or traced a freehand stroke), and these functions
turn the in-progress drawing state into a stored :class:`Contour` — landmark
fit or arc resample for manual placement, dedupe/snap/reduce for closed and
freehand shapes — then clear the drawing, render, run the fresh-contour snap
and emit ``contour_completed``.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.services.contour_geometry import (
    DEFAULT_NODE_COUNT,
    resample_open_arc,
)
from echo_personal_tool.domain.services.mbs_lite_service import fit_contour_from_landmarks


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
