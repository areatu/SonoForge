"""Recomputing stored measurements for the current clip (extracted from AppController).

Resolves the study session, filters linear/vessel measurements to the
current instance, rebuilds the measurement snapshot and publishes it
without re-emitting intermediate state changes (``emit=False`` plus a
single ``emit_state``).
"""

from __future__ import annotations

import logging
from typing import Any

from echo_personal_tool.application.study_measurement_session import (
    linear_measurements_for_instance,
    vessel_measurements_for_instance,
)

logger = logging.getLogger(__name__)


def recompute_measurements(
    w: Any,
) -> None:
    state = w._state_manager.snapshot
    study_uid = w._resolve_study_uid()
    session = w._measurement_session.get(study_uid)
    display_doppler_dto = w._current_doppler_dto(session)
    study_dto = session.all_doppler_dto
    # Filter linear measurements to current instance only
    instance_uid = state.instance.sop_instance_uid if state.instance else ""
    instance_linear = linear_measurements_for_instance(
        session.linear_measurements,
        instance_uid,
    )
    instance_vessel = vessel_measurements_for_instance(
        session.vessel_measurements,
        instance_uid,
    )
    logger.debug(
        "_recompute: uid=%s session_total=%d filtered=%d",
        instance_uid,
        len(session.linear_measurements),
        len(instance_linear),
    )
    snapshot = w._build_measurement_snapshot(
        contours=session.contours,
        linear_measurements=instance_linear,
        doppler_dto=study_dto,
        display_doppler_dto=display_doppler_dto,
        state=state,
        session=session,
        vessel_measurements=instance_vessel,
    )
    w._state_manager.set_measurement_snapshot(snapshot, emit=False)
    w._state_manager.set_linear_measurements(instance_linear, emit=False)
    w._state_manager.emit_state()
    w._schedule_study_projection_changed()
