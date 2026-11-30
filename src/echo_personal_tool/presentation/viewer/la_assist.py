"""The LA AI-assist flow and its pending review contour (extracted from ViewerWidget).

A manual LA contour can request an AI-assisted replacement: the widget calls
the provider's ``request`` with the operator's three landmarks, the provider
answers on its ``ready`` signal (connected lazily on the first request), and
the assisted contour replaces the operator's drawing — unless the operator
already moved to another frame (stale result) or drew the contour as an
unassisted trace, which assistants must never touch.  Assisted contours land
in the store with ``review_pending``; the pending one can be found and
discarded for the current frame.
"""

from __future__ import annotations

from typing import Any

import numpy as np


def set_la_assist_provider(
    v: Any,
    request: Any | None,
    ready_signal: Any | None = None,
) -> None:
    """Wire the LA AI-assist request/response ports (issue 420 follow-up, slice 1).

    ``request`` performs the actual call on the application controller;
    ``ready_signal`` is the bound Qt signal the controller emits with the
    assisted contour. The signal is connected lazily, on the first request,
    same timing as before this slice.
    """
    v._la_assist_request = request
    v._la_assist_ready_signal = ready_signal
    v._la_assist_connected = False


def request_la_assist_for_manual(
    v: Any,
    *,
    septal: tuple[float, float],
    lateral: tuple[float, float],
    apex: tuple[float, float],
    frame_index: int,
) -> None:
    """Request LA AI assist for the current manual contour."""
    if v._la_assist_request is None:
        return
    # Connect signal (once)
    if not v._la_assist_connected and v._la_assist_ready_signal is not None:
        v._la_assist_ready_signal.connect(v._on_la_assist_contour_ready)
        v._la_assist_connected = True

    v._la_assist_request(
        frame_index=frame_index,
        user_septal=septal,
        user_lateral=lateral,
        user_apex=apex,
    )


def on_la_assist_contour_ready(v: Any, contour: Any) -> None:
    """Replace current LA contour with AI-assisted version."""
    if contour.chamber != "LA":
        return
    # Guard: ignore stale assist results if user moved to a different frame
    current_frame = v._contour_frame_index()
    if contour.frame_index is not None and current_frame is not None and contour.frame_index != current_frame:
        return
    # Find and replace the existing LA contour
    for i, c in enumerate(v.contour_state.visible):
        if c.chamber == "LA" and c.view == contour.view and c.phase == contour.phase:
            if c.unassisted:
                return
            v.contour_state.visible[i] = contour
            # Update stored contour too
            v.contour_state.upsert(contour)
            # Re-render all contours for current frame
            v._render_contours_for_current_frame()
            # Apply magnetic snap to refine edges
            v._apply_magnetic_snap_to_contour(
                i,
                np.ones(len(contour.points)),
                grab_index=None,
            )
            # Apply optical flow refinement in background
            v._apply_optical_flow_refinement(i)
            v.contours_changed.emit(v.contours())
            break


def pending_ai_review_contour(v: Any) -> Any | None:
    """The AI-assisted contour of the current frame awaiting review, if any."""
    frame_index = v._contour_frame_index()
    instance_uid = v.current_instance_uid()
    if frame_index is None:
        return None
    for contour in v.contour_state.stored:
        if (
            contour.source == "ai"
            and contour.review_pending
            and contour.frame_index == frame_index
            and (instance_uid is None or contour.sop_instance_uid is None or contour.sop_instance_uid == instance_uid)
        ):
            return contour
    return None


def discard_pending_ai_contour(v: Any) -> bool:
    """Drop every pending AI contour of the pending one's frame; ``True`` if one went away."""
    pending = pending_ai_review_contour(v)
    if pending is None:
        return False
    instance_uid = v.current_instance_uid()
    v.contour_state.stored = [
        c
        for c in v.contour_state.stored
        if not (
            c.source == "ai"
            and c.review_pending
            and c.frame_index == pending.frame_index
            and c.phase == pending.phase
            and c.view == pending.view
            and (instance_uid is None or c.sop_instance_uid == instance_uid)
        )
    ]
    v._render_contours_for_current_frame()
    return True
