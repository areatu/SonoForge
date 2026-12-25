"""Unit tests for building the measurement snapshot (seam 97).

``application.controller.measurement_snapshot.build_measurement_snapshot``
orchestrates the metric math: Simpson/Teichholz/chamber calculations,
the indexed panel (one BSA for the whole study), diastology and
per-family record statuses.  Spacing resolution, calculator inputs and
the record-status owners stay on the controller — a fake supplies
them, the domain calculators run for real.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from types import SimpleNamespace

import pytest

from echo_personal_tool.application.controller.measurement_snapshot import build_measurement_snapshot
from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.domain.models import DopplerMeasurementDTO
from echo_personal_tool.domain.services.mbs_lite_service import fit_contour_from_landmarks

pytestmark = pytest.mark.gui


@dataclass
class _FakeCalculatorInputs:
    manual_by_study: dict = field(default_factory=dict)

    def manual(self, study_uid):
        return dict(self.manual_by_study.get(study_uid, {}))


@dataclass
class _FakePersistence:
    sources: dict = field(default_factory=dict)


class _FakeController:
    """The collaborator surface ``build_measurement_snapshot`` touches."""

    def __init__(self):
        from echo_personal_tool.domain.models import InstanceMetadata

        self.instance = InstanceMetadata(
            sop_instance_uid="1.2.3.4.5",
            series_uid="1.2.3.4.6",
            modality="US",
            number_of_frames=1,
            pixel_spacing=(0.5, 0.5),
            frame_time_ms=40.0,
            series_description="Test",
            path=Path("test.dcm"),
        )
        self.measurement_persistence = _FakePersistence()
        self._calculator_inputs = _FakeCalculatorInputs()
        self.statuses: dict[str, object] = {}

    def _instance_metadata(self, sop_instance_uid):
        if sop_instance_uid == self.instance.sop_instance_uid:
            return self.instance
        return None

    def _resolve_study_uid(self, instance=None):
        return "study-1"

    def _resolve_pixel_spacing(self, state, manual_pixel_spacing):
        return (0.5, 0.5), True

    def _bsa_record_status(self, session, basis):
        return self.statuses.get("bsa")

    def _current_simpson_basis(self, session, pixel_spacing, lvef):
        return None

    def _simpson_record_status(self, session, basis):
        return self.statuses.get("simpson")

    def _current_doppler_basis(self, session):
        return None

    def _doppler_record_status(self, session, basis):
        return self.statuses.get("doppler")

    def _compute_calculations(self, doppler, session, state, *, indexed):
        return self.statuses.get("calculations")

    def _derived_record_status(self, session, calculations):
        return self.statuses.get("derived")


def _state(controller):
    return SimpleNamespace(instance=controller.instance, current_frame_index=0)


def _lv_contours():
    ed = fit_contour_from_landmarks(
        septal=(10.0, 40.0), lateral=(50.0, 40.0), apex=(30.0, 10.0), phase="ED", view="A4C"
    )
    es = fit_contour_from_landmarks(
        septal=(12.0, 40.0), lateral=(48.0, 40.0), apex=(30.0, 15.0), phase="ES", view="A4C"
    )
    return ed, es


def _linear(label, mm):
    from echo_personal_tool.domain.models import LinearMeasurement

    return LinearMeasurement(label=label, pixel_length=100.0, millimeter_length=mm, sop_instance_uid="1.2.3.4.5")


def test_an_empty_session_yields_a_quiet_snapshot() -> None:
    controller = _FakeController()
    snapshot = build_measurement_snapshot(
        controller,
        contours=(),
        linear_measurements=(),
        doppler_dto=None,
        state=_state(controller),
        session=StudyMeasurementData(),
    )
    assert snapshot.linear_measurements == ()
    assert snapshot.vessel_measurements == ()
    assert snapshot.lvef is None
    assert snapshot.teichholz is None
    assert snapshot.doppler is None
    assert snapshot.display_doppler is None
    assert snapshot.unreviewed_contours == 0


def test_the_builder_recomputes_lvef_and_teichholz() -> None:
    controller = _FakeController()
    ed, es = _lv_contours()
    session = StudyMeasurementData(
        contours=(ed, es),
        linear_measurements=(_linear("LVEDD", 50.0), _linear("LVESD", 40.0)),
    )

    snapshot = build_measurement_snapshot(
        controller,
        contours=(ed, es),
        linear_measurements=session.linear_measurements,
        doppler_dto=None,
        state=_state(controller),
        session=session,
    )
    assert snapshot.lvef is not None
    assert snapshot.lvef.a4c is not None
    assert snapshot.teichholz is not None
    assert snapshot.la_simpson is None  # no LA contours in the session
    assert [m.label for m in snapshot.linear_measurements] == ["LVEDD", "LVESD"]
    assert snapshot.spacing_calibrated is True


def test_the_record_statuses_are_piped_through() -> None:
    controller = _FakeController()
    bsa_status, simpson_status, doppler_status, derived_status = (object(), object(), object(), object())
    controller.statuses = {
        "bsa": bsa_status,
        "simpson": simpson_status,
        "doppler": doppler_status,
        "derived": derived_status,
    }

    snapshot = build_measurement_snapshot(
        controller,
        contours=(),
        linear_measurements=(),
        doppler_dto=DopplerMeasurementDTO(peaks=(), intervals=(), traces=()),
        state=_state(controller),
        session=StudyMeasurementData(),
    )
    assert snapshot.bsa_record_status is bsa_status
    assert snapshot.simpson_record_status is simpson_status
    assert snapshot.doppler_record_status is doppler_status
    assert snapshot.derived_record_status is derived_status


def test_the_indexed_panel_uses_the_session_anthropometrics() -> None:
    controller = _FakeController()

    snapshot = build_measurement_snapshot(
        controller,
        contours=(),
        linear_measurements=(),
        doppler_dto=None,
        state=_state(controller),
        session=StudyMeasurementData(height_cm=170.0, weight_kg=80.0),
    )
    assert snapshot.indexed is not None
    assert 1.0 < snapshot.indexed.bsa_m2 < 3.0  # Du Bois for 170 cm / 80 kg


def test_a_manual_bsa_wins_for_the_whole_study() -> None:
    controller = _FakeController()
    controller._calculator_inputs.manual_by_study["study-1"] = {"bsa": 1.55}

    snapshot = build_measurement_snapshot(
        controller,
        contours=(),
        linear_measurements=(),
        doppler_dto=None,
        state=_state(controller),
        session=StudyMeasurementData(height_cm=170.0, weight_kg=80.0),
    )
    assert snapshot.indexed is not None
    assert snapshot.indexed.bsa_m2 == pytest.approx(1.55)


# ── the on-image snapshot is scoped to the clip on screen (2026-12-25) ────


def _doppler_of_one_clip():
    from echo_personal_tool.domain.models import DopplerPeakMarker

    return DopplerMeasurementDTO(
        peaks=(DopplerPeakMarker(label="MR Vmax", time_ms=120.0, velocity_cm_s=421.4),),
        intervals=(),
        traces=(),
    )


def test_a_scoped_snapshot_marks_itself_and_keeps_the_study_wide_calculations() -> None:
    """The image shows one clip; the calculators still read the whole study."""
    controller = _FakeController()
    controller.statuses = {"calculations": "CALC"}
    study_dto = _doppler_of_one_clip()

    snapshot = build_measurement_snapshot(
        controller,
        contours=(),
        linear_measurements=(),
        doppler_dto=study_dto,
        display_doppler_dto=None,
        state=_state(controller),
        session=StudyMeasurementData(),
        doppler_scoped=True,
    )

    assert snapshot.doppler_scoped is True
    assert snapshot.display_doppler is None
    assert snapshot.doppler is not None  # study-wide, for the calculators
    assert snapshot.calculations == "CALC"


def test_an_unscoped_snapshot_is_not_marked() -> None:
    controller = _FakeController()

    snapshot = build_measurement_snapshot(
        controller,
        contours=(),
        linear_measurements=(),
        doppler_dto=_doppler_of_one_clip(),
        display_doppler_dto=None,
        state=_state(controller),
        session=StudyMeasurementData(),
    )

    assert snapshot.doppler_scoped is False


def test_a_scoped_snapshot_has_no_diastology_grade_from_another_clip() -> None:
    """The diastolic verdict belongs to the image whose Doppler produced it."""
    controller = _FakeController()

    scoped = build_measurement_snapshot(
        controller,
        contours=(),
        linear_measurements=(),
        doppler_dto=_doppler_of_one_clip(),
        display_doppler_dto=None,
        state=_state(controller),
        session=StudyMeasurementData(),
        doppler_scoped=True,
    )

    assert scoped.diastology_grade is None
