"""Building the on-image overlay snapshot (extracted from AppController).

Recomputes metrics from study-wide measurements for the on-image
overlay: resolves the study, picks the Doppler DTO to display
(instance → per-frame → single-frame fallback), filters contours and
linear/vessel measurements to the current instance and delegates the
metric math to the measurement-snapshot builder.  Volumes from three
dimensions are derived study-wide: one organ may be measured on several
clips.  Instanceless states produce no snapshot.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import Any

from echo_personal_tool.application.study_measurement_session import (
    linear_measurements_for_instance,
    vessel_measurements_for_instance,
)
from echo_personal_tool.domain.models.measurements import MeasurementSnapshot
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.domain.services.organ_volumes import derived_volumes_of_clip

logger = logging.getLogger(__name__)


def compute_overlay_snapshot(w: Any, state: ViewerState) -> MeasurementSnapshot | None:
    """Recompute metrics from study-wide measurements (for on-image overlay)."""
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
    display_dto = w._measurement_session.get_doppler_for_instance(
        study_uid,
        instance.sop_instance_uid,
    )
    if display_dto is None:
        display_dto = w._measurement_session.get_doppler_for_instance_frame(
            study_uid,
            instance.sop_instance_uid,
            frame_index,
        )
    if display_dto is None and instance.number_of_frames <= 1:
        display_dto = w._measurement_session.get_doppler_for_instance(
            study_uid,
            instance.sop_instance_uid,
        )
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
    )
    volumes = derived_volumes_of_clip(session.linear_measurements, instance_uid)
    if snapshot is None or not volumes:
        return snapshot
    return replace(snapshot, derived_volumes=volumes)
