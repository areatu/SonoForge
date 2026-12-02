"""Unit tests for registering viewer contours (seam 99).

``application.controller.contours_changed.on_contours_changed`` tags
contours without a frame/instance, stores them (``emit=False``), merges
them study-wide with the current clip authoritative and recomputes the
metrics.  Non-``Contour`` payloads are rejected; the handler is silent
while a study is switching.
"""

from __future__ import annotations

import pytest

from echo_personal_tool.application.app_controller import AppController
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


def _contour():
    return fit_contour_from_landmarks(
        septal=(10.0, 40.0), lateral=(50.0, 40.0), apex=(30.0, 10.0), phase="ED", view="A4C"
    )


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_a_non_list_payload_is_rejected() -> None:
    controller = AppController()
    with pytest.raises(TypeError, match="Expected a list of Contour objects"):
        controller.on_contours_changed("not-a-list")


def test_the_delegate_rejects_foreign_contours() -> None:
    controller = AppController()
    with pytest.raises(TypeError):
        controller.on_contours_changed([object()])


def test_an_instanceless_clip_stores_nothing() -> None:
    controller = AppController()
    controller.on_contours_changed([_contour()])
    assert controller.state_manager.snapshot.contours == ()


def test_the_delegate_tags_and_merges_the_reported_clip(synthetic_dicom_path) -> None:
    import dataclasses

    controller = _make_controller(synthetic_dicom_path)
    controller.state_manager.set_frame(2)
    untagged = dataclasses.replace(_contour(), sop_instance_uid="", frame_index=None)

    controller.on_contours_changed([untagged])

    stored = controller.state_manager.snapshot.contours
    assert len(stored) == 1
    assert stored[0].frame_index == 2  # tagged with the current frame
    assert stored[0].sop_instance_uid == "1.2.3.4.5"  # tagged with the current clip
    study_uid = controller._resolve_study_uid()
    session = controller._measurement_session.get(study_uid)
    assert tuple(c for c in session.contours if c.sop_instance_uid == "1.2.3.4.5")


def test_a_study_switch_swallows_the_report() -> None:
    controller = AppController()
    controller._study_switching = True
    controller.on_contours_changed([_contour()])
    assert controller.state_manager.snapshot.contours == ()
