"""Refining open-arc contours against the image (extracted from ViewerWidget).

Two refinement paths keep a manual/model LV arc on the myocardium: the «R»
key runs the MBS-lite edge refinement synchronously for the first matching
contour of the current frame, and the LA-assist flow launches an optical-flow
worker in the background whose result is folded back into the contour when
it arrives (points count must still match the contour it was launched for).
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from PySide6.QtCore import Qt

from echo_personal_tool.domain.services.mbs_lite_service import refine_open_arc_contour


def refine_active_open_contour(v: Any) -> tuple[bool, str]:
    """Smooth manual/model LV open-arc nodes on the current frame (R key)."""
    if v._current_frame is None:
        return False, ""
    frame_index = v._contour_frame_index()
    instance_uid = v.current_instance_uid()
    for contour_index, contour in enumerate(v.contour_state.visible):
        if (
            contour.source not in {"manual", "model", "ai"}
            or not contour.is_open_arc
            or contour.mitral_annulus is None
            or contour.frame_index != frame_index
            or (
                instance_uid is not None
                and contour.sop_instance_uid is not None
                and contour.sop_instance_uid != instance_uid
            )
        ):
            continue
        refined, mode = refine_open_arc_contour(
            v._current_frame,
            contour,
            display_levels=v.display.effective_levels(),
        )
        refined = replace(
            refined, auto_edited=contour.auto_edited or contour.auto_generated or contour.source != "manual"
        )
        v.contour_state.visible[contour_index] = refined
        v.contour_state.upsert(refined)
        v._render_contours_for_current_frame()
        v._refresh_frame_overlays()
        if not v._syncing_state:
            v.contours_changed.emit(v.contours())
        return True, mode
    return False, ""


def apply_optical_flow_refinement(v: Any, contour_index: int) -> None:
    """Launch optical flow refinement for a contour in a background thread."""
    if contour_index < 0 or contour_index >= len(v.contour_state.visible):
        return
    contour = v.contour_state.visible[contour_index]
    if contour.unassisted:
        return
    if v._current_state is None or v._current_state.instance is None:
        return
    instance = v._current_state.instance
    if instance.path is None:
        return
    # Only refine open-arc contours (LV/LA)
    if not contour.is_open_arc or len(contour.points) < 4:
        return

    from PySide6.QtCore import QThreadPool

    from echo_personal_tool.application.workers.optical_flow_refine_worker import (
        OpticalFlowRefineWorker,
    )

    worker = OpticalFlowRefineWorker(
        source_path=instance.path,
        media_format=instance.media_format,
        contour_points=list(contour.points),
        current_frame_idx=v._current_state.current_frame_index or 0,
        total_frames=instance.number_of_frames,
        frame_time_ms=instance.frame_time_ms,
    )
    worker.signals.finished.connect(
        lambda points, idx=contour_index: v._on_optical_flow_refined(idx, points),
        Qt.ConnectionType.QueuedConnection,
    )
    QThreadPool.globalInstance().start(worker)


def on_optical_flow_refined(v: Any, contour_index: int, refined_points: list) -> None:
    """Apply optical flow refined points to the contour."""
    if contour_index < 0 or contour_index >= len(v.contour_state.visible):
        return
    contour = v.contour_state.visible[contour_index]
    if len(refined_points) != len(contour.points):
        return
    # Update contour points
    contour.points[:] = refined_points
    v.contour_state.upsert(contour)
    # Re-render
    v._render_contours_for_current_frame()
    v.contours_changed.emit(v.contours())
