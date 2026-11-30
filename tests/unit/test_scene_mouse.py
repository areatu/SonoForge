"""Unit tests for the scene mouse-move routing (seam 60).

``presentation.viewer.scene_mouse.handle_scene_mouse_moved`` serves every
pointer-following feature in priority order; the first active mode consumes
the event.  A scripted fake viewer records which handler ran; the Qt mouse
buttons are replaced at the module namespace so the left-button branches are
reachable without a real press.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPointF, Qt

from echo_personal_tool.presentation.viewer import scene_mouse
from echo_personal_tool.presentation.viewer.scene_mouse import handle_scene_mouse_moved

pytestmark = pytest.mark.gui

LMB = Qt.MouseButton.LeftButton
NO_BUTTONS = Qt.MouseButton.NoButton


class FakeApp:
    buttons_value = NO_BUTTONS

    @staticmethod
    def mouseButtons() -> int:
        return FakeApp.buttons_value


class FakeMapped:
    def __init__(self, x: float, y: float) -> None:
        self._x, self._y = x, y

    def x(self) -> float:
        return self._x

    def y(self) -> float:
        return self._y


class FakeState:
    def __init__(self) -> None:
        self.freehand_recording = False
        self.mode_active = False
        self.freehand_points: list[tuple[float, float]] = []


def _viewer(**kw) -> SimpleNamespace:
    v = SimpleNamespace()
    v.crosshair_moves: list[tuple] = []
    v.loupe_moves: list = []
    v.interval_moves: list[float] = []
    v._view = SimpleNamespace(mapSceneToView=lambda pos: FakeMapped(kw.get("view_x", 40.0), kw.get("view_y", 50.0)))
    v._update_measurement_crosshair = lambda x, y: v.crosshair_moves.append((x, y))
    v._update_magnifier_loupe = lambda pos: v.loupe_moves.append(pos)
    v.doppler = SimpleNamespace(
        update_interval_preview=lambda x: v.interval_moves.append(x),
        grid_line_positions=kw.get("grid_lines", []),
    )
    v._calibration_active = bool(kw.get("calibration", False))
    v._calibration_kind = kw.get("calibration_kind", "doppler_velocity")
    v._current_frame = kw.get("frame", np_frame())
    v.mmode = SimpleNamespace(time_start_x=kw.get("time_start_x"))
    v._calibration_start_y = kw.get("start_y")
    v.mode_previews: list[tuple] = []
    v._update_mmode_time_preview = lambda a, b, y: v.mode_previews.append(("mmode", a, b, y))
    v.calib_previews: list[tuple] = []
    v.guides: list[float] = []
    v._update_calibration_preview = lambda a, b: v.calib_previews.append((a, b))
    v._update_calibration_horizontal_guides = lambda y: v.guides.append(y)
    v._depth_tick_y_positions = kw.get("ticks", [10.0, 50.0, 90.0])
    v._calibration_tick_snap_radius_px = kw.get("snap_radius", 12.0)
    v._linear_caliper_active = bool(kw.get("linear", False))
    v._linear_caliper_start = kw.get("linear_start")
    v._comparison_state = SimpleNamespace(kind=kw.get("comparison_kind", ""))
    v.linear_ends: list[tuple] = []
    v._constrain_linear_endpoint = lambda start, end, label=None: (end[0], end[1])
    v._update_linear_caliper_preview = lambda s, e: v.linear_ends.append(("preview", e))
    v._update_linear_caliper_label_preview = lambda s, e: v.linear_ends.append(("label", e))
    v._caliper_drag_active = bool(kw.get("caliper_drag", False))
    v.caliper_drags: list[tuple] = []
    v._apply_caliper_node_drag = lambda x, y: v.caliper_drags.append((x, y))
    v.contour_state = FakeState()
    v.distances: list[float] = []
    v._distance = lambda a, b: ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
    v.previews = 0
    v._update_freehand_preview = lambda: v.previews.__class__(v.previews + 1)
    preview_counter = [0]

    def _preview() -> None:
        preview_counter[0] += 1

    v._update_freehand_preview = _preview
    v.preview_counter = preview_counter
    v.blocked = bool(kw.get("blocked", False))
    v._contour_editing_blocked = lambda: v.blocked
    v.hover_cleared = 0
    v._clear_contour_hover = lambda: v.hover_cleared.__class__(v.hover_cleared + 1)
    clear_counter = [0]

    def _clear() -> None:
        clear_counter[0] += 1

    v._clear_contour_hover = _clear
    v.clear_counter = clear_counter
    v._drag_session = kw.get("drag_session")
    v.rbf_steps: list[tuple] = []
    v._apply_rbf_drag_step = lambda ci, x, y, *, grab_index: v.rbf_steps.append((ci, x, y, grab_index))
    v.hover_updates: list[tuple] = []
    v._update_contour_hover = lambda cursor: v.hover_updates.append(cursor)
    return v


def np_frame(h: int = 100, w: int = 200):
    import numpy as np

    return np.zeros((h, w), dtype=np.uint8)


@pytest.fixture(autouse=True)
def _fake_app(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(scene_mouse, "QApplication", FakeApp)
    FakeApp.buttons_value = NO_BUTTONS
    yield
    FakeApp.buttons_value = NO_BUTTONS


def _scene_pos():
    return QPointF(30.0, 40.0)


def test_the_always_on_features_run_first() -> None:
    v = _viewer()
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.crosshair_moves == [(40.0, 50.0)]
    assert len(v.loupe_moves) == 1
    assert v.interval_moves == [40.0]


def test_mmode_time_calibration_consumes_the_event() -> None:
    v = _viewer(calibration=True, calibration_kind="mmode_time", time_start_x=10.0, start_y=5.0)
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.mode_previews == [("mmode", 10.0, 40.0, 5.0)]
    assert v.calib_previews == []


def test_mmode_time_without_a_start_previews_a_point() -> None:
    v = _viewer(calibration=True, calibration_kind="mmode_time", time_start_x=None)
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.mode_previews == [("mmode", 40.0, 40.0, 50.0)]


def test_velocity_calibration_snaps_to_the_doppler_grid() -> None:
    v = _viewer(calibration=True, calibration_kind="doppler_velocity", grid_lines=[50.0], start_y=48.0)
    handle_scene_mouse_moved(v, _scene_pos())
    ((a, b),) = v.calib_previews
    assert b == 50.0  # snapped onto the single grid line
    assert v.guides == [50.0]


def test_depth_calibration_uses_the_depth_ticks() -> None:
    v = _viewer(calibration=True, calibration_kind="mmode_depth", start_y=None)
    handle_scene_mouse_moved(v, _scene_pos())
    ((a, b),) = v.calib_previews
    assert a == b == 50.0  # snapped to the nearest depth tick
    assert v.guides == [50.0]


def test_the_linear_caliper_preview_runs_with_a_start() -> None:
    v = _viewer(linear=True, linear_start=(10.0, 10.0), comparison_kind="Dx")
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.linear_ends == [("preview", (40.0, 50.0)), ("label", (40.0, 50.0))]


def test_the_linear_branch_ignores_moves_without_a_start() -> None:
    v = _viewer(linear=True, linear_start=None)
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.linear_ends == []


def test_the_caliper_node_drag_consumes_the_event_with_lmb() -> None:
    FakeApp.buttons_value = LMB
    v = _viewer(caliper_drag=True)
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.caliper_drags == [(40.0, 50.0)]


def test_the_caliper_node_drag_needs_the_left_button() -> None:
    v = _viewer(caliper_drag=True)
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.caliper_drags == []


def test_the_freehand_branch_records_spaced_samples() -> None:
    FakeApp.buttons_value = LMB
    v = _viewer()
    v.contour_state.freehand_recording = True
    v.contour_state.mode_active = True
    v.contour_state.freehand_points = [(0.0, 0.0)]
    handle_scene_mouse_moved(v, _scene_pos())  # 40 units away → recorded
    assert v.contour_state.freehand_points == [(0.0, 0.0), (40.0, 50.0)]
    assert v.preview_counter == [1]


def test_the_freehand_branch_skips_close_samples() -> None:
    FakeApp.buttons_value = LMB
    v = _viewer(view_x=1.0, view_y=1.0)
    v.contour_state.freehand_recording = True
    v.contour_state.mode_active = True
    v.contour_state.freehand_points = [(0.0, 0.0)]
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.contour_state.freehand_points == [(0.0, 0.0)]  # within the 8-unit spacing
    assert v.preview_counter == [0]


def test_a_long_freehand_stroke_is_decimated() -> None:
    FakeApp.buttons_value = LMB
    v = _viewer(view_x=5000.0, view_y=5000.0)
    state = v.contour_state
    state.freehand_recording = True
    state.mode_active = True
    state.freehand_points = [(float(i), 0.0) for i in range(202)]
    handle_scene_mouse_moved(v, _scene_pos())
    assert len(state.freehand_points) == 102  # 202 decimated to 101 + the new sample


def test_a_blocked_viewer_clears_the_hover() -> None:
    v = _viewer(blocked=True)
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.clear_counter == [1]
    assert v.hover_updates == []


def test_the_drag_session_applies_an_rbf_step_with_lmb() -> None:
    FakeApp.buttons_value = LMB
    v = _viewer(drag_session=(2, 0.0, 0.0, 5, 3))
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.rbf_steps == [(2, 40.0, 50.0, 5)]


def test_the_drag_session_needs_the_left_button() -> None:
    v = _viewer(drag_session=(2, 0.0, 0.0, 5, 3))
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.rbf_steps == []


def test_the_default_route_updates_the_hover() -> None:
    v = _viewer()
    handle_scene_mouse_moved(v, _scene_pos())
    assert v.hover_updates == [(40.0, 50.0)]
