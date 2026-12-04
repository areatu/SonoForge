"""LA segmentation availability and post-inference outcomes (seam 139)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import numpy as np

from echo_personal_tool.application.composition import services_of
from echo_personal_tool.application.fusion_delivery import finish_assist_request
from echo_personal_tool.application.fusion_jobs import AssistTicket
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.infrastructure.i18n import tr
from echo_personal_tool.keyboard_shortcuts import shortcut_label

logger = logging.getLogger(__name__)


def la_segmenter_available(self: Any) -> bool:
    """Check if LA ONNX model is available."""
    bound = services_of(self)
    if bound is not None and not bound.capabilities.ai_segmentation:
        return False
    from echo_personal_tool.infrastructure.onnx_engine import (
        _default_models_dir,
        _load_manifest,
        _resolve_model_path,
    )

    models_dir = bound.paths.models_dir if bound is not None else _default_models_dir()
    manifest = _load_manifest(models_dir)
    if manifest is None:
        return False
    path = _resolve_model_path(models_dir, manifest, manifest_section="la_inference")
    return path is not None and path.is_file()


def on_la_auto_segment_finished(
    self: Any,
    phase: str,
    view: str,
    chamber: str,
    instance_path: Path | None,
    frame_index: int,
    original_shape: tuple[int, int],
    mask: object,
) -> None:
    """Post-inference: LA mask → contour → refine → reject gate → review."""
    logger.debug(
        "[LA-APP] segmentation finished: phase=%s chamber=%s mask_type=%s frame=%d",
        phase,
        chamber,
        type(mask).__name__,
        frame_index,
    )
    from echo_personal_tool.domain.services.la_segmentation_service import (
        explain_la_auto_reject_reason,
        la_mask_boundary_to_open_arc,
        la_mask_to_contour,
    )

    self._segment_in_progress = False
    if not self._auto_segment_context_matches(instance_path, frame_index):
        return
    if not isinstance(mask, np.ndarray):
        return

    mask_pixels = int(np.count_nonzero(mask))
    if mask_pixels < 80:
        self.status_message.emit(tr("app.segmentation_mask_too_small"))
        return

    try:
        open_points, annulus, apex = la_mask_to_contour(mask, num_nodes=32)
    except ValueError:
        self.status_message.emit(tr("app.segmentation_no_contour"))
        return

    # Optional auto-refine (LA-specific active contour with mask prior)
    if self._current_frame_pixels is not None and self._should_auto_refine_after_segment(
        manifest_section="la_inference",
    ):
        from echo_personal_tool.domain.services.mbs_lite_service import refine_open_arc_contour

        instance_uid = self._current_instance.sop_instance_uid if self._current_instance is not None else None
        draft = Contour(
            phase=phase,
            view=view,
            chamber=chamber,
            mitral_annulus=annulus,
            apex_landmark=apex,
            points=open_points,
            source="ai",
            num_nodes=32,
            frame_index=frame_index,
            sop_instance_uid=instance_uid,
        )
        mask_boundary = la_mask_boundary_to_open_arc(mask, annulus[0], annulus[1], apex, num_nodes=32)
        refined, _ = refine_open_arc_contour(
            self._current_frame_pixels,
            draft,
            cine=False,
            mask_prior=mask_boundary,
        )
        open_points = list(refined.points)
        if refined.mitral_annulus is not None:
            annulus = refined.mitral_annulus
        if refined.apex_landmark is not None:
            apex = refined.apex_landmark

    instance_uid = self._current_instance.sop_instance_uid if self._current_instance is not None else None
    contour = Contour(
        phase=phase,
        view=view,
        chamber=chamber,
        mitral_annulus=annulus,
        apex_landmark=apex,
        points=open_points,
        source="ai",
        num_nodes=32,
        frame_index=frame_index,
        sop_instance_uid=instance_uid,
        review_pending=True,
        refine_step=0,
        refine_locked_indices=(),
    )

    pixel_spacing, _ = self._resolve_pixel_spacing(self._state_manager.snapshot)
    reject_reason = explain_la_auto_reject_reason(
        contour,
        pixel_spacing,
        mask_pixels=mask_pixels,
        mask=mask,
        roi_xyxy=self._last_segment_roi_xyxy,
    )
    if reject_reason is not None:
        self.status_message.emit(tr("app.segmentation_reject", reason=reject_reason, mask=mask_pixels, arc=0))
        return

    review_status = tr(
        "app.ai_review_prompt",
        view=view,
        phase=phase,
        refine_key=shortcut_label("refine_contour"),
        accept_key=shortcut_label("finish_tool"),
    )
    contours = [
        existing
        for existing in self._state_manager.snapshot.contours
        if not (existing.phase == phase and existing.view == view and existing.chamber == chamber)
    ]
    contours.append(contour)
    self.status_message.emit(review_status)
    self.on_contours_changed(contours)

    # Temporal fusion: after showing center contour, queue neighbors
    self._maybe_start_temporal_fusion(
        phase=phase,
        view=view,
        chamber=chamber,
        instance_path=instance_path,
        frame_index=frame_index,
        original_shape=original_shape,
        mask=mask,
        center_contour=contour,
    )


def on_la_assist_finished(
    self: Any,
    payload: object,
    *,
    ticket: AssistTicket,
    user_septal: tuple[float, float],
    user_lateral: tuple[float, float],
    user_apex: tuple[float, float],
    frame_index: int,
) -> None:
    """Handle LA inference result for manual contour assist (#552).

    ``OnnxWorker`` emits the mask ndarray directly (the legacy ``{'mask': ...}`` dict
    this handler used to expect made the whole assist path dead code — #609 recorded
    the contract mismatch and left it out of that slice). The single-use ticket
    admits exactly one terminal delivery of the newest request against an unchanged
    document/frame context; anything stale keeps the drawn contour untouched.
    """
    from echo_personal_tool.domain.services.la_segmentation_service import build_la_assist_contour

    if finish_assist_request(self, ticket) is not True:
        return

    mask = payload.get("mask") if isinstance(payload, dict) else payload
    contour = build_la_assist_contour(
        mask,
        user_septal=user_septal,
        user_lateral=user_lateral,
        user_apex=user_apex,
        frame_index=frame_index,
    )
    if contour is None:
        return  # Fallback: keep geometric ellipse
    logger.debug("[LA-ASSIST] assisted contour ready with %d points", len(contour.points))
    # Emit for viewer to pick up
    self.la_assist_contour_ready.emit(contour)
