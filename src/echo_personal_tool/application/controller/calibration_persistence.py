"""Persisting Doppler/M-mode calibration (extracted from AppController).

Doppler velocity calibration is stored instance-wide and per frame;
M-mode time calibration notifies the frame cache so decoded frames
are retimed.  Wrong-typed slot payloads raise ``TypeError`` (the Qt
slots validate before calling), and calibration changes never trigger
a metric recompute on their own.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.domain.models.doppler_roi import DopplerCalibrationState
from echo_personal_tool.domain.models.frame_panels import MmodeCalibrationState
from echo_personal_tool.infrastructure.i18n import tr


def save_current_doppler_calibration(
    w: Any,
    calibration: DopplerCalibrationState | None,
) -> None:
    if w._current_instance is None or calibration is None:
        return
    study_uid = w._resolve_study_uid()
    w._measurement_session.set_doppler_calibration(
        study_uid,
        w._current_instance.sop_instance_uid,
        calibration,
    )


def on_doppler_calibration_changed(w: Any, calibration: object) -> None:
    if not isinstance(calibration, DopplerCalibrationState):
        raise TypeError("Expected DopplerCalibrationState")
    if w._current_instance is None:
        return
    study_uid = w._resolve_study_uid()
    frame_index = w._state_manager.snapshot.current_frame_index
    w._measurement_session.set_doppler_calibration(
        study_uid,
        w._current_instance.sop_instance_uid,
        calibration,
    )
    w._measurement_session.set_doppler_calibration_for_frame(
        study_uid,
        w._current_instance.sop_instance_uid,
        frame_index,
        calibration,
    )


def save_doppler_calibration_for_frame(
    w: Any,
    instance_uid: str,
    frame_index: int,
    calibration: DopplerCalibrationState | None,
) -> None:
    study_uid = w._resolve_study_uid()
    w._measurement_session.set_doppler_calibration_for_frame(
        study_uid,
        instance_uid,
        frame_index,
        calibration,
    )


def get_doppler_calibration_for_instance_frame(
    w: Any,
    instance_uid: str,
    frame_index: int,
) -> DopplerCalibrationState | None:
    study_uid = w._resolve_study_uid()
    result: DopplerCalibrationState | None = w._measurement_session.get_doppler_calibration_for_frame(
        study_uid,
        instance_uid,
        frame_index,
    )
    return result


def on_mmode_time_calibration(w: Any, time_per_pixel_ms: object) -> None:
    """Handle M-mode time calibration updates (P1.2 #547)."""
    if not isinstance(time_per_pixel_ms, (int, float)):
        raise TypeError("Expected numeric time_per_pixel_ms")
    study_uid = w._resolve_study_uid()
    instance = w._current_instance or w._state_manager.snapshot.instance
    if instance is not None:
        w._measurement_session.set_instance_mmode_time(study_uid, instance.sop_instance_uid, float(time_per_pixel_ms))
        w._frame_cache.notify_time_calibration(instance.sop_instance_uid, float(time_per_pixel_ms))
    w.status_message.emit(tr("status.mmode_time", time=float(time_per_pixel_ms)))


def on_mmode_calibration_changed(w: Any, calibration: object) -> None:
    """Handle M-mode calibration state changes (P1.2 #547)."""
    if not isinstance(calibration, MmodeCalibrationState):
        raise TypeError("Expected MmodeCalibrationState")
    if w._current_instance is None:
        return
    study_uid = w._resolve_study_uid()
    w._measurement_session.set_mmode_calibration(
        study_uid,
        w._current_instance.sop_instance_uid,
        calibration,
    )
    w._frame_cache.notify_calibration_change(w._current_instance.sop_instance_uid, calibration)


def get_mmode_calibration_for_instance(w: Any, instance_uid: str) -> MmodeCalibrationState | None:
    """Retrieve M-mode calibration state for a specific instance (P1.2 #547)."""
    study_uid = w._resolve_study_uid()
    result: MmodeCalibrationState | None = w._measurement_session.get_mmode_calibration(study_uid, instance_uid)
    return result


def get_doppler_calibration_for_instance(w: Any, instance_uid: str) -> DopplerCalibrationState | None:
    study_uid = w._resolve_study_uid()
    result: DopplerCalibrationState | None = w._measurement_session.get_doppler_calibration(study_uid, instance_uid)
    return result
