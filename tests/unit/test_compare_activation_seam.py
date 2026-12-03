"""Arming the comparison, stenosis and generic distance tools (seam 144)."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from echo_personal_tool.presentation.viewer import compare_activation as seam


def viewer(*, frame=object(), calibrated=True, area_started=True, caliper_started=True):
    return SimpleNamespace(
        _current_frame=frame,
        _vessel_spatial_calibration_ready=Mock(return_value=calibrated),
        _clear_calibration_caliper=Mock(),
        _clear_linear_caliper_graphics=Mock(),
        _linear_caliper_active=False,
        _linear_caliper_start=(1.0, 2.0),
        _comparison_state=None,
        _contour_frame_index=Mock(return_value=7),
        _measurement_label=SimpleNamespace(setText=Mock()),
        cancel_active_tool=Mock(),
        start_generic_area_contour=Mock(return_value=area_started),
        start_linear_caliper_for=Mock(return_value=caliper_started),
        _dist_serial=3,
        _caliper_repeat_mode=False,
    )


@pytest.mark.parametrize(
    ("activate", "kind"),
    [
        (lambda v: seam.start_diameter_compare(v), "diameter"),
        (lambda v: seam.start_diameter_compare(v, kind="lvot"), "lvot"),
        (seam.start_vessel_stenosis_diameter, "stenosis_diameter"),
    ],
)
def test_linear_comparisons_arm_the_caliper_on_the_current_frame(activate, kind):
    v = viewer()

    assert activate(v) is True

    v._clear_calibration_caliper.assert_called_once_with()
    v._clear_linear_caliper_graphics.assert_called_once_with()
    assert v._linear_caliper_active is True
    assert v._linear_caliper_start is None
    assert v._comparison_state.kind == kind
    assert v._comparison_state.frame_index == 7
    v._measurement_label.setText.assert_called_once()


@pytest.mark.parametrize(
    ("activate", "kind"),
    [
        (lambda v: seam.start_area_compare(v), "area"),
        (seam.start_vessel_stenosis_area, "stenosis_area"),
    ],
)
def test_area_comparisons_start_a_generic_area_contour(activate, kind):
    v = viewer()

    assert activate(v) is True

    v.cancel_active_tool.assert_called_once_with()
    v.start_generic_area_contour.assert_called_once_with()
    assert v._comparison_state.kind == kind
    assert v._linear_caliper_active is False


@pytest.mark.parametrize("activate", [seam.start_area_compare, seam.start_vessel_stenosis_area])
def test_an_area_contour_that_does_not_start_leaves_the_state_alone(activate):
    v = viewer(area_started=False)

    assert activate(v) is False

    assert v._comparison_state is None
    v._measurement_label.setText.assert_not_called()


@pytest.mark.parametrize(
    "activate",
    [
        seam.start_diameter_compare,
        seam.start_area_compare,
        seam.start_vessel_stenosis_diameter,
        seam.start_vessel_stenosis_area,
    ],
)
def test_without_a_frame_nothing_is_armed(activate):
    v = viewer(frame=None)

    assert activate(v) is False

    v._clear_calibration_caliper.assert_not_called()
    v.cancel_active_tool.assert_not_called()
    assert v._comparison_state is None


@pytest.mark.parametrize("activate", [seam.start_vessel_stenosis_diameter, seam.start_vessel_stenosis_area])
def test_vessel_stenosis_needs_a_spatial_calibration(activate):
    v = viewer(calibrated=False)

    assert activate(v) is False

    assert v._comparison_state is None
    v.cancel_active_tool.assert_not_called()


def test_the_generic_caliper_takes_the_next_serial_and_stays_armed():
    v = viewer()

    assert seam.activate_generic_dist_caliper(v) == "Dist3"

    v.start_linear_caliper_for.assert_called_once_with("Dist3")
    assert v._caliper_repeat_mode is True
    assert v._dist_serial == 4


def test_a_refused_generic_caliper_keeps_the_serial():
    v = viewer(caliper_started=False)

    assert seam.activate_generic_dist_caliper(v) is None

    assert v._caliper_repeat_mode is False
    assert v._dist_serial == 3
