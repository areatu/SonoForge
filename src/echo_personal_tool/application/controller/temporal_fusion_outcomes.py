"""Temporal fusion state and post-segmentation outcomes (seam 140)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from echo_personal_tool.application.composition import fusion_jobs_of
from echo_personal_tool.application.fusion_delivery import begin_fusion_run, finish_fusion_run
from echo_personal_tool.application.fusion_jobs import FusionTicket, finalize_fused_contour
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.services.lv_temporal_fusion import compute_window
from echo_personal_tool.domain.services.segmentation_service import (
    exclude_papillary_concavities,
    papillary_mask_cleanup,
)
from echo_personal_tool.infrastructure.i18n import tr, tr_plural


def clear_fusion_state(self: Any) -> None:
    """Clear temporal fusion state after accept/discard/instance change."""
    fusion_jobs_of(self).invalidate()  # late neighbor results cannot resume the run
    self._fusion_in_progress = False
    self._fusion_config = None
    self._fusion_anchor_frame = -1
    self._fusion_phase = None
    self._fusion_view = "A4C"
    self._fusion_chamber = "LV"
    self._fusion_instance_path = None
    self._fusion_original_shape = (0, 0)
    self._fusion_masks = {}
    self._fusion_contours = {}
    self._fusion_window = []
    self._fusion_processed = set()
    self._fusion_result = None


def maybe_start_temporal_fusion(
    self: Any,
    *,
    phase: str,
    view: str,
    chamber: str,
    instance_path: Path | None,
    frame_index: int,
    original_shape: tuple[int, int],
    mask: np.ndarray,
    center_contour: Contour,
) -> None:
    """After center segment, queue neighbors if temporal fusion enabled."""
    config = self._resolve_temporal_fusion_config()
    if config is None:
        return
    if self._current_instance is None:
        return
    total = self._current_instance.number_of_frames
    if total <= 1:
        return

    window = compute_window(frame_index, total, config.window)
    neighbors = [i for i in window if i != frame_index]
    if not neighbors:
        return

    self._fusion_in_progress = True
    self._fusion_config = config
    self._fusion_anchor_frame = frame_index
    self._fusion_phase = phase
    self._fusion_view = view
    self._fusion_chamber = chamber
    self._fusion_instance_path = instance_path
    self._fusion_original_shape = original_shape
    self._fusion_masks = {frame_index: mask}
    self._fusion_contours = {frame_index: center_contour}
    self._fusion_window = window
    self._fusion_processed = {frame_index}  # anchor already done
    self._fusion_result = None
    # One publication ticket per run (#552): a newer run supersedes the older one,
    # so late callbacks of a superseded run cannot contaminate the current one.
    ticket = begin_fusion_run(self, anchor_frame=frame_index, window=tuple(window), original_shape=original_shape)

    self.status_message.emit(tr_plural("status.temporal_fusion_started", len(neighbors)))

    for neighbor_idx in neighbors:
        self._queue_neighbor_segment(neighbor_idx, phase, view, chamber, instance_path, ticket)


def on_neighbor_segment_finished(
    self: Any,
    mask: object,
    *,
    phase: str,
    view: str,
    chamber: str,
    instance_path: Path | None,
    neighbor_idx: int,
    original_shape: tuple[int, int],
    ticket: FusionTicket,
) -> None:
    """Neighbor ONNX finished — store mask and contour, try fusion."""
    if not fusion_jobs_of(self).owns(ticket):
        # A superseded/revoked run: its masks must never reach the current run.
        return
    if not isinstance(mask, np.ndarray):
        self._on_neighbor_segment_failed(neighbor_idx, ticket=ticket)
        return

    is_la = chamber.upper() == "LA"
    if is_la:
        from echo_personal_tool.domain.services.la_segmentation_service import la_mask_to_contour

        try:
            open_points, annulus, apex = la_mask_to_contour(mask, num_nodes=32)
        except ValueError:
            self._on_neighbor_segment_failed(neighbor_idx, ticket=ticket)
            return
        refined_points = open_points
    else:
        cleaned_mask = papillary_mask_cleanup(mask, phase=phase)
        if int(np.count_nonzero(cleaned_mask)) < 80:
            self._on_neighbor_segment_failed(neighbor_idx, ticket=ticket)
            return

        try:
            open_points, annulus, apex = self._open_arc_from_cleaned_mask(
                cleaned_mask,
                original_shape=original_shape,
                view=view,
            )
        except ValueError:
            self._on_neighbor_segment_failed(neighbor_idx, ticket=ticket)
            return
        refined_points = exclude_papillary_concavities(open_points, annulus, apex, phase=phase)

    instance_uid = self._current_instance.sop_instance_uid if self._current_instance is not None else None
    contour = Contour(
        phase=phase,
        view=view,
        chamber=chamber,
        mitral_annulus=annulus,
        apex_landmark=apex,
        points=refined_points,
        source="ai",
        num_nodes=len(refined_points),
        frame_index=neighbor_idx,
        sop_instance_uid=instance_uid,
    )

    self._fusion_masks[neighbor_idx] = mask
    self._fusion_contours[neighbor_idx] = contour
    self._fusion_processed.add(neighbor_idx)

    done = len(self._fusion_processed)
    self.status_message.emit(tr("status.temporal_fusion_progress", done=done, total=len(self._fusion_window)))

    self._try_complete_temporal_fusion(ticket)


def try_complete_temporal_fusion(self: Any, ticket: FusionTicket) -> None:
    """If all window frames processed (or enough valid), run fusion.

    Early-exit: if ≥3 valid frames (including anchor) have completed,
    proceed without waiting for remaining frames (spec §1 partial fusion).
    """
    if not self._fusion_in_progress:
        return

    expected = len(self._fusion_window)
    processed = len(self._fusion_processed)
    valid = len(self._fusion_masks)  # successful segments

    # Full completion
    if processed >= expected:
        pass
    # Early-exit: ≥3 valid frames completed (anchor + ≥2 neighbors)
    elif valid >= 3 and processed >= 3:
        pass
    else:
        return

    self._fusion_in_progress = False
    config = self._fusion_config
    if config is None:
        return

    # Single-use publication ticket (#552): the run publishes only while the
    # document, study generation, SOP, calibration and contours still match the
    # basis it began with. Any decision consumes the ticket — a stale or
    # superseded run is dropped, not published.
    if finish_fusion_run(self, ticket) is not True:
        self._clear_fusion_state()
        return

    anchor = self._fusion_anchor_frame
    center_mask = self._fusion_masks.get(anchor)
    center_contour = self._fusion_contours.get(anchor)
    if center_mask is None or center_contour is None:
        return

    neighbor_masks = {i: m for i, m in self._fusion_masks.items() if i != anchor}
    neighbor_contours = {i: c for i, c in self._fusion_contours.items() if i != anchor}

    # Fuse, optionally refine on the anchor frame (only while it is still the
    # displayed one — refining against a frame the user has scrolled to would
    # move the contour) and quality-gate the result. Publication stays behind
    # the ticket decision above.
    result, fused_contour = finalize_fused_contour(
        center_mask=center_mask,
        center_contour=center_contour,
        neighbor_masks=neighbor_masks,
        neighbor_contours=neighbor_contours,
        anchor_frame=anchor,
        phase=self._fusion_phase or "ED",
        config=config,
        original_shape=self._fusion_original_shape,
        chamber=self._fusion_chamber,
        refine_pixels=(
            self._current_frame_pixels
            if self._current_frame_pixels is not None
            and self._loaded_frame_index == anchor
            and self._should_auto_refine_after_segment()
            else None
        ),
        refine_is_cine=self._current_instance is not None and self._current_instance.media_format != "dicom",
        instance_pixel_spacing=getattr(self._current_instance, "pixel_spacing", None),
    )

    self._fusion_result = result

    contours = [
        existing
        for existing in self._state_manager.snapshot.contours
        if not (
            existing.phase == fused_contour.phase
            and existing.view == fused_contour.view
            and existing.chamber == fused_contour.chamber
        )
    ]
    contours.append(fused_contour)
    self.on_contours_changed(contours)

    self.status_message.emit(
        tr(
            "status.temporal_fusion_complete",
            used=result.frames_used,
            requested=result.frames_requested,
        )
    )

    # Release fusion intermediate data to free memory
    self._fusion_masks.clear()
    self._fusion_contours.clear()
    self._fusion_processed.clear()
