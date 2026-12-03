"""Unit tests for persisting Doppler/M-mode calibration (seam 122).

``application.controller.calibration_persistence`` stores Doppler
velocity calibration instance-wide and per frame, and M-mode
calibration with a frame-cache notification.  Wrong-typed slot
payloads raise ``TypeError``; calibration changes never recompute
the metrics on their own.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.application.controller.calibration_persistence import (
    get_doppler_calibration_for_instance,
    get_doppler_calibration_for_instance_frame,
    get_mmode_calibration_for_instance,
    on_doppler_calibration_changed,
    on_mmode_calibration_changed,
    on_mmode_time_calibration,
    save_current_doppler_calibration,
    save_doppler_calibration_for_frame,
)
from echo_personal_tool.application.study_measurement_session import StudyMeasurementSessionStore
from echo_personal_tool.domain.models.doppler_roi import DopplerCalibrationState, DopplerSpectrogramRoi
from echo_personal_tool.domain.models.frame_panels import MmodeCalibrationState

pytestmark = pytest.mark.gui

_ROI = DopplerSpectrogramRoi(x0=0.0, y0=0.0, width=100.0, height=50.0)


def _doppler_calibration() -> DopplerCalibrationState:
    return DopplerCalibrationState(roi=_ROI, baseline_y_px=25.0)


def _mmode_calibration() -> MmodeCalibrationState:
    return MmodeCalibrationState(roi=_ROI, vertical_mm_per_pixel=0.5, horizontal_ms_per_pixel=2.0)


class _FakeSignal:
    def __init__(self) -> None:
        self.emitted: list[object] = []

    def emit(self, value: object) -> None:
        self.emitted.append(value)


class _FakeFrameCache:
    def __init__(self) -> None:
        self.time_notifications: list[tuple[str, float]] = []
        self.calibration_notifications: list[tuple[str, object]] = []

    def notify_time_calibration(self, instance_uid: str, value: float) -> None:
        self.time_notifications.append((instance_uid, value))

    def notify_calibration_change(self, instance_uid: str, calibration: object) -> None:
        self.calibration_notifications.append((instance_uid, calibration))


class _FakeController:
    """The collaborator surface the calibration seam touches."""

    def __init__(self) -> None:
        self.instance = SimpleNamespace(sop_instance_uid="1.2.3.4.5")
        self._current_instance = self.instance
        self._measurement_session = StudyMeasurementSessionStore()
        self._frame_cache = _FakeFrameCache()
        self.status_message = _FakeSignal()
        self._state_manager = SimpleNamespace(snapshot=SimpleNamespace(instance=self.instance, current_frame_index=2))

    def _resolve_study_uid(self, instance=None) -> str:
        return "study-1"


def test_doppler_calibration_roundtrips_instance_wide_and_per_frame() -> None:
    controller = _FakeController()
    calibration = _doppler_calibration()

    save_current_doppler_calibration(controller, calibration)
    save_doppler_calibration_for_frame(controller, "1.2.3.4.5", 2, calibration)

    assert get_doppler_calibration_for_instance(controller, "1.2.3.4.5") == calibration
    assert get_doppler_calibration_for_instance_frame(controller, "1.2.3.4.5", 2) == calibration
    assert get_doppler_calibration_for_instance_frame(controller, "1.2.3.4.5", 9) is None


def test_a_missing_calibration_is_a_noop() -> None:
    controller = _FakeController()
    save_current_doppler_calibration(controller, None)
    assert get_doppler_calibration_for_instance(controller, "1.2.3.4.5") is None


def test_the_calibration_slot_stores_both_scopes_and_rejects_wrong_types() -> None:
    controller = _FakeController()
    calibration = _doppler_calibration()

    on_doppler_calibration_changed(controller, calibration)

    assert get_doppler_calibration_for_instance(controller, "1.2.3.4.5") == calibration
    assert get_doppler_calibration_for_instance_frame(controller, "1.2.3.4.5", 2) == calibration
    with pytest.raises(TypeError):
        on_doppler_calibration_changed(controller, object())


def test_mmode_time_calibration_notifies_the_cache_and_reports() -> None:
    controller = _FakeController()

    on_mmode_time_calibration(controller, 2.5)

    assert controller._frame_cache.time_notifications == [("1.2.3.4.5", 2.5)]
    assert controller.status_message.emitted
    with pytest.raises(TypeError):
        on_mmode_time_calibration(controller, "fast")


def test_mmode_calibration_roundtrips_and_notifies_the_cache() -> None:
    controller = _FakeController()
    calibration = _mmode_calibration()

    on_mmode_calibration_changed(controller, calibration)

    assert get_mmode_calibration_for_instance(controller, "1.2.3.4.5") == calibration
    assert controller._frame_cache.calibration_notifications == [("1.2.3.4.5", calibration)]
    with pytest.raises(TypeError):
        on_mmode_calibration_changed(controller, object())


def test_mmode_calibration_without_a_clip_is_a_noop() -> None:
    controller = _FakeController()
    controller._current_instance = None

    on_mmode_calibration_changed(controller, _mmode_calibration())

    assert controller._frame_cache.calibration_notifications == []
