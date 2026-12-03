"""Persisting Doppler markers and DTO lookups (extracted from AppController).

The viewer reports Doppler markers for the frame it shows: they are
stored per instance/frame, merged study-wide and the metrics are
recomputed.  Empty DTOs never overwrite stored markers.  The display
DTO for the current clip prefers the per-frame markers and falls back
to the instance-wide DTO (or the session DTO when there is no clip).
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.domain.models.doppler import DopplerMeasurementDTO


def format_doppler_summary(dto: DopplerMeasurementDTO) -> str:
    peaks = len(dto.peaks)
    intervals = len(dto.intervals)
    traces = len(dto.traces)
    return (
        "Doppler: "
        f"{peaks} peak{'s' if peaks != 1 else ''}, "
        f"{intervals} interval{'s' if intervals != 1 else ''}, "
        f"{traces} trace{'s' if traces != 1 else ''}"
    )


def on_doppler_markers_changed(w: Any, dto: object) -> None:
    if w._study_switching:
        return
    if not isinstance(dto, DopplerMeasurementDTO):
        raise TypeError("Expected DopplerMeasurementDTO")

    w._state_manager.set_doppler_measurement(dto, emit=False)
    instance = w._current_instance or w._state_manager.snapshot.instance
    if instance is not None:
        study_uid = w._resolve_study_uid()
        frame_index = w._state_manager.snapshot.current_frame_index
        w._measurement_session.set_doppler_for_instance_frame(
            study_uid,
            instance.sop_instance_uid,
            frame_index,
            dto,
        )
    w._recompute_measurements()
    w.status_message.emit(w._format_doppler_summary(dto))


def save_doppler_for_frame(
    w: Any,
    instance_uid: str,
    frame_index: int,
    dto: DopplerMeasurementDTO,
) -> None:
    if not dto.peaks and not dto.intervals and not dto.traces:
        return
    study_uid = w._resolve_study_uid()
    w._measurement_session.merge_doppler_for_instance_frame(
        study_uid,
        instance_uid,
        frame_index,
        dto,
    )
    w._recompute_measurements()


def get_doppler_dto_for_instance_frame(
    w: Any,
    instance_uid: str,
    frame_index: int,
) -> DopplerMeasurementDTO | None:
    study_uid = w._resolve_study_uid()
    result: DopplerMeasurementDTO | None = w._measurement_session.get_doppler_for_instance_frame(
        study_uid,
        instance_uid,
        frame_index,
    )
    return result


def save_current_instance_doppler(w: Any, dto: DopplerMeasurementDTO) -> None:
    """Persist Doppler markers for the active instance before switching clips."""
    if w._current_instance is None:
        return
    if not dto.peaks and not dto.intervals and not dto.traces:
        return
    study_uid = w._resolve_study_uid()
    w._measurement_session.merge_doppler_for_instance(
        study_uid,
        w._current_instance.sop_instance_uid,
        dto,
    )
    w._recompute_measurements()


def get_doppler_dto_for_instance(w: Any, instance_uid: str) -> DopplerMeasurementDTO | None:
    study_uid = w._resolve_study_uid()
    result: DopplerMeasurementDTO | None = w._measurement_session.get_doppler_for_instance(study_uid, instance_uid)
    return result


def current_doppler_dto(w: Any, session: StudyMeasurementData) -> DopplerMeasurementDTO | None:
    instance = w._current_instance or w._state_manager.snapshot.instance
    if instance is None:
        return session.doppler_measurement
    frame_index = w._state_manager.snapshot.current_frame_index
    result: DopplerMeasurementDTO | None = w._measurement_session.get_doppler_for_instance_frame(
        w._resolve_study_uid(instance),
        instance.sop_instance_uid,
        frame_index,
    )
    return result
