"""Unit tests for the calibration-caliper press seam.

``calibration_press.CalibrationPressController`` drives the vertical
calibration caliper (depth / spectral / M-mode depth / M-mode time):
arming along the fixed x column, tick-snapped two-click interaction,
the preview and horizontal-guide graphics, and the known-distance
prompt that emits ``calibration_completed``.  These tests use a
recording fake owner with a real small frame array, so the arming
math, the snap choice per kind, the prompt routing and the clear paths
stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import numpy as np
import pyqtgraph as pg
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.viewer import calibration_press as cp
from echo_personal_tool.presentation.viewer.calibration_press import CalibrationPressController

pytestmark = pytest.mark.gui


@pytest.fixture()
def qapp() -> Any:
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class FakeLabel:
    def __init__(self) -> None:
        self.text = ""

    def setText(self, text: str) -> None:
        self.text = text


class FakeSignal:
    def __init__(self) -> None:
        self.emitted: list[Any] = []

    def emit(self, *args: Any) -> None:
        self.emitted.append(args)


class FakeView:
    def __init__(self) -> None:
        self.added: list[Any] = []
        self.removed: list[Any] = []

    def addItem(self, item: Any) -> None:
        self.added.append(item)

    def removeItem(self, item: Any) -> None:
        self.removed.append(item)


class FakeMMode:
    def __init__(self) -> None:
        self.cleared = 0
        self.time_start_x: Any = None
        self.marked: list[float] = []
        self.time_spans: list[float] = []
        self.depth_spans: list[float] = []

    def on_calibration_caliper_cleared(self) -> None:
        self.cleared += 1

    def mark_time_start(self, x: float) -> None:
        self.marked.append(x)
        self.time_start_x = x

    def prompt_time_span(self, length_px: float) -> None:
        self.time_spans.append(length_px)

    def prompt_depth_calibration(self, length_px: float) -> None:
        self.depth_spans.append(length_px)


class FakeDoppler:
    def __init__(self) -> None:
        self.cleared = 0
        self.grid_line_positions: Any = []
        self.spectral_spans: list[float] = []

    def on_calibration_caliper_cleared(self) -> None:
        self.cleared += 1

    def prompt_spectral_velocity_span(self, length_px: float) -> None:
        self.spectral_spans.append(length_px)


class FakeViewer:
    """Recording stand-in for every hook the controller touches."""

    def __init__(self) -> None:
        self._calibration_active = False
        self._calibration_kind: Any = None
        self._calibration_start_y: Any = None
        self._calibration_x = 0.0
        self._calibration_tick_snap_enabled = True
        self._calibration_tick_snap_radius_px = 25.0
        self._depth_tick_y_positions: list[float] = []
        self._current_frame: Any = np.zeros((100, 120, 3), dtype=np.uint8)
        self._linear_caliper_active = False
        self._syncing_state = False
        self._measurement_label = FakeLabel()
        self._view = FakeView()
        self._calibration_line_item: Any = None
        self._calibration_marker_item: Any = None
        self._calibration_h_guide_start_item: Any = None
        self._calibration_h_guide_end_item: Any = None
        self.mmode = FakeMMode()
        self.doppler = FakeDoppler()
        self.calibration_completed = FakeSignal()
        self.calls: list[str] = []
        self._needs_prompt = False
        self.click: Any = None

    def _clear_linear_caliper(self) -> None:
        self.calls.append("clear_linear")

    def _current_caliper_label(self) -> str:
        return "Dist1"

    def _caliper_pen(self, color: Any) -> Any:
        return pg.mkPen("white")

    def _map_view_event(self, ev: Any) -> Any:
        return self.click

    def _needs_calibration_prompt(self) -> bool:
        return self._needs_prompt

    def _refresh_frame_overlays(self) -> None:
        self.calls.append("overlays")


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


@pytest.fixture()
def controller() -> CalibrationPressController:
    return CalibrationPressController()


def _press(owner: FakeViewer, controller: CalibrationPressController, x: float, y: float) -> bool:
    owner.click = (x, y)
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.LeftButton)
    return controller.handle_mouse_press(owner, ev)


# ── arming ───────────────────────────────────────────────────────────


def test_toggle_clears_when_active(owner: FakeViewer, controller: CalibrationPressController) -> None:
    owner._calibration_active = True
    controller.toggle_caliper(owner)
    assert owner._calibration_active is False


def test_toggle_starts_when_inactive(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.toggle_caliper(owner)
    assert owner._calibration_active is True


def test_start_arms_depth_column(owner: FakeViewer, controller: CalibrationPressController) -> None:
    assert controller.start_caliper(owner) is True
    assert owner.calls == ["clear_linear"]
    assert owner._calibration_kind == "depth"
    assert owner._calibration_active is True
    assert owner._calibration_x == 115.0  # min(w*0.96, w-5) = min(115.2, 115)
    assert owner._calibration_start_y is None
    assert owner._measurement_label.text == tr("viewer.calibration_click_start")


def test_start_without_frame_fails(owner: FakeViewer, controller: CalibrationPressController) -> None:
    owner._current_frame = None
    assert controller.start_caliper(owner) is False


def test_start_snap_collects_ticks(owner: FakeViewer, controller: CalibrationPressController, monkeypatch: Any) -> None:
    monkeypatch.setattr(cp, "find_scale_ticks", lambda frame: [10.0, 60.0])
    controller.start_caliper(owner)
    assert owner._depth_tick_y_positions == [10.0, 60.0]
    owner._calibration_tick_snap_enabled = False
    controller.start_caliper(owner)
    assert owner._depth_tick_y_positions == []


def test_detect_ticks_without_frame(
    owner: FakeViewer, controller: CalibrationPressController, monkeypatch: Any
) -> None:
    monkeypatch.setattr(cp, "find_scale_ticks", lambda frame: [5.0])
    assert controller.detect_ticks(owner) == [5.0]
    owner._current_frame = None
    assert controller.detect_ticks(owner) == []


# ── clearing ─────────────────────────────────────────────────────────


def test_clear_caliper_resets_and_notifies(owner: FakeViewer, controller: CalibrationPressController) -> None:
    owner._calibration_active = True
    owner._calibration_kind = "depth"
    controller.clear_caliper(owner)
    assert owner._calibration_active is False
    assert owner._calibration_start_y is None
    assert owner._calibration_kind is None
    assert owner.mmode.cleared == 1
    assert owner.doppler.cleared == 1
    assert owner._measurement_label.text == "Dist1: —"


def test_clear_caliper_keeps_label_when_linear_active(
    owner: FakeViewer, controller: CalibrationPressController
) -> None:
    owner._linear_caliper_active = True
    controller.clear_caliper(owner)
    assert owner._measurement_label.text == ""


def test_clear_graphics_removes_items(owner: FakeViewer, controller: CalibrationPressController) -> None:
    line = pg.PlotDataItem()
    marker = pg.ScatterPlotItem()
    owner._calibration_line_item = line
    owner._calibration_marker_item = marker
    controller.clear_graphics(owner)
    assert owner._view.removed == [line, marker]
    assert owner._calibration_line_item is None
    assert owner._calibration_marker_item is None


# ── guides ───────────────────────────────────────────────────────────


def test_guides_created_idempotently(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.ensure_horizontal_guides(owner)
    first = (owner._calibration_h_guide_start_item, owner._calibration_h_guide_end_item)
    assert all(item is not None for item in first)
    assert len(owner._view.added) == 2
    controller.ensure_horizontal_guides(owner)
    assert (owner._calibration_h_guide_start_item, owner._calibration_h_guide_end_item) == first
    assert len(owner._view.added) == 2


def test_guides_inactive_is_noop(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.update_horizontal_guides(owner, 50.0)
    assert owner._calibration_h_guide_start_item is None


def test_guides_mmode_time_is_noop(owner: FakeViewer, controller: CalibrationPressController) -> None:
    owner._calibration_active = True
    owner._calibration_start_y = 10.0
    owner._calibration_kind = "mmode_time"
    controller.update_horizontal_guides(owner, 50.0)
    assert owner._calibration_h_guide_start_item is None


def test_guides_empty_when_column_outside_frame(owner: FakeViewer, controller: CalibrationPressController) -> None:
    owner._calibration_active = True
    owner._calibration_start_y = 10.0
    owner._calibration_x = 500.0  # beyond the 120px frame
    controller.update_horizontal_guides(owner, 50.0)
    assert owner._calibration_h_guide_start_item is not None
    assert owner._calibration_h_guide_start_item.xData is None or len(owner._calibration_h_guide_start_item.xData) == 0


def test_guides_draw_two_rows(owner: FakeViewer, controller: CalibrationPressController) -> None:
    owner._calibration_active = True
    owner._calibration_start_y = 10.0
    owner._calibration_x = 100.0
    controller.update_horizontal_guides(owner, 50.0)
    assert list(owner._calibration_h_guide_start_item.xData) == [100.0, 119.0]
    assert list(owner._calibration_h_guide_start_item.yData) == [10.0, 10.0]
    assert list(owner._calibration_h_guide_end_item.yData) == [50.0, 50.0]


# ── press handling ───────────────────────────────────────────────────


def test_press_ignored_when_inactive(owner: FakeViewer, controller: CalibrationPressController) -> None:
    assert _press(owner, controller, 100.0, 50.0) is False


def test_press_ignored_for_right_button(owner: FakeViewer, controller: CalibrationPressController) -> None:
    owner._calibration_active = True
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.RightButton)
    assert controller.handle_mouse_press(owner, ev) is False


def test_press_ignored_when_mapping_fails(owner: FakeViewer, controller: CalibrationPressController) -> None:
    owner._calibration_active = True
    owner.click = None
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.LeftButton)
    assert controller.handle_mouse_press(owner, ev) is False


def test_first_press_sets_snapped_start(
    owner: FakeViewer, controller: CalibrationPressController, monkeypatch: Any
) -> None:
    monkeypatch.setattr(cp, "find_scale_ticks", lambda frame: [10.0, 60.0])
    controller.start_caliper(owner)
    assert _press(owner, controller, 100.0, 13.0) is True
    assert owner._calibration_start_y == 10.0  # snapped within the 25px radius
    assert owner._measurement_label.text == tr("viewer.calibration_click_end")
    assert owner._calibration_line_item is not None
    assert owner.calls == ["clear_linear"]


def test_first_press_spectral_prompts_click_end(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.start_caliper(owner)
    owner._calibration_kind = "spectral"
    assert _press(owner, controller, 100.0, 40.0) is True
    assert owner._measurement_label.text == tr("viewer.spectral_click_end")


def test_second_press_depth_prompts_distance(
    owner: FakeViewer,
    controller: CalibrationPressController,
    monkeypatch: Any,
) -> None:
    controller.start_caliper(owner)
    assert _press(owner, controller, 100.0, 10.0) is True
    emitted: list[Any] = []
    monkeypatch.setattr(QInputDialog, "getDouble", staticmethod(lambda *a, **kw: (3.0, True)))
    monkeypatch.setattr(cp, "spacing_from_known_distance", lambda px, mm: mm / px)
    owner.calibration_completed.emitted = emitted
    assert _press(owner, controller, 100.0, 60.0) is True
    assert emitted == [(0.6,)]  # known 30mm over 50px
    assert "overlays" in owner.calls
    assert owner._calibration_active is False  # prompt cleared the caliper


def test_second_press_spectral_routes_to_doppler(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.start_caliper(owner)
    owner._calibration_kind = "spectral"
    assert _press(owner, controller, 100.0, 10.0) is True
    assert _press(owner, controller, 100.0, 60.0) is True
    assert owner.doppler.spectral_spans == [50.0]
    assert owner.mmode.depth_spans == []


def test_second_press_mmode_depth_routes_to_mmode(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.start_caliper(owner)
    owner._calibration_kind = "mmode_depth"
    assert _press(owner, controller, 100.0, 10.0) is True
    assert _press(owner, controller, 100.0, 60.0) is True
    assert owner.mmode.depth_spans == [50.0]


def test_press_too_short_does_not_prompt(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.start_caliper(owner)
    assert _press(owner, controller, 100.0, 10.0) is True
    assert _press(owner, controller, 100.0, 10.5) is True
    assert owner.doppler.spectral_spans == []
    assert owner.mmode.depth_spans == []


def test_doppler_velocity_snaps_to_grid(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.start_caliper(owner)
    owner._calibration_kind = "doppler_velocity"
    owner.doppler.grid_line_positions = [20.0, 80.0]
    assert _press(owner, controller, 100.0, 24.0) is True
    assert owner._calibration_start_y == 20.0


# ── m-mode time variant ──────────────────────────────────────────────


def test_mmode_time_first_click_marks_start(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.start_caliper(owner)
    owner._calibration_kind = "mmode_time"
    assert _press(owner, controller, 30.0, 50.0) is True
    assert owner.mmode.marked == [30.0]
    assert owner._calibration_start_y == 50.0
    assert owner._calibration_line_item is not None


def test_mmode_time_second_click_prompts_span(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.start_caliper(owner)
    owner._calibration_kind = "mmode_time"
    assert _press(owner, controller, 30.0, 50.0) is True
    assert _press(owner, controller, 90.0, 50.0) is True
    assert owner.mmode.time_spans == [60.0]


def test_mmode_time_short_span_is_ignored(owner: FakeViewer, controller: CalibrationPressController) -> None:
    controller.start_caliper(owner)
    owner._calibration_kind = "mmode_time"
    assert _press(owner, controller, 30.0, 50.0) is True
    assert _press(owner, controller, 30.5, 50.0) is True
    assert owner.mmode.time_spans == []


# ── prompt_distance ──────────────────────────────────────────────────


def test_prompt_cancelled_rearms_when_needed(
    owner: FakeViewer, controller: CalibrationPressController, monkeypatch: Any
) -> None:
    monkeypatch.setattr(QInputDialog, "getDouble", staticmethod(lambda *a, **kw: (0.0, False)))
    owner._needs_prompt = True
    controller.prompt_distance(owner, 40.0)
    assert owner._calibration_active is True  # re-armed
    assert owner.calibration_completed.emitted == []


def test_prompt_accepted_emits_spacing(
    owner: FakeViewer, controller: CalibrationPressController, monkeypatch: Any
) -> None:
    monkeypatch.setattr(QInputDialog, "getDouble", staticmethod(lambda *a, **kw: (2.0, True)))
    monkeypatch.setattr(cp, "spacing_from_known_distance", lambda px, mm: mm / px)
    controller.prompt_distance(owner, 40.0)
    assert owner.calibration_completed.emitted == [(0.5,)]
    assert "overlays" in owner.calls


def test_prompt_suppressed_while_syncing(
    owner: FakeViewer, controller: CalibrationPressController, monkeypatch: Any
) -> None:
    monkeypatch.setattr(QInputDialog, "getDouble", staticmethod(lambda *a, **kw: (2.0, True)))
    monkeypatch.setattr(cp, "spacing_from_known_distance", lambda px, mm: mm / px)
    owner._syncing_state = True
    controller.prompt_distance(owner, 40.0)
    assert owner.calibration_completed.emitted == []
    assert "overlays" not in owner.calls


# ── preview graphics ─────────────────────────────────────────────────


def test_preview_sets_data_at_column(
    owner: FakeViewer, controller: CalibrationPressController, monkeypatch: Any
) -> None:
    set_calls: list[Any] = []
    monkeypatch.setattr(cp.pg, "ScatterPlotItem", _spy_scatter(set_calls))
    owner._calibration_x = 111.0
    controller.update_preview(owner, 10.0, 60.0)
    assert owner._calibration_line_item is not None
    assert list(owner._calibration_line_item.xData) == [111.0, 111.0]
    assert list(owner._calibration_line_item.yData) == [10.0, 60.0]
    assert set_calls == [([111.0, 111.0], [10.0, 60.0])]


def test_mmode_time_preview_sets_horizontal_segment(
    owner: FakeViewer, controller: CalibrationPressController, monkeypatch: Any
) -> None:
    set_calls: list[Any] = []
    monkeypatch.setattr(cp.pg, "ScatterPlotItem", _spy_scatter(set_calls))
    controller.update_mmode_time_preview(owner, 30.0, 90.0, 55.0)
    assert list(owner._calibration_line_item.xData) == [30.0, 90.0]
    assert list(owner._calibration_line_item.yData) == [55.0, 55.0]
    assert set_calls == [([30.0, 90.0], [55.0, 55.0])]


def _spy_scatter(sink: list[Any]) -> type:
    class SpyScatter(pg.ScatterPlotItem):
        def setData(self, *args: Any, **kwargs: Any) -> None:
            if args:
                sink.append(args)
            super().setData(*args, **kwargs)

    return SpyScatter
