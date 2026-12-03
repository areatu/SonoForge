"""Unit tests for calculator inputs and heart-rate sources (seam 124).

``application.controller.calculators`` evaluates the calculators over
study-wide inputs, prefers the DICOM ``HeartRate`` of the newest LVOT
clip over the cine estimate, and validates manual overrides at the
boundary (the BSA override is kept with the study record).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from echo_personal_tool.application.calculator_inputs import CalculatorInputStore
from echo_personal_tool.application.controller.calculators import (
    calculator_heart_rate,
    compute_calculations,
    instance_metadata,
    record_heart_rate_estimate,
    set_calculator_input,
)
from echo_personal_tool.application.study_measurement_session import (
    StudyMeasurementData,
    StudyMeasurementSessionStore,
)
from echo_personal_tool.domain.calculations.doppler_metrics import compute as compute_doppler
from echo_personal_tool.domain.calculators.models import SOURCE_DICOM, SOURCE_ESTIMATE
from echo_personal_tool.domain.models import InstanceMetadata, LinearMeasurement
from echo_personal_tool.domain.models.doppler import DopplerMeasurementDTO, DopplerTrace

pytestmark = pytest.mark.gui


def _instance(uid: str, *, heart_rate: float | None = None) -> InstanceMetadata:
    return InstanceMetadata(
        sop_instance_uid=uid,
        series_uid="1.2.3.4.6",
        modality="US",
        number_of_frames=10,
        pixel_spacing=(0.5, 0.5),
        frame_time_ms=33.3,
        series_description="Test",
        path=Path("test.dcm"),
        heart_rate_bpm=heart_rate,
    )


def _vti_trace(label: str, vti_cm: float, mid: str) -> DopplerTrace:
    peak = vti_cm / 0.15
    return DopplerTrace(label=label, points=((0.0, 0.0), (150.0, peak), (300.0, 0.0)), measurement_id=mid)


def _doppler(*traces: DopplerTrace) -> DopplerMeasurementDTO:
    return DopplerMeasurementDTO(peaks=(), intervals=(), traces=traces)


class _FakeController:
    """The collaborator surface the calculator seam touches."""

    def __init__(self) -> None:
        self._current_instance = _instance("plax")
        self._studies: list[object] = []
        self._study_switching = False
        self._measurement_session = StudyMeasurementSessionStore()
        self._calculator_inputs = CalculatorInputStore()
        self.recomputed = 0

    def _resolve_study_uid(self, instance=None) -> str:
        return "study-1"

    def _recompute_measurements(self) -> None:
        self.recomputed += 1

    def _calculator_heart_rate(self, session, study_uid):
        return calculator_heart_rate(self, session, study_uid)

    def _instance_metadata(self, sop_instance_uid):
        return instance_metadata(self, sop_instance_uid)


def _state(controller) -> SimpleNamespace:
    return SimpleNamespace(instance=controller._current_instance)


def test_an_empty_session_has_no_calculations() -> None:
    controller = _FakeController()

    assert compute_calculations(controller, None, StudyMeasurementData(), _state(controller)) is None


def test_the_continuity_equation_combines_clips_of_the_study() -> None:
    controller = _FakeController()
    session = StudyMeasurementData(
        linear_measurements=(
            LinearMeasurement(label="LVOTd", pixel_length=40.0, millimeter_length=20.0, sop_instance_uid="plax"),
        ),
        doppler_by_instance=(("a5c", _doppler(_vti_trace("LVOT VTI", 20.0, "l1"), _vti_trace("AV VTI", 100.0, "a1"))),),
    )

    calculations = compute_calculations(
        controller, compute_doppler(session.all_doppler_dto), session, _state(controller)
    )

    assert calculations is not None
    assert calculations.result("stroke_volume").output("sv").value == pytest.approx(62.8, abs=0.1)


def test_the_dicom_heart_rate_of_the_lvot_clip_wins() -> None:
    controller = _FakeController()
    controller._current_instance = _instance("a5c", heart_rate=70.0)
    session = StudyMeasurementData(
        doppler_by_instance=(("a5c", _doppler(_vti_trace("LVOT VTI", 20.0, "l1"))),),
    )

    candidate = calculator_heart_rate(controller, session, "study-1")

    assert candidate is not None
    assert candidate.source == SOURCE_DICOM
    assert candidate.bpm == pytest.approx(70.0)


def test_the_cine_estimate_is_the_fallback() -> None:
    controller = _FakeController()
    controller._calculator_inputs.set_hr_estimate("study-1", 60.0, "optical_flow")
    session = StudyMeasurementData()

    candidate = calculator_heart_rate(controller, session, "study-1")

    assert candidate is not None
    assert candidate.source == SOURCE_ESTIMATE


def test_instance_metadata_finds_the_current_and_study_clips() -> None:
    controller = _FakeController()
    other = _instance("a5c")
    controller._studies = [SimpleNamespace(series=[SimpleNamespace(instances=[other])])]

    assert instance_metadata(controller, "plax") is controller._current_instance
    assert instance_metadata(controller, "a5c") is other
    assert instance_metadata(controller, "missing") is None


def test_a_valid_override_is_stored_and_recomputed() -> None:
    controller = _FakeController()

    set_calculator_input(controller, "bsa", 1.9)

    assert controller._calculator_inputs.manual("study-1") == {"bsa": 1.9}
    assert controller.recomputed == 1


def test_an_unknown_input_is_rejected_without_recomputing() -> None:
    controller = _FakeController()

    set_calculator_input(controller, "no_such_input", 1.0)

    assert controller._calculator_inputs.manual("study-1") == {}
    assert controller.recomputed == 0


def test_the_heart_rate_estimate_ignores_non_positive_values() -> None:
    controller = _FakeController()

    record_heart_rate_estimate(controller, 0.0, "optical_flow")
    assert controller.recomputed == 0

    record_heart_rate_estimate(controller, 62.0, "optical_flow")
    assert controller._calculator_inputs.hr_estimate("study-1") is not None
    assert controller.recomputed == 1
