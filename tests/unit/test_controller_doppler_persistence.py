"""Unit tests for persisting Doppler markers (seam 121).

``application.controller.doppler_persistence`` stores per-frame Doppler
markers, merges them study-wide, serves the display DTO for the current
clip and formats the status summary.  Empty DTOs never overwrite stored
markers; a study switch silences the marker slot.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.application.controller.doppler_persistence import (
    current_doppler_dto,
    format_doppler_summary,
    get_doppler_dto_for_instance,
    get_doppler_dto_for_instance_frame,
    on_doppler_markers_changed,
    save_current_instance_doppler,
    save_doppler_for_frame,
)
from echo_personal_tool.application.study_measurement_session import StudyMeasurementSessionStore
from echo_personal_tool.domain.models.doppler import (
    DopplerIntervalMarker,
    DopplerMeasurementDTO,
    DopplerPeakMarker,
    DopplerTrace,
)

pytestmark = pytest.mark.gui


def _dto() -> DopplerMeasurementDTO:
    return DopplerMeasurementDTO(
        peaks=(DopplerPeakMarker(label="E", time_ms=100.0, velocity_cm_s=120.0),),
        intervals=(DopplerIntervalMarker(label="IVRT", start_time_ms=0.0, end_time_ms=80.0),),
        traces=(DopplerTrace(label="flow", points=((1.0, 2.0),)),),
    )


class _FakeSignal:
    def __init__(self) -> None:
        self.emitted: list[object] = []

    def emit(self, value: object) -> None:
        self.emitted.append(value)


class _FakeController:
    """The collaborator surface the Doppler seam touches."""

    def __init__(self) -> None:
        self.instance = SimpleNamespace(sop_instance_uid="1.2.3.4.5")
        self._current_instance = self.instance
        self._study_switching = False
        self._measurement_session = StudyMeasurementSessionStore()
        self.status_message = _FakeSignal()
        self.recomputed = 0
        self.doppler_updates: list[object] = []

    def _resolve_study_uid(self, instance=None) -> str:
        return "study-1"

    def _recompute_measurements(self) -> None:
        self.recomputed += 1

    def _format_doppler_summary(self, dto) -> str:
        return format_doppler_summary(dto)


def _state(controller) -> SimpleNamespace:
    return SimpleNamespace(instance=controller.instance, current_frame_index=3)


def _with_state_manager(controller) -> None:
    controller._state_manager = SimpleNamespace(
        snapshot=_state(controller),
        set_doppler_measurement=lambda dto, *, emit: controller.doppler_updates.append(dto),
    )


def test_the_summary_counts_peaks_intervals_and_traces() -> None:
    assert format_doppler_summary(_dto()) == "Doppler: 1 peak, 1 interval, 1 trace"
    empty = DopplerMeasurementDTO(peaks=(), intervals=(), traces=())
    assert format_doppler_summary(empty) == "Doppler: 0 peaks, 0 intervals, 0 traces"


def test_markers_are_stored_for_the_current_frame_and_recomputed() -> None:
    controller = _FakeController()
    _with_state_manager(controller)

    on_doppler_markers_changed(controller, _dto())

    stored = get_doppler_dto_for_instance_frame(controller, "1.2.3.4.5", 3)
    assert stored is not None and [peak.label for peak in stored.peaks] == ["E"]
    assert controller.recomputed == 1
    assert controller.status_message.emitted == ["Doppler: 1 peak, 1 interval, 1 trace"]


def test_markers_reject_a_wrong_type_and_stay_silent_while_switching() -> None:
    controller = _FakeController()
    _with_state_manager(controller)
    with pytest.raises(TypeError):
        on_doppler_markers_changed(controller, object())

    controller._study_switching = True
    on_doppler_markers_changed(controller, _dto())
    assert controller.recomputed == 0
    assert controller.doppler_updates == []


def test_an_empty_dto_never_overwrites_stored_markers() -> None:
    controller = _FakeController()
    save_doppler_for_frame(controller, "1.2.3.4.5", 0, _dto())
    save_doppler_for_frame(controller, "1.2.3.4.5", 0, DopplerMeasurementDTO(peaks=(), intervals=(), traces=()))
    stored = get_doppler_dto_for_instance_frame(controller, "1.2.3.4.5", 0)
    assert stored is not None and [peak.label for peak in stored.peaks] == ["E"]
    assert controller.recomputed == 1


def test_the_current_instance_dto_is_merged_and_served() -> None:
    controller = _FakeController()
    controller._current_instance = controller.instance

    save_current_instance_doppler(controller, _dto())

    stored = get_doppler_dto_for_instance(controller, "1.2.3.4.5")
    assert stored is not None and [peak.label for peak in stored.peaks] == ["E"]
    assert controller.recomputed == 1


def test_without_a_clip_the_session_dto_is_the_display_dto() -> None:
    controller = _FakeController()
    controller._current_instance = None
    _with_state_manager(controller)
    controller._state_manager.snapshot = SimpleNamespace(instance=None, current_frame_index=0)
    session = controller._measurement_session.get("study-1")

    assert current_doppler_dto(controller, session) is session.doppler_measurement
