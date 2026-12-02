"""Unit tests for building the measurement snapshot (seam 97).

``application.controller.measurement_snapshot.build_measurement_snapshot``
orchestrates the metric math: Simpson/Teichholz/chamber calculations,
the indexed panel (one manual BSA for the whole study) and per-family
record statuses.  ``AppController._build_measurement_snapshot`` is a
thin delegate; the extraction must not change what callers get back.
"""

from __future__ import annotations

import pytest

from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.domain.models import DopplerMeasurementDTO
from echo_personal_tool.domain.services.mbs_lite_service import fit_contour_from_landmarks

pytestmark = pytest.mark.gui


def _sample_instance(dicom_path):
    from echo_personal_tool.domain.models import InstanceMetadata

    return InstanceMetadata(
        sop_instance_uid="1.2.3.4.5",
        series_uid="1.2.3.4.6",
        modality="US",
        number_of_frames=4,
        pixel_spacing=(0.5, 0.5),
        frame_time_ms=40.0,
        series_description="Test",
        path=dicom_path,
    )


def _make_controller(synthetic_dicom_path) -> AppController:
    controller = AppController()
    controller.state_manager.set_instance(_sample_instance(synthetic_dicom_path), total_frames=4, frame_time_ms=40.0)
    return controller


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


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_an_empty_session_yields_a_quiet_snapshot(synthetic_dicom_path) -> None:
    controller = _make_controller(synthetic_dicom_path)
    snapshot = controller._build_measurement_snapshot(
        contours=(),
        linear_measurements=(),
        doppler_dto=None,
        state=controller.state_manager.snapshot,
        session=StudyMeasurementData(),
    )
    assert snapshot.linear_measurements == ()
    assert snapshot.vessel_measurements == ()
    assert snapshot.lvef is None
    assert snapshot.teichholz is None
    assert snapshot.doppler is None
    assert snapshot.display_doppler is None
    assert snapshot.indexed is None
    assert snapshot.unreviewed_contours == 0
    assert snapshot.bsa_record_status is None


def test_the_delegate_routes_to_the_extracted_builder(monkeypatch, synthetic_dicom_path) -> None:
    import echo_personal_tool.application.app_controller as app_module

    controller = _make_controller(synthetic_dicom_path)
    sentinel = object()
    calls: list[object] = []

    def recorder(w, **kwargs):
        calls.append(w)
        return sentinel

    # import-by-value: the delegate calls the binding in the receiver module
    monkeypatch.setattr(app_module, "build_measurement_snapshot", recorder)

    result = controller._build_measurement_snapshot(
        contours=(),
        linear_measurements=(),
        doppler_dto=DopplerMeasurementDTO(peaks=(), intervals=(), traces=()),
        state=controller.state_manager.snapshot,
        session=StudyMeasurementData(),
    )
    assert result is sentinel
    assert calls == [controller]


def test_the_builder_recomputes_lvef_and_teichholz(synthetic_dicom_path) -> None:
    controller = _make_controller(synthetic_dicom_path)
    ed, es = _lv_contours()
    study_uid = controller._resolve_study_uid()
    controller._measurement_session.restore(
        study_uid,
        StudyMeasurementData(
            contours=(ed, es),
            linear_measurements=(_linear("LVEDD", 50.0), _linear("LVESD", 40.0)),
        ),
    )

    snapshot = controller._build_measurement_snapshot(
        contours=(ed, es),
        linear_measurements=(_linear("LVEDD", 50.0), _linear("LVESD", 40.0)),
        doppler_dto=None,
        state=controller.state_manager.snapshot,
        session=controller._measurement_session.get(study_uid),
    )
    assert snapshot.lvef is not None
    assert snapshot.lvef.a4c is not None
    assert snapshot.teichholz is not None
    assert snapshot.la_simpson is None  # no LA contours in the session
    assert [m.label for m in snapshot.linear_measurements] == ["LVEDD", "LVESD"]


def test_a_manual_bsa_wins_for_the_indexed_panel(synthetic_dicom_path) -> None:
    controller = _make_controller(synthetic_dicom_path)
    study_uid = controller._resolve_study_uid()
    controller._measurement_session.restore(
        study_uid,
        StudyMeasurementData(height_cm=170.0, weight_kg=80.0),
    )
    controller.set_calculator_input("bsa", 1.55)

    snapshot = controller._build_measurement_snapshot(
        contours=(),
        linear_measurements=(),
        doppler_dto=None,
        state=controller.state_manager.snapshot,
        session=controller._measurement_session.get(study_uid),
    )
    assert snapshot.indexed is not None
    assert snapshot.indexed.bsa_m2 == pytest.approx(1.55)
