"""Unit tests for manual calibration and patient metrics (seam 123).

``application.controller.manual_calibration`` applies manual pixel
spacing (invalid input is rejected with a stable code, never a raw
exception into Qt), decides whether a cine still needs calibration,
and keeps patient height/weight edits with the study record.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.application.controller import manual_calibration
from echo_personal_tool.application.controller.manual_calibration import (
    clear_manual_calibration,
    needs_manual_calibration,
    on_manual_calibration,
    on_patient_metrics_changed,
    patient_metric_sources,
    try_auto_depth_calibration,
    use_dicom_patient_metrics,
)
from echo_personal_tool.application.study_measurement_session import (
    StudyMeasurementData,
    StudyMeasurementSessionStore,
)

pytestmark = pytest.mark.gui


class _FakeSignal:
    def __init__(self) -> None:
        self.emitted: list[object] = []

    def emit(self, value: object) -> None:
        self.emitted.append(value)


class _FakeController:
    """The collaborator surface the manual-calibration seam touches."""

    def __init__(self, *, media_format: str = "mp4") -> None:
        self.instance = SimpleNamespace(
            sop_instance_uid="1.2.3.4.5",
            media_format=media_format,
            patient_height_m=1.7,
            patient_weight_kg=70.0,
            calibration=None,
        )
        self._current_instance = self.instance
        self._study_switching = False
        self._measurement_session = StudyMeasurementSessionStore()
        self.status_message = _FakeSignal()
        self.recomputed = 0
        self.spacing_updates: list[object] = []
        self.cleared = 0
        self.changed: list[tuple[str, object]] = []
        self._state_manager = SimpleNamespace(
            snapshot=SimpleNamespace(
                instance=self.instance,
                manual_pixel_spacing=None,
                manual_calibration=None,
            ),
            set_manual_pixel_spacing=lambda spacing: self.spacing_updates.append(spacing),
            clear_manual_pixel_spacing=lambda: setattr(self, "cleared", self.cleared + 1),
        )
        self.measurement_persistence = SimpleNamespace(changed=lambda uid, data: self.changed.append((uid, data)))

    def _resolve_study_uid(self, instance=None) -> str:
        return "study-1"

    def _recompute_measurements(self) -> None:
        self.recomputed += 1

    def needs_manual_calibration(self) -> bool:
        return needs_manual_calibration(self)

    def on_manual_calibration(self, spacing) -> bool:
        return on_manual_calibration(self, spacing)


def test_valid_spacing_is_stored_and_recomputed() -> None:
    controller = _FakeController()

    assert on_manual_calibration(controller, (0.5, 0.25)) is True

    assert controller.spacing_updates == [(0.5, 0.25)]
    assert controller.recomputed == 1
    assert controller.status_message.emitted


def test_invalid_spacing_is_rejected_without_raising() -> None:
    controller = _FakeController()

    assert on_manual_calibration(controller, "not-a-tuple") is False
    assert on_manual_calibration(controller, (0.0, 1.0)) is False
    assert on_manual_calibration(controller, (float("nan"), 1.0)) is False
    assert controller.spacing_updates == []
    assert controller.recomputed == 0
    assert len(controller.status_message.emitted) == 3


def test_a_study_switch_silences_the_calibration_slot() -> None:
    controller = _FakeController()
    controller._study_switching = True

    assert on_manual_calibration(controller, (0.5, 0.5)) is False
    assert controller.spacing_updates == []


def test_only_an_uncalibrated_cine_needs_manual_calibration() -> None:
    assert needs_manual_calibration(_FakeController(media_format="dicom")) is False
    assert needs_manual_calibration(_FakeController(media_format="mp4")) is True

    controller = _FakeController()
    controller._state_manager.snapshot.manual_pixel_spacing = (0.5, 0.5)
    assert needs_manual_calibration(controller) is False


def test_auto_depth_calibration_applies_the_detected_spacing(monkeypatch) -> None:
    controller = _FakeController()
    monkeypatch.setattr(
        manual_calibration,
        "_domain_try_auto_depth_calibration",
        lambda frame: SimpleNamespace(spacing=(0.4, 0.4)),
    )

    assert try_auto_depth_calibration(controller, np.zeros((4, 4), dtype=np.uint8)) is True
    assert controller.spacing_updates == [(0.4, 0.4)]


def test_auto_depth_calibration_skips_when_not_needed() -> None:
    controller = _FakeController(media_format="dicom")

    assert try_auto_depth_calibration(controller, np.zeros((4, 4), dtype=np.uint8)) is False
    assert controller.spacing_updates == []


def test_patient_metrics_are_stored_and_recomputed() -> None:
    controller = _FakeController()

    on_patient_metrics_changed(controller, 175.0, 80.0)

    assert patient_metric_sources(controller) == ("manual", "manual")
    assert controller.recomputed == 1

    controller._study_switching = True
    on_patient_metrics_changed(controller, 180.0, 90.0)
    assert controller.recomputed == 1


def test_the_dicom_reset_clears_and_refills_from_the_instance() -> None:
    controller = _FakeController()
    controller._measurement_session.restore(
        "study-1",
        StudyMeasurementData(height_cm=190.0, weight_kg=99.0, height_source="manual", weight_source="manual"),
    )

    use_dicom_patient_metrics(controller)

    data = controller._measurement_session.get("study-1")
    assert data.height_cm == pytest.approx(170.0)
    assert data.weight_kg == pytest.approx(70.0)
    assert controller.changed
    assert controller.recomputed == 1


def test_clearing_calibration_resets_the_instance_spacing() -> None:
    controller = _FakeController()
    controller._measurement_session.restore(
        "study-1",
        StudyMeasurementData(manual_pixel_spacing=(0.5, 0.5)),
    )
    controller._state_manager.snapshot.manual_pixel_spacing = (0.5, 0.5)

    clear_manual_calibration(controller)

    assert controller.cleared == 1
    assert controller.recomputed == 1
    assert controller.status_message.emitted


def test_clearing_without_any_spacing_is_a_noop() -> None:
    controller = _FakeController()
    controller._measurement_session.restore("study-1", StudyMeasurementData())

    clear_manual_calibration(controller)

    assert controller.cleared == 0
    assert controller.recomputed == 0


def test_restore_helper_keeps_other_fields() -> None:
    controller = _FakeController()
    data = controller._measurement_session.get("study-1")
    restored = replace(data, height_cm=None)
    controller._measurement_session.restore("study-1", restored)
    assert controller._measurement_session.get("study-1").height_cm is None
