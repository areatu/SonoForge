"""Fan-out of one confirmed contour to the optional Auto-view and Gold sinks.

One UX entry point (the training-archive prompt after an explicit contour
confirmation), three physically separate sinks with different privacy postures:

* **Training archive** — local SQLite with raw pixels; owned by
  :mod:`echo_personal_tool.application.training_archive` (unchanged here).
* **Auto-view** — :mod:`echo_personal_tool.application.auto_view_sink`, a
  view-recognition manifest in its own folder. Clip grain: the three sinks
  cross-reference by DICOM UID, never by the frame-grain archive ``sample_id``.
* **Gold** — delegated to :meth:`AppController.save_gold_annotation`, which
  keeps its own gate (``gold_annotation_enabled`` + gold dataset path) and its
  own validation; nothing in the gold store is changed.

Captured material is frozen at confirm time, so answering the prompt after the
user has moved on can never label a different clip.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.domain.models.metadata import InstanceMetadata
from echo_personal_tool.domain.models.training_archive import ArchiveDecision
from echo_personal_tool.domain.models.view_recognition import (
    UNKNOWN_VIEW,
    ViewDecision,
    canonicalize_view,
)
from echo_personal_tool.domain.models.viewer_state import ViewerState

_LOG = logging.getLogger(__name__)

ManualViewLookup = Callable[[str, str], ViewDecision | None]


@dataclass(frozen=True)
class ConfirmedMaterial:
    """Pixel-free identity of the clip/frame the user has just confirmed."""

    study_uid: str
    series_uid: str
    sop_instance_uid: str
    instance_path: Path | None
    media_format: str
    frame_index: int
    view: str
    view_is_manual: bool

    @property
    def clip_uid(self) -> str:
        """Same identity rule as the view-recognition coordinator."""
        if self.sop_instance_uid:
            return self.sop_instance_uid
        if self.instance_path is not None:
            return str(self.instance_path)
        return self.series_uid

    @property
    def auto_view_ready(self) -> bool:
        return self.instance_path is not None and self.view not in ("", UNKNOWN_VIEW)


def _contour_view(contours: tuple[Contour, ...], frame_index: int) -> str:
    """The single view of confirmed contours on the frame, or ``UNKNOWN``."""
    views = {
        canonicalize_view(c.view)
        for c in contours
        if not c.review_pending and (c.frame_index is None or c.frame_index == frame_index)
    }
    views.discard(UNKNOWN_VIEW)
    return views.pop() if len(views) == 1 else UNKNOWN_VIEW


def build_material(
    state: ViewerState,
    study_uid: str,
    manual_view: ManualViewLookup | None = None,
) -> ConfirmedMaterial | None:
    """Freeze what was confirmed; a persisted manual view decision wins."""
    instance = state.instance
    if instance is None:
        return None
    material = ConfirmedMaterial(
        study_uid=study_uid,
        series_uid=instance.series_uid or "",
        sop_instance_uid=instance.sop_instance_uid or "",
        instance_path=Path(instance.path) if instance.path is not None else None,
        media_format=instance.media_format or "",
        frame_index=state.current_frame_index,
        view=_contour_view(state.contours, state.current_frame_index),
        view_is_manual=False,
    )
    if manual_view is not None:
        decision = None
        try:
            # Clip key first (coordinator), then the legacy series key.
            decision = manual_view(study_uid, material.clip_uid) or manual_view(study_uid, material.series_uid)
        except (OSError, ValueError, KeyError, TypeError):  # optional sink must never break confirmation
            _LOG.warning("Manual view lookup failed; falling back to contour view")
        if decision is not None:
            view = canonicalize_view(decision.view)
            if view != UNKNOWN_VIEW:
                material = replace(material, view=view, view_is_manual=True)
    return material


def material_for_receipt(material: ConfirmedMaterial | None, decision: ArchiveDecision) -> ConfirmedMaterial | None:
    """Offer the saved contour's actual view, not a stale series/frame label."""
    if material is None or material.frame_index != decision.frame_index:
        return None
    view = canonicalize_view(decision.view)
    if view == UNKNOWN_VIEW:
        return replace(material, view=UNKNOWN_VIEW, view_is_manual=False)
    return replace(material, view=view, view_is_manual=material.view_is_manual and material.view == view)


def material_from_instance(
    instance: InstanceMetadata, study_uid: str, view: str, *, frame_index: int = 0
) -> ConfirmedMaterial:
    """Material for a whole-clip confirmation (view badge), not a contour frame."""
    return ConfirmedMaterial(
        study_uid=study_uid,
        series_uid=instance.series_uid or "",
        sop_instance_uid=instance.sop_instance_uid or "",
        instance_path=Path(instance.path) if instance.path is not None else None,
        media_format=instance.media_format or "",
        frame_index=frame_index,
        view=canonicalize_view(view),
        view_is_manual=True,
    )


__all__ = [
    "ConfirmedMaterial",
    "ManualViewLookup",
    "build_material",
    "material_from_instance",
]
