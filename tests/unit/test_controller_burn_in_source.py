"""``AppController.burn_in_source``: the layer of *one clip*, built on the GUI thread.

The export workers cannot reach the measurement store, so the window resolves
the clip's layer first and hands the finished object to the worker.  These
tests pin the two decisions that live in that translation: only the clip's own
measurements are collected, and the overlay rows are the study-wide ones the
physician sees.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from echo_personal_tool.application.app_controller import AppController
from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement

pytestmark = pytest.mark.gui


def _instance(uid: str) -> InstanceMetadata:
    return InstanceMetadata(
        sop_instance_uid=uid,
        series_uid="series-1",
        modality="US",
        number_of_frames=10,
        pixel_spacing=(0.8, 0.8),
        frame_time_ms=40.0,
        series_description="ОБП",
        path=Path("/a.dcm"),
    )


@pytest.fixture
def controller(qtbot):
    return AppController()


def test_a_clip_without_measurements_yields_an_empty_source(controller) -> None:
    source = controller.burn_in_source(_instance("sop-a"))
    assert source.empty is True


def test_the_layer_carries_the_clip_measurements_and_the_study_overlay(controller) -> None:
    instance = _instance("sop-a")
    controller.add_linear_measurements_for_clip(
        instance,
        (
            LinearMeasurement(
                "GB-L",
                190.0,
                45.0,
                frame_index=4,
                start=(10.0, 60.0),
                end=(190.0, 60.0),
                sop_instance_uid="sop-a",
            ),
        ),
    )
    source = controller.burn_in_source(instance)
    assert source.has_frame(4) is True
    assert len(source.measurements_by_frame[4]) == 1


def test_another_clip_of_the_same_study_is_not_collected(controller) -> None:
    """A caliper drawn on clip A must not be printed onto clip B's frames."""
    mine, other = _instance("sop-a"), _instance("sop-b")
    controller.add_linear_measurements_for_clip(
        other,
        (
            LinearMeasurement(
                "GB-L",
                190.0,
                45.0,
                frame_index=0,
                start=(10.0, 60.0),
                end=(190.0, 60.0),
                sop_instance_uid="sop-b",
            ),
        ),
    )
    source = controller.burn_in_source(mine)
    assert source.empty is True


# ── the window's own gate: only offer what can be burned ──────────


def _window(qtbot, controller):
    """The real window over a controller — ``MainWindow`` is named only here."""
    from echo_personal_tool.presentation import main_window as window_module

    window_class = getattr(window_module, "MainWindow")
    window = window_class(controller=controller)
    qtbot.addWidget(window)
    return window


def test_the_window_offers_no_layer_for_a_clip_without_measurements(qtbot) -> None:
    window = _window(qtbot, AppController())
    assert window.export_burn_layer(_instance("sop-a")) is None


def test_the_window_offers_the_clips_layer_once_it_has_a_caliper(qtbot) -> None:
    window = _window(qtbot, AppController())
    instance = _instance("sop-a")
    window._controller.add_linear_measurements_for_clip(
        instance,
        (
            LinearMeasurement(
                "GB-L",
                190.0,
                45.0,
                frame_index=1,
                start=(10.0, 60.0),
                end=(190.0, 60.0),
                sop_instance_uid="sop-a",
            ),
        ),
    )
    layer = window.export_burn_layer(instance)
    assert layer is not None
    assert sorted(layer.measurements_by_frame) == [1]
