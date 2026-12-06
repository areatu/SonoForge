"""Restoring frame-local Doppler and vessel measurement state."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker


def restore_doppler_for_current_frame(self: Any) -> None:
    instance = self._controller.state_manager.snapshot.instance
    if instance is None:
        return
    frame_index = self._controller.state_manager.snapshot.current_frame_index
    calibration = self._controller.get_doppler_calibration_for_instance_frame(
        instance.sop_instance_uid,
        frame_index,
    )
    if calibration is None and instance.media_format == "dicom":
        calibration = self._controller.get_doppler_calibration_for_instance(instance.sop_instance_uid)
        if calibration is not None and instance.number_of_frames > 1:
            calibration = None
    dto = self._controller.get_doppler_dto_for_instance_frame(
        instance.sop_instance_uid,
        frame_index,
    )
    with QSignalBlocker(self._viewer):
        self._viewer.doppler.restore_state(calibration, dto)
    self._doppler_frame_context = (instance.sop_instance_uid, frame_index)
    restore_vessel_for_current_frame(self)


def restore_vessel_for_current_frame(self: Any) -> None:
    from echo_personal_tool.application.study_measurement_session import (
        vessel_measurements_for_instance,
    )

    instance = self._controller.state_manager.snapshot.instance
    if instance is None:
        return
    frame = self._controller.state_manager.snapshot.current_frame_index
    study_uid = self._controller._current_study_uid
    session = self._controller._measurement_session.get(study_uid) if study_uid else None
    if session is None:
        return
    measurements = vessel_measurements_for_instance(
        session.vessel_measurements,
        instance.sop_instance_uid,
    )
    for m in measurements:
        if m.frame_index == frame:
            self._viewer.doppler.show_vessel_measurement(m)
            break
