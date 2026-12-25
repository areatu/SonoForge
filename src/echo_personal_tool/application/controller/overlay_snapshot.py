"""Building the on-image overlay snapshot (extracted from AppController).

Recomputes metrics for the on-image overlay of the clip/frame on screen:
resolves the study, picks the Doppler DTO of *this* clip and frame (with
the clip-wide record only for a single-frame clip), filters contours and
linear/vessel measurements to the current instance and delegates the
metric math to the measurement-snapshot builder.  Volumes from three
dimensions are derived study-wide: one organ may be measured on several
clips, but a volume is only shown on a clip that contributed a caliper.
Instanceless states produce no snapshot.

The image never repeats a measurement made somewhere else: a result of a
previous clip (or of another frame of this clip) belongs to that image,
not to this one (2026-12-25 — a thyroid frame of the same study still
showed the mitral-regurgitation values of a cardiac clip).
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any

from echo_personal_tool.application.study_measurement_session import (
    linear_measurements_for_instance,
    vessel_measurements_for_instance,
)
from echo_personal_tool.domain.models.doppler import DopplerMeasurementDTO
from echo_personal_tool.domain.models.measurements import MeasurementSnapshot
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.domain.services.organ_volumes import derived_volumes_of_clip

logger = logging.getLogger(__name__)


def doppler_of_shown_frame(
    w: Any,
    study_uid: str,
    instance: Any,
    frame_index: int,
) -> DopplerMeasurementDTO | None:
    """Doppler markers of the clip/frame on screen — and of nothing else.

    Markers are stored per (clip, frame), so the frame record is the answer
    whenever it exists.  The clip-wide record (kept for legacy data and for
    the copy saved when a clip is left) is accepted only for a clip of a
    single frame, where «this clip» and «this frame» are the same image.
    """
    instance_uid = instance.sop_instance_uid
    dto: DopplerMeasurementDTO | None = w._measurement_session.get_doppler_for_instance_frame(
        study_uid,
        instance_uid,
        frame_index,
    )
    single_frame = (getattr(instance, "number_of_frames", 1) or 1) <= 1
    if dto is None and single_frame:
        dto = w._measurement_session.get_doppler_for_instance(study_uid, instance_uid)
    return dto


def compute_overlay_snapshot(w: Any, state: ViewerState) -> MeasurementSnapshot | None:
    """Recompute the results of the clip/frame on screen (for on-image overlay)."""
    instance = state.instance
    if instance is None:
        return None
    study_uid = w._resolve_study_uid(instance)
    session = w._measurement_session.get(study_uid)
    logger.debug(
        "compute_overlay: uid=%s session_linear=%d",
        instance.sop_instance_uid,
        len(session.linear_measurements),
    )
    frame_index = state.current_frame_index
    display_dto = doppler_of_shown_frame(w, study_uid, instance, frame_index)
    study_dto = session.all_doppler_dto
    # Filter contours to current instance so volumes use the correct pixel spacing.
    # Fall back to study-wide contours when the current instance has none.
    instance_uid = instance.sop_instance_uid
    instance_contours = tuple(c for c in session.contours if c.sop_instance_uid == instance_uid)
    contours = instance_contours
    instance_linear = linear_measurements_for_instance(
        session.linear_measurements,
        instance_uid,
    )
    instance_vessel = vessel_measurements_for_instance(
        session.vessel_measurements,
        instance_uid,
    )
    logger.debug(
        "compute_overlay: filtered=%d",
        len(instance_linear),
    )
    snapshot: MeasurementSnapshot | None = w._build_measurement_snapshot(
        contours=contours,
        linear_measurements=instance_linear,
        doppler_dto=study_dto,
        display_doppler_dto=display_dto,
        state=state,
        session=session,
        vessel_measurements=instance_vessel,
        doppler_scoped=True,
    )
    volumes = derived_volumes_of_clip(session.linear_measurements, instance_uid)
    if snapshot is None or not volumes:
        return snapshot
    return replace(snapshot, derived_volumes=volumes)
