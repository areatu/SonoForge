"""Unit tests for saving gold annotations (seam 98).

``application.controller.gold_annotation.save_gold_annotation`` reads
the gold-export switch (user preferences with an env override), picks
the accepted contour matching chamber/phase/frame, merges it into the
per-study gold file and rebuilds the manifest.  Disabled stores write
nothing; unmatched contours report via ``status_message``.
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


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture(autouse=True)
def _gold_env(monkeypatch, tmp_path):
    monkeypatch.delenv("ECHO_GOLD_EXPORT", raising=False)
    monkeypatch.setenv("ECHO_GOLD_PATH", str(tmp_path))
    return tmp_path


def _accepted_lv_contour():
    return fit_contour_from_landmarks(
        septal=(10.0, 40.0), lateral=(50.0, 40.0), apex=(30.0, 10.0), phase="ED", view="A4C"
    )


def _gold_files(tmp_path):
    return list((tmp_path / "gold").glob("*.json")) if (tmp_path / "gold").is_dir() else []


def test_a_disabled_store_writes_nothing(synthetic_dicom_path, tmp_path) -> None:
    controller = _make_controller(synthetic_dicom_path)
    controller.on_contours_changed([_accepted_lv_contour()])
    messages: list[str] = []
    controller.status_message.connect(messages.append)

    controller.save_gold_annotation(phase="ED", frame_index=0)

    assert messages == []
    assert _gold_files(tmp_path) == []


def test_an_env_enabled_export_writes_the_gold_file(synthetic_dicom_path, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ECHO_GOLD_EXPORT", "1")
    controller = _make_controller(synthetic_dicom_path)
    controller.on_contours_changed([_accepted_lv_contour()])
    messages: list[str] = []
    controller.status_message.connect(messages.append)

    controller.save_gold_annotation(phase="ED", frame_index=0)

    files = _gold_files(tmp_path)
    assert len(files) == 1
    assert messages and "gold" in messages[0]


def test_a_second_save_merges_into_the_same_gold_file(synthetic_dicom_path, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ECHO_GOLD_EXPORT", "1")
    controller = _make_controller(synthetic_dicom_path)
    controller.on_contours_changed([_accepted_lv_contour()])

    controller.save_gold_annotation(phase="ED", frame_index=0)
    controller.save_gold_annotation(phase="ED", frame_index=0)

    assert len(_gold_files(tmp_path)) == 1


def test_a_missing_contour_reports_and_writes_nothing(synthetic_dicom_path, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ECHO_GOLD_EXPORT", "1")
    controller = _make_controller(synthetic_dicom_path)
    messages: list[str] = []
    controller.status_message.connect(messages.append)

    controller.save_gold_annotation(phase="ED", frame_index=0)

    assert messages  # the clinician is told why nothing was saved
    assert _gold_files(tmp_path) == []


def test_la_demands_the_es_phase(synthetic_dicom_path, tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ECHO_GOLD_EXPORT", "1")
    controller = _make_controller(synthetic_dicom_path)
    messages: list[str] = []
    controller.status_message.connect(messages.append)

    controller.save_gold_annotation(phase="ED", frame_index=0, chamber="LA")

    assert messages
    assert _gold_files(tmp_path) == []
