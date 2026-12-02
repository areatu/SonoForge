"""Unit tests for recomputing stored measurements (seam 100).

``application.controller.recompute_measurements.recompute_measurements``
rebuilds the measurement snapshot from the study session, filters
linear/vessel measurements to the current instance and publishes the
result with a single state emission.  Instanceless sessions still
recompute (with an empty instance filter).
"""

from __future__ import annotations

import pytest

from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.application.study_measurement_session import StudyMeasurementData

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


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_the_delegate_rebuilds_and_publishes_the_snapshot(synthetic_dicom_path) -> None:
    from echo_personal_tool.domain.models import LinearMeasurement

    controller = AppController()
    controller.state_manager.set_instance(_sample_instance(synthetic_dicom_path), total_frames=4, frame_time_ms=40.0)
    study_uid = controller._resolve_study_uid()
    controller._measurement_session.restore(
        study_uid,
        StudyMeasurementData(
            linear_measurements=(
                LinearMeasurement(
                    label="LVEDD", pixel_length=100.0, millimeter_length=50.0, sop_instance_uid="1.2.3.4.5"
                ),
                LinearMeasurement(label="AO", pixel_length=80.0, millimeter_length=30.0, sop_instance_uid="other-clip"),
            ),
        ),
    )
    emissions: list[object] = []
    controller.state_manager.state_changed.connect(lambda: emissions.append(object()))

    controller._recompute_measurements()

    snapshot = controller.state_manager.snapshot.measurement_snapshot
    assert snapshot is not None
    assert [m.label for m in snapshot.linear_measurements] == ["LVEDD"]  # current clip only
    assert [m.label for m in controller.state_manager.snapshot.linear_measurements] == ["LVEDD"]
    assert emissions  # exactly the trailing emit_state
    assert len(emissions) == 1


def test_the_delegate_publishes_an_empty_snapshot_for_an_empty_session(synthetic_dicom_path) -> None:
    controller = AppController()
    controller.state_manager.set_instance(_sample_instance(synthetic_dicom_path), total_frames=4, frame_time_ms=40.0)

    controller._recompute_measurements()

    snapshot = controller.state_manager.snapshot.measurement_snapshot
    assert snapshot is not None
    assert snapshot.linear_measurements == ()
    assert snapshot.lvef is None
