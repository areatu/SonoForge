"""The «объём по трём измерениям» button resumes and stays unchained.

The owner's request (2026-12-09): the three dimensions of one organ are
measured on whatever frame or clip shows them best, so pressing the button
again after switching must continue the same triplet, and every segment must be
an independent two-click caliper of its own.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.window.mixins.measurement_actions import WindowMeasurementActionsMixin

pytestmark = pytest.mark.gui


class FakeViewer:
    """Records what the button arms; no Qt graphics needed."""

    def __init__(self, *, frame_loaded: bool = True) -> None:
        self.started: list[tuple[tuple[str, ...], bool]] = []
        self.overlays: list[str] = []
        self.frame_loaded = frame_loaded

    def start_linear_caliper_sequence(self, labels: tuple[str, ...], *, chain: bool = True) -> bool:
        if not self.frame_loaded:
            return False
        self.started.append((labels, chain))
        return True

    def clear_frame_overlay(self) -> None:
        self.overlays.clear()

    def append_frame_overlay(self, text: str) -> None:
        self.overlays.append(text)

    def last_caliper_sequence(self) -> tuple[str, ...]:
        return self.started[-1][0] if self.started else ()


class FakeController:
    def __init__(self, measurements: tuple[LinearMeasurement, ...] = ()) -> None:
        self._measurements = measurements
        self.asked = 0

    def study_linear_measurements(self) -> tuple[LinearMeasurement, ...]:
        self.asked += 1
        return self._measurements


class FakeWindow(WindowMeasurementActionsMixin):
    def __init__(self, *, measurements: tuple[LinearMeasurement, ...] = (), frame_loaded: bool = True) -> None:
        self._viewer = FakeViewer(frame_loaded=frame_loaded)
        self._controller = FakeController(measurements)
        self._tool_panel = SimpleNamespace(measure=SimpleNamespace(clear_action_highlight=lambda: None))
        self.statuses: list[str] = []

    def _show_status(self, message: Any) -> None:
        self.statuses.append(str(message))


def _caliper(label: str, *, instance: str, frame: int) -> LinearMeasurement:
    return LinearMeasurement(
        label=label,
        pixel_length=20.0,
        millimeter_length=10.0,
        frame_index=frame,
        sop_instance_uid=instance,
    )


def test_the_first_press_arms_all_three_independent_dimensions() -> None:
    window = FakeWindow()
    window._on_organ_volume_requested()
    assert window._viewer.started == [(("ORGAN-VOL-1", "ORGAN-VOL-2", "ORGAN-VOL-3"), False)]


def test_pressing_the_button_again_finishes_the_triplet_of_another_frame() -> None:
    """Two dimensions on frame 0, the third after scrolling: same triplet."""
    window = FakeWindow(
        measurements=(
            _caliper("ORGAN-VOL-1", instance="clip-a", frame=0),
            _caliper("ORGAN-VOL-2", instance="clip-a", frame=0),
        )
    )
    window._on_organ_volume_requested()
    assert window._viewer.started == [(("ORGAN-VOL-3",), False)]


def test_the_resume_reads_the_study_not_only_the_open_clip() -> None:
    """The first two dimensions were taken on another file of the study."""
    window = FakeWindow(
        measurements=(
            _caliper("ORGAN-VOL-1", instance="clip-a", frame=3),
            _caliper("ORGAN-VOL-2", instance="clip-b", frame=7),
        )
    )
    window._on_organ_volume_requested()
    assert window._viewer.started == [(("ORGAN-VOL-3",), False)]
    assert window._controller.asked == 1


def test_a_finished_triplet_arms_a_fresh_one() -> None:
    window = FakeWindow(
        measurements=(
            _caliper("ORGAN-VOL-1", instance="clip-a", frame=0),
            _caliper("ORGAN-VOL-2", instance="clip-a", frame=1),
            _caliper("ORGAN-VOL-3", instance="clip-a", frame=2),
        )
    )
    window._on_organ_volume_requested()
    assert window._viewer.started == [(("ORGAN-VOL-1", "ORGAN-VOL-2", "ORGAN-VOL-3"), False)]


def test_without_a_frame_the_button_reports_the_missing_frame() -> None:
    window = FakeWindow(frame_loaded=False)
    window._on_organ_volume_requested()
    assert window._viewer.started == []
    assert window.statuses == [tr("status.load_frame")]


def test_the_completion_message_covers_a_resumed_triplet() -> None:
    """A triplet armed from its third dimension still says the volume is ready."""
    window = FakeWindow()
    window._viewer.started.append((("ORGAN-VOL-3",), False))
    window._on_linear_caliper_sequence_completed()
    assert window.statuses == [tr("status.organ_volume_done")]
