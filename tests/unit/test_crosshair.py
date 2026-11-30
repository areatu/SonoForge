"""Unit tests for the measurement crosshair (seam 38).

``presentation.viewer.crosshair`` decides which measuring zone the dashed
crosshair follows (Doppler ROI → Doppler caliper zone → M-mode ROI → pending
ROIs, in that precedence), creates the two z=30 guide lines once and moves
them with the pointer — riding the dP/dt velocity guide when one is active.
Real pg.PlotDataItem items run against a QApplication (module fixture).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.viewer.crosshair import (
    clear_crosshair,
    crosshair_panel_bounds,
    ensure_crosshair_graphics,
    measurement_crosshair_active,
    update_measurement_crosshair,
)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _qapp():
    """pg.PlotDataItem constructs Qt objects: an app must exist."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


class FakeRoi:
    def __init__(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1

    def contains(self, x: float, y: float) -> bool:
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1


class FakeGuide:
    def __init__(self, plot_y: float | None = None) -> None:
        self.plot_y_value = plot_y
        self.followed: list[float] = []

    def follow_cursor(self, y: float) -> None:
        self.followed.append(y)

    def plot_y(self) -> float | None:
        return self.plot_y_value


class FakeViewer:
    def __init__(self) -> None:
        self.doppler = SimpleNamespace(
            get_tool_mode=lambda: "none",
            calibration_state=None,
            caliper_zone=lambda: None,
            cal_step=None,
            pending_roi=None,
            overlay=SimpleNamespace(interval_guide=FakeGuide()),
        )
        self.mmode = SimpleNamespace(calibration_state=None, pending_roi=None)
        self._linear_caliper_active = False
        self._vessel_measurement_mode = ""
        self._current_caliper_label = lambda: "КДР ЛЖ"
        self._vertical_caliper_labels = {"Vmax"}
        self._calibration_kind = ""
        self._resolve_frame_panels = lambda: None
        self._show_crosshair = True
        self._crosshair_h_item = None
        self._crosshair_v_item = None
        self._view = SimpleNamespace(addItem=lambda item: self.added.append(item))
        self.added: list = []
        self._last_view_cursor_xy = (0.0, 0.0)

    def _is_generic_dist_label(self, label: str) -> bool:
        return label.startswith("Dist")


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_clear_empties_both_guide_lines(owner: FakeViewer) -> None:
    ensure_crosshair_graphics(owner)
    clear_crosshair(owner)
    x, y = owner._crosshair_h_item.getData()
    assert x is None or len(x) == 0
    x, y = owner._crosshair_v_item.getData()
    assert x is None or len(x) == 0


def test_clear_without_items_leaves_the_state_untouched(owner: FakeViewer) -> None:
    clear_crosshair(owner)
    assert owner._crosshair_h_item is None
    assert owner._crosshair_v_item is None


def test_the_doppler_calibration_roi_wins(owner: FakeViewer) -> None:
    roi = FakeRoi(10, 10, 90, 90)
    owner.doppler = SimpleNamespace(
        get_tool_mode=lambda: "velocity",
        calibration_state=SimpleNamespace(roi=roi),
        caliper_zone=lambda: None,
        cal_step=None,
        pending_roi=None,
        overlay=owner.doppler.overlay,
    )
    assert crosshair_panel_bounds(owner) is roi


def test_the_generic_dist_caliper_over_a_doppler_zone(owner: FakeViewer) -> None:
    zone = FakeRoi(0, 0, 50, 50)
    owner._linear_caliper_active = True
    owner._current_caliper_label = lambda: "Dist3"
    owner.doppler.caliper_zone = lambda: zone
    assert crosshair_panel_bounds(owner) is zone


def test_a_named_caliper_does_not_take_the_doppler_zone(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    assert crosshair_panel_bounds(owner) is None


def test_the_mmode_roi_wins_for_vertical_calipers(owner: FakeViewer) -> None:
    roi = FakeRoi(5, 5, 60, 60)
    owner._linear_caliper_active = True
    owner._current_caliper_label = lambda: "Vmax"
    owner.mmode = SimpleNamespace(calibration_state=SimpleNamespace(roi=roi), pending_roi=None)
    assert crosshair_panel_bounds(owner) is roi


def test_the_pending_mmode_roi_wins_mid_calibration(owner: FakeViewer) -> None:
    pending = FakeRoi(0, 0, 30, 30)
    owner._calibration_kind = "mmode_time"
    owner.mmode = SimpleNamespace(calibration_state=None, pending_roi=pending)
    assert crosshair_panel_bounds(owner) is pending


def test_the_committed_mmode_roi_wins_after_calibration(owner: FakeViewer) -> None:
    roi = FakeRoi(0, 0, 30, 30)
    owner._calibration_kind = "mmode_depth"
    owner.mmode = SimpleNamespace(calibration_state=SimpleNamespace(roi=roi), pending_roi=None)
    assert crosshair_panel_bounds(owner) is roi


def test_the_mmode_time_bounds_fall_back_to_the_detected_panel(owner: FakeViewer) -> None:
    bounds = FakeRoi(1, 1, 20, 20)
    owner._calibration_kind = "mmode_time"
    owner.mmode = SimpleNamespace(calibration_state=None, pending_roi=None)
    owner._resolve_frame_panels = lambda: SimpleNamespace(m_mode=SimpleNamespace(bounds=bounds))
    assert crosshair_panel_bounds(owner) is bounds


def test_the_pending_doppler_calibration_roi_wins_last(owner: FakeViewer) -> None:
    pending = FakeRoi(0, 0, 40, 40)
    owner.doppler.cal_step = "step"
    owner.doppler.pending_roi = pending
    assert crosshair_panel_bounds(owner) is pending


def test_activity_follows_the_bounds(owner: FakeViewer) -> None:
    assert measurement_crosshair_active(owner) is False
    owner.doppler.cal_step = "step"
    owner.doppler.pending_roi = FakeRoi(0, 0, 10, 10)
    assert measurement_crosshair_active(owner) is True


def test_ensure_creates_both_items_once(owner: FakeViewer) -> None:
    ensure_crosshair_graphics(owner)
    ensure_crosshair_graphics(owner)
    assert len(owner.added) == 2
    assert owner._crosshair_h_item.zValue() == 30
    assert owner._crosshair_v_item.zValue() == 30


def test_the_update_writes_the_pointer_position(owner: FakeViewer) -> None:
    owner.doppler.cal_step = "step"
    owner.doppler.pending_roi = FakeRoi(0, 0, 100, 100)
    update_measurement_crosshair(owner, 40.0, 60.0)
    assert owner._last_view_cursor_xy == (40.0, 60.0)
    assert list(owner._crosshair_h_item.getData()[0]) == [0, 100]
    assert list(owner._crosshair_v_item.getData()[1]) == [0, 100]


def test_the_update_outside_the_zone_clears_the_lines(owner: FakeViewer) -> None:
    owner.doppler.cal_step = "step"
    owner.doppler.pending_roi = FakeRoi(0, 0, 100, 100)
    ensure_crosshair_graphics(owner)
    update_measurement_crosshair(owner, 140.0, 60.0)
    x, _y = owner._crosshair_h_item.getData()
    assert x is None or len(x) == 0


def test_a_disabled_crosshair_still_follows_with_the_guide(owner: FakeViewer) -> None:
    guide = FakeGuide()
    owner._show_crosshair = False
    owner.doppler.cal_step = "step"
    owner.doppler.pending_roi = FakeRoi(0, 0, 100, 100)
    owner.doppler.overlay = SimpleNamespace(interval_guide=guide)
    update_measurement_crosshair(owner, 40.0, 60.0)
    assert guide.followed == [60.0]
    assert owner._crosshair_h_item is None  # never created


def test_the_guide_rides_the_dpdt_velocity_guide(owner: FakeViewer) -> None:
    owner.doppler.cal_step = "step"
    owner.doppler.pending_roi = FakeRoi(0, 0, 100, 100)
    owner.doppler.overlay = SimpleNamespace(interval_guide=FakeGuide(plot_y=77.0))
    update_measurement_crosshair(owner, 40.0, 60.0)
    assert list(owner._crosshair_h_item.getData()[1]) == [77.0, 77.0]
    assert list(owner._crosshair_v_item.getData()[0]) == [40.0, 40.0]


def test_the_tool_switch_off_clears_the_zone(owner: FakeViewer) -> None:
    owner.doppler.cal_step = "step"
    owner.doppler.pending_roi = FakeRoi(0, 0, 10, 10)
    assert measurement_crosshair_active(owner) is True
    owner.doppler.cal_step = None
    owner.doppler.pending_roi = None
    assert measurement_crosshair_active(owner) is False
