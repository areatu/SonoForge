"""Persist clip-scoped calipers and study vessel measurements (seam 128)."""

from __future__ import annotations

import dataclasses
import logging
from typing import Any

from echo_personal_tool.domain.models import LinearMeasurement, VesselMeasurement

logger = logging.getLogger("echo_personal_tool.application.app_controller")


def on_linear_measurements_changed(v: Any, measurements: object) -> None:
    if v._study_switching:
        return
    if not isinstance(measurements, list) or not all(
        isinstance(measurement, LinearMeasurement) for measurement in measurements
    ):
        raise TypeError("Expected a list of LinearMeasurement objects")

    instance = v._current_instance or v._state_manager.snapshot.instance
    instance_uid = instance.sop_instance_uid if instance is not None else ""
    tagged: list[LinearMeasurement] = []
    for measurement in measurements:
        if measurement.frame_index is None:
            measurement = dataclasses.replace(measurement, frame_index=v._state_manager.snapshot.current_frame_index)
        # Calipers are stored per clip; an untagged one belongs to the clip
        # that is open, otherwise it would be invisible after a switch.
        if instance_uid and measurement.sop_instance_uid != instance_uid:
            tagged.append(dataclasses.replace(measurement, sop_instance_uid=instance_uid))
        else:
            tagged.append(measurement)
    measurement_tuple = tuple(tagged)
    logger.debug(
        "on_linear_measurements_changed: %d measurements (instance=%s)",
        len(measurement_tuple),
        instance_uid,
    )
    v._state_manager.set_linear_measurements(measurement_tuple, emit=False)
    study_uid = v._resolve_study_uid()
    # Authoritative for this clip only: other clips of the study keep their
    # calipers, and calipers deleted here disappear from the study too.
    v._measurement_session.set_linear_measurements_for_instance(
        study_uid,
        instance_uid,
        measurement_tuple,
    )
    v._recompute_measurements()


def accept_vessel_measurement(v: Any, measurement: object) -> bool:
    if v._study_switching:
        return False
    if not isinstance(measurement, VesselMeasurement):
        raise TypeError("Expected a VesselMeasurement")
    study_uid = v._resolve_study_uid()
    v._measurement_session.merge_vessel_measurements(study_uid, (measurement,))
    v._recompute_measurements()
    return True
