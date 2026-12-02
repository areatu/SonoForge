"""Unit tests for building the on-image overlay snapshot (seam 96).

``application.controller.overlay_snapshot.compute_overlay_snapshot``
recomputes metrics from study-wide measurements: it filters contours
and linear/vessel measurements to the current instance, picks the
Doppler DTO to display (instance-wide → per-frame → single-frame
fallback) and delegates the metric math to the measurement-snapshot
builder.  Instanceless states produce no snapshot.
"""

from __future__ import annotations

import pytest

from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.domain.calculations.doppler_metrics import compute as compute_doppler
from echo_personal_tool.domain.models import DopplerMeasurementDTO, DopplerPeakMarker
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


def _doppler(velocity=250.0) -> DopplerMeasurementDTO:
    return DopplerMeasurementDTO(
        peaks=(DopplerPeakMarker(label="Vmax", time_ms=150.0, velocity_cm_s=velocity),),
        intervals=(),
        traces=(),
    )


def _make_controller(synthetic_dicom_path) -> AppController:
    controller = AppController()
    controller.state_manager.set_instance(_sample_instance(synthetic_dicom_path), total_frames=4, frame_time_ms=40.0)
    return controller


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_an_instanceless_state_has_no_snapshot() -> None:
    controller = AppController()
    assert controller.compute_overlay_snapshot(controller.state_manager.snapshot) is None


def test_the_snapshot_filters_measurements_to_the_current_instance(synthetic_dicom_path) -> None:
    from dataclasses import replace

    controller = _make_controller(synthetic_dicom_path)
    ed = fit_contour_from_landmarks(
        septal=(10.0, 40.0), lateral=(50.0, 40.0), apex=(30.0, 10.0), phase="ED", view="A4C"
    )
    es = fit_contour_from_landmarks(
        septal=(12.0, 40.0), lateral=(48.0, 40.0), apex=(30.0, 15.0), phase="ES", view="A4C"
    )
    foreign = replace(
        fit_contour_from_landmarks(
            septal=(10.0, 40.0), lateral=(50.0, 40.0), apex=(30.0, 10.0), phase="ED", view="A2C"
        ),
        sop_instance_uid="foreign-clip",
    )
    study_uid = controller._resolve_study_uid()
    controller._measurement_session.restore(
        study_uid,
        StudyMeasurementData(
            linear_measurements=(
                _linear("LVEDD", "1.2.3.4.5", 50.0),
                _linear("LVESD", "foreign-clip", 40.0),
            ),
        ),
    )
    controller.on_contours_changed([ed, es])
    # the foreign clip lives in the same study-wide session but not on this instance
    controller._measurement_session.merge_contours(study_uid, (foreign,))

    snapshot = controller.compute_overlay_snapshot(controller.state_manager.snapshot)
    assert snapshot is not None
    assert [m.label for m in snapshot.linear_measurements] == ["LVEDD"]
    assert snapshot.lvef is not None
    assert snapshot.lvef.a4c is not None
    assert snapshot.lvef.a2c is None  # the foreign clip's contour stays foreign


def _linear(label, sop, mm):
    from echo_personal_tool.domain.models import LinearMeasurement

    return LinearMeasurement(label=label, pixel_length=100.0, millimeter_length=mm, sop_instance_uid=sop)


def test_the_instance_wide_doppler_dto_is_displayed(synthetic_dicom_path) -> None:
    controller = _make_controller(synthetic_dicom_path)
    study_uid = controller._resolve_study_uid()
    controller._measurement_session.restore(
        study_uid,
        StudyMeasurementData(doppler_by_instance=(("1.2.3.4.5", _doppler()),)),
    )

    snapshot = controller.compute_overlay_snapshot(controller.state_manager.snapshot)
    assert snapshot is not None
    assert snapshot.doppler == compute_doppler(_doppler())  # study-wide payload feeds the metrics
    assert snapshot.display_doppler == compute_doppler(_doppler())


def test_the_per_frame_dto_falls_back_from_a_missing_instance_wide_dto(synthetic_dicom_path) -> None:
    controller = _make_controller(synthetic_dicom_path)
    study_uid = controller._resolve_study_uid()
    controller._measurement_session.restore(
        study_uid,
        StudyMeasurementData(
            doppler_by_instance_frame=(("1.2.3.4.5", 0, _doppler(200.0)),),
        ),
    )

    snapshot = controller.compute_overlay_snapshot(controller.state_manager.snapshot)
    assert snapshot is not None
    assert snapshot.display_doppler == compute_doppler(_doppler(200.0))


def test_a_single_frame_instance_falls_back_to_the_instance_wide_dto(synthetic_dicom_path) -> None:
    from echo_personal_tool.domain.models import InstanceMetadata

    controller = AppController()
    single = InstanceMetadata(
        sop_instance_uid="1.2.3.4.5",
        series_uid="1.2.3.4.6",
        modality="US",
        number_of_frames=1,
        pixel_spacing=(0.5, 0.5),
        frame_time_ms=40.0,
        series_description="Test",
        path=synthetic_dicom_path,
    )
    controller.state_manager.set_instance(single, total_frames=1, frame_time_ms=40.0)
    study_uid = controller._resolve_study_uid()
    controller._measurement_session.restore(
        study_uid,
        StudyMeasurementData(doppler_by_instance=(("1.2.3.4.5", _doppler(180.0)),)),
    )

    snapshot = controller.compute_overlay_snapshot(controller.state_manager.snapshot)
    assert snapshot is not None
    assert snapshot.display_doppler == compute_doppler(_doppler(180.0))


def test_a_session_without_doppler_produces_no_display_payload(synthetic_dicom_path) -> None:
    controller = _make_controller(synthetic_dicom_path)
    snapshot = controller.compute_overlay_snapshot(controller.state_manager.snapshot)
    assert snapshot is not None
    assert snapshot.doppler is None
    assert snapshot.display_doppler is None
