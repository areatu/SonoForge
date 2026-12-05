"""Unit tests for recomputing stored measurements (seam 100).

``application.controller.recompute_measurements.recompute_measurements``
rebuilds the measurement snapshot from the study session, filters
linear/vessel measurements to the current instance and publishes the
result with a single state emission.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.application.controller.recompute_measurements import recompute_measurements
from echo_personal_tool.application.study_measurement_session import (
    StudyMeasurementData,
    StudyMeasurementSessionStore,
)
from echo_personal_tool.domain.models import LinearMeasurement, MeasurementSnapshot

pytestmark = pytest.mark.gui


class _FakeController:
    """The collaborator surface ``recompute_measurements`` touches."""

    def __init__(self):
        self.instance = SimpleNamespace(sop_instance_uid="1.2.3.4.5", study_uid="study-1")
        self._measurement_session = StudyMeasurementSessionStore()
        self.builder_calls: list[dict] = []
        self.builder_result = MeasurementSnapshot()
        self.scheduled = 0

    def _resolve_study_uid(self, instance=None):
        return "study-1"

    def _current_doppler_dto(self, session):
        return None

    def _build_measurement_snapshot(self, **kwargs):
        self.builder_calls.append(kwargs)
        return self.builder_result

    def _schedule_study_projection_changed(self):
        self.scheduled += 1


def _state(controller):
    return SimpleNamespace(instance=controller.instance, current_frame_index=0)


def _linear(label, sop, mm):
    return LinearMeasurement(label=label, pixel_length=100.0, millimeter_length=mm, sop_instance_uid=sop)


def test_the_delegate_rebuilds_and_publishes_the_snapshot() -> None:
    controller = _FakeController()
    state_manager = SimpleNamespace(
        snapshot=_state(controller),
        set_measurement_snapshot=None,
        set_linear_measurements=None,
        emit_state=None,
    )
    published: list[object] = []
    state_manager.set_measurement_snapshot = lambda snapshot, *, emit: published.append(snapshot)
    linear_published: list[object] = []
    state_manager.set_linear_measurements = lambda linear, *, emit: linear_published.append(linear)
    emitted: list[bool] = []
    state_manager.emit_state = lambda: emitted.append(True)
    controller._state_manager = state_manager
    controller._measurement_session.restore(
        "study-1",
        StudyMeasurementData(
            linear_measurements=(
                _linear("LVEDD", "1.2.3.4.5", 50.0),
                _linear("AO", "other-clip", 30.0),
            ),
        ),
    )

    recompute_measurements(controller)

    call = controller.builder_calls[-1]
    assert [m.label for m in call["linear_measurements"]] == ["LVEDD"]  # current clip only
    assert call["session"] is controller._measurement_session.get("study-1")
    assert published == [controller.builder_result]
    assert [m.label for m in linear_published[-1]] == ["LVEDD"]
    assert emitted == [True]
    assert controller.scheduled == 1


def test_an_empty_session_publishes_a_quiet_snapshot() -> None:
    controller = _FakeController()
    state_manager = SimpleNamespace(
        snapshot=_state(controller),
        set_measurement_snapshot=lambda snapshot, *, emit: None,
        set_linear_measurements=lambda linear, *, emit: None,
        emit_state=lambda: None,
    )
    controller._state_manager = state_manager

    recompute_measurements(controller)

    call = controller.builder_calls[-1]
    assert call["linear_measurements"] == ()
    assert call["vessel_measurements"] == ()
    assert call["doppler_dto"] is None
