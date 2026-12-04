"""LV segmentation outcomes and contour review (seam 138)."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import numpy as np

from echo_personal_tool.application import training_archive_runtime
from echo_personal_tool.application.controller.segment_roi import (
    open_arc_from_cleaned_mask as roi_open_arc_from_cleaned_mask,
)
from echo_personal_tool.domain.calculations.lvef_simpson import _contour_arc_span_px, explain_lv_auto_reject_reason
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.services.contour_geometry import apex_point
from echo_personal_tool.domain.services.segmentation_service import (
    closed_polygon_to_open_arc,
    exclude_papillary_concavities,
    mask_to_contour,
    papillary_mask_cleanup,
    smooth_contour,
)
from echo_personal_tool.infrastructure.i18n import tr
from echo_personal_tool.keyboard_shortcuts import shortcut_label


def accept_ai_contour_review(self: Any, view: str, phase: str) -> bool:
    target_view = view.upper()
    target_phase = phase.upper()
    updated_contours: list[Contour] = []
    found = False
    for contour in self._state_manager.snapshot.contours:
        if (
            contour.source == "ai"
            and contour.review_pending
            and contour.view.upper() == target_view
            and contour.phase.upper() == target_phase
        ):
            updated_contours.append(dataclasses.replace(contour, review_pending=False))
            found = True
        else:
            updated_contours.append(contour)
    if not found:
        return False
    self._clear_fusion_state()
    self.on_contours_changed(updated_contours)
    training_archive_runtime.confirm_archive(self)
    self.status_message.emit(tr("app.contour_accepted", target_view=target_view, target_phase=target_phase))
    return True


def gold_contour_matches(
    contour: Contour,
    *,
    chamber: str,
    phase: str,
    frame_index: int,
    view: str = "A4C",
) -> bool:
    if contour.chamber != chamber or contour.view != view or contour.phase != phase:
        return False
    if contour.review_pending:
        return False
    if contour.frame_index is not None and contour.frame_index != frame_index:
        return False
    return True


def on_auto_segment_finished(
    self: Any,
    phase: str,
    view: str,
    chamber: str,
    instance_path: Path | None,
    frame_index: int,
    original_shape: tuple[int, int],
    mask: object,
) -> None:
    self._segment_in_progress = False
    if not self._auto_segment_context_matches(instance_path, frame_index):
        return
    if not isinstance(mask, np.ndarray):
        return

    cleaned_mask = papillary_mask_cleanup(mask, phase=phase)
    if int(np.count_nonzero(cleaned_mask)) < 80:
        self.status_message.emit(tr("app.segmentation_mask_too_small"))
        return

    is_cine = self._current_instance is not None and self._current_instance.media_format != "dicom"

    try:
        open_points, annulus, apex = self._open_arc_from_cleaned_mask(
            cleaned_mask,
            original_shape=original_shape,
            view=view,
        )
    except ValueError:
        closed_points = smooth_contour(
            mask_to_contour(cleaned_mask, original_shape),
            num_nodes=32,
        )
        if not closed_points:
            self.status_message.emit(tr("app.segmentation_no_contour"))
            return
        try:
            open_points, annulus = closed_polygon_to_open_arc(closed_points, view_hint=view)
        except ValueError:
            self.status_message.emit(tr("app.segmentation_open_arc_fail"))
            return
        apex = apex_point(open_points, annulus)

    refined_points = exclude_papillary_concavities(open_points, annulus, apex, phase=phase)

    should_refine = (
        self._should_auto_refine_after_segment("a2c_inference")
        if view.upper() == "A2C"
        else self._should_auto_refine_after_segment()
    )
    if self._current_frame_pixels is not None and should_refine:
        from echo_personal_tool.domain.services.mbs_lite_service import refine_open_arc_contour

        instance_uid = self._current_instance.sop_instance_uid if self._current_instance is not None else None
        draft = Contour(
            phase=phase,
            view=view,
            chamber=chamber,
            mitral_annulus=annulus,
            apex_landmark=apex,
            points=refined_points,
            source="ai",
            num_nodes=len(refined_points),
            frame_index=frame_index,
            sop_instance_uid=instance_uid,
        )
        refined, _ = refine_open_arc_contour(self._current_frame_pixels, draft, cine=is_cine)
        refined_points = list(refined.points)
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
        points=refined_points,
        source="ai",
        num_nodes=len(refined_points),
        frame_index=frame_index,
        sop_instance_uid=instance_uid,
        review_pending=True,
        refine_step=0,
        refine_locked_indices=(),
    )
    pixel_spacing, _ = self._resolve_pixel_spacing(self._state_manager.snapshot)
    reject_reason = explain_lv_auto_reject_reason(contour, pixel_spacing)
    if reject_reason is not None:
        mask_px = int(np.count_nonzero(cleaned_mask))
        arc_px = _contour_arc_span_px(contour)
        self.status_message.emit(tr("app.segmentation_reject", reason=reject_reason, mask=mask_px, arc=arc_px))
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


def on_auto_segment_failed(
    self: Any,
    instance_path: Path | None,
    frame_index: int,
    _code: str,
) -> None:
    # OnnxWorker emits only a static failure code; its boundary log carries
    # the allowlisted operation/category, not the exception message.
    self._segment_in_progress = False
    if not self._auto_segment_context_matches(instance_path, frame_index):
        return
    self.status_message.emit(tr("app.segmentation_unavailable"))


def open_arc_from_cleaned_mask(
    self: Any,
    cleaned_mask: np.ndarray,
    *,
    original_shape: tuple[int, int],
    view: str,
) -> tuple[
    list[tuple[float, float]],
    tuple[tuple[float, float], tuple[float, float]],
    tuple[float, float],
]:
    return roi_open_arc_from_cleaned_mask(cleaned_mask, original_shape=original_shape, view=view)
