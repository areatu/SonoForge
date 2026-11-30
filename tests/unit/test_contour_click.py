"""Unit tests for the contour click pipeline (seam 42).

``presentation.viewer.contour_click`` routes a click while a contour draw is
armed: landmark stages place points, polygon clicks add points (with magnetic
snap), a repeat click in one spot or a click on the first point finishes, and
the right button undoes the last point.  Pure fakes — no QApplication needed.
"""

from __future__ import annotations

import math
from time import monotonic
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt

from echo_personal_tool.presentation.viewer.contour_click import (
    handle_contour_click,
    handle_contour_mouse_click,
    is_close_first_point_click,
    is_duplicate_point,
    is_repeat_click,
)

pytestmark = pytest.mark.gui

LMB = Qt.MouseButton.LeftButton
RMB = Qt.MouseButton.RightButton
MMB = Qt.MouseButton.MiddleButton


class FakeContourState:
    def __init__(self) -> None:
        self.mode_active = True
        self.stage = "polygon"
        self.mode_kind = "closed"
        self.active_mitral_septal = None
        self.active_mitral_annulus = None
        self.active_apex_landmark = None
        self.active_arc_points: list[tuple[float, float]] = []
        self.freehand_recording = False
        self.freehand_open_arc = False
        self.area_tool_mode = "click"
        self.freehand_points: list[tuple[float, float]] = []
        self.first_point_screen = None
        self.last_point_screen = None
        self.last_click_screen = None
        self.last_click_ms = None
        self.remembered: list = []

    def remember_click(self, point) -> None:
        self.remembered.append(point)
        self.last_click_screen = point
        self.last_click_ms = monotonic() * 1000.0


class FakePoint:
    def __init__(self, x: float, y: float) -> None:
        self._x, self._y = x, y

    def x(self) -> float:
        return self._x

    def y(self) -> float:
        return self._y


class FakeEv:
    def __init__(self, button, scene=(100.0, 120.0), qt_double: bool = False) -> None:
        self._button = button
        self._scene = scene
        self._double = qt_double
        self.accepted = 0

    def button(self):
        return self._button

    def double(self) -> bool:
        return self._double

    def accept(self) -> None:
        self.accepted += 1

    def scenePos(self) -> FakePoint:
        return FakePoint(*self._scene)


class FakeViewer:
    def __init__(self) -> None:
        self.contour_state = FakeContourState()
        self._active_contour_item = object()
        self._magnetic_snap_enabled = False
        self.updated = 0
        self.chord_shown = 0
        self.previews_updated = 0
        self.progress_labels = 0
        self.finished_freehand = 0
        self.finished_contours = 0
        self.undo_result = False
        self.point_placed: list[int] = []
        self.model_finished: list = []
        self.manual_finished: list = []
        self.edge_map = None
        self._magnifier_controller = SimpleNamespace(notify_point_placed=lambda: self.point_placed.append(1))
        self._view = SimpleNamespace(mapSceneToView=lambda scene: FakePoint(scene.x(), scene.y()))

    def _update_active_contour_item(self) -> None:
        self.updated += 1

    def _update_freehand_preview(self) -> None:
        self.previews_updated += 1

    def _update_planimeter_progress_label(self) -> None:
        self.progress_labels += 1

    def _show_active_ma_chord(self) -> None:
        self.chord_shown += 1

    def _finish_model_contour(self, *, apex) -> bool:
        self.model_finished.append(apex)
        return True

    def _finish_manual_contour(self, *, apex) -> bool:
        self.manual_finished.append(apex)
        return self.manual_finished_ok

    manual_finished_ok = True

    def _finish_active_freehand_contour(self) -> None:
        self.finished_freehand += 1

    def finish_contour(self) -> bool:
        self.finished_contours += 1
        return True

    def _undo_last_contour_point(self) -> bool:
        return self.undo_result

    def _is_unassisted_freehand_trace(self) -> bool:
        return False

    def get_edge_map(self):
        return self.edge_map

    def _event_screen_point(self, ev) -> tuple[float, float]:
        return (ev._scene[0], ev._scene[1])

    def _distance(self, a, b) -> float:
        return math.hypot(a[0] - b[0], a[1] - b[1])

    def handle_contour_click(self, point) -> bool:
        return handle_contour_click(self, point)


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_a_click_without_an_active_draw_is_refused(owner: FakeViewer) -> None:
    owner.contour_state.mode_active = False
    assert handle_contour_click(owner, (5.0, 5.0)) is False


def test_the_septal_click_arms_the_lateral_stage(owner: FakeViewer) -> None:
    owner.contour_state.stage = "ma_septal"
    assert handle_contour_click(owner, (3.0, 4.0)) is True
    assert owner.contour_state.active_mitral_septal == (3.0, 4.0)
    assert owner.contour_state.stage == "ma_lateral"


def test_the_lateral_click_builds_the_annulus(owner: FakeViewer) -> None:
    owner.contour_state.stage = "ma_lateral"
    owner.contour_state.active_mitral_septal = (1.0, 1.0)
    assert handle_contour_click(owner, (9.0, 2.0)) is True
    assert owner.contour_state.active_mitral_annulus == ((1.0, 1.0), (9.0, 2.0))
    assert owner.chord_shown == 1
    assert owner.contour_state.stage == "apex"


def test_the_lateral_click_needs_the_septal_point(owner: FakeViewer) -> None:
    owner.contour_state.stage = "ma_lateral"
    assert handle_contour_click(owner, (9.0, 2.0)) is False


def test_the_apex_click_finishes_a_model_contour(owner: FakeViewer) -> None:
    owner.contour_state.stage = "apex"
    owner.contour_state.mode_kind = "model"
    assert handle_contour_click(owner, (7.0, 7.0)) is True
    assert owner.model_finished == [(7.0, 7.0)]
    assert owner.manual_finished == []


def test_an_unfinished_apex_keeps_the_stage(owner: FakeViewer) -> None:
    owner.contour_state.stage = "apex"
    owner.contour_state.mode_kind = "manual"
    owner.manual_finished_ok = False
    handle_contour_click(owner, (7.0, 7.0))
    assert owner.contour_state.stage == "apex"


def test_the_arc_stage_appends_points(owner: FakeViewer) -> None:
    owner.contour_state.stage = "arc"
    assert handle_contour_click(owner, (2.0, 3.0)) is True
    assert owner.contour_state.active_arc_points == [(2.0, 3.0)]


def test_the_polygon_click_snaps_to_the_edge_map(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    owner.contour_state.stage = "polygon"
    owner.contour_state.active_arc_points = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    owner._magnetic_snap_enabled = True
    owner.edge_map = object()
    monkeypatch.setattr(
        "echo_personal_tool.domain.services.contour_edge_snap.snap_magnetic_point",
        lambda edge_map, x, y, normal: (x + 1.0, y),
    )
    handle_contour_click(owner, (0.0, 9.0))
    assert owner.contour_state.active_arc_points[-1] == (1.0, 9.0)
    assert owner.updated == 1


def test_a_polygon_without_an_edge_map_skips_the_snap(owner: FakeViewer) -> None:
    owner.contour_state.stage = "polygon"
    owner.contour_state.active_arc_points = [(0.0, 0.0)] * 4 + [(1.0, 1.0)]
    owner._magnetic_snap_enabled = True
    assert handle_contour_click(owner, (2.0, 2.0)) is True
    assert owner.contour_state.active_arc_points[-1] == (2.0, 2.0)


def test_an_inactive_draw_refuses_the_mouse_click(owner: FakeViewer) -> None:
    owner.contour_state.mode_active = False
    assert handle_contour_mouse_click(owner, FakeEv(LMB)) is False


def test_the_right_button_undoes_the_last_point(owner: FakeViewer) -> None:
    ev = FakeEv(RMB)
    owner.undo_result = True
    assert handle_contour_mouse_click(owner, ev) is True
    assert ev.accepted == 1
    owner.undo_result = False
    assert handle_contour_mouse_click(owner, FakeEv(RMB)) is False


def test_a_middle_click_is_not_a_contour_click(owner: FakeViewer) -> None:
    assert handle_contour_mouse_click(owner, FakeEv(MMB)) is False


def test_a_landmark_left_click_remembers_and_routes(owner: FakeViewer) -> None:
    owner.contour_state.stage = "ma_septal"
    ev = FakeEv(LMB, scene=(30.0, 40.0))
    assert handle_contour_mouse_click(owner, ev) is True
    assert ev.accepted == 1
    assert owner.point_placed == [1]
    assert owner.contour_state.remembered == [(30.0, 40.0)]
    assert owner.contour_state.active_mitral_septal == (30.0, 40.0)


def test_an_open_arc_click_drops_a_node(owner: FakeViewer) -> None:
    owner.contour_state.freehand_recording = True
    owner.contour_state.freehand_open_arc = True
    ev = FakeEv(LMB, scene=(10.0, 10.0))
    assert handle_contour_mouse_click(owner, ev) is True
    assert owner.contour_state.freehand_points == [(10.0, 10.0)]
    assert owner.previews_updated == 1


def test_a_repeat_click_finishes_the_freehand_trace(owner: FakeViewer) -> None:
    owner.contour_state.freehand_recording = True
    owner.contour_state.freehand_open_arc = True
    owner.contour_state.freehand_points = [(1.0, 1.0), (2.0, 2.0), (3.0, 3.0)]
    owner.contour_state.remember_click((10.0, 10.0))  # same spot, just now
    assert handle_contour_mouse_click(owner, FakeEv(LMB, scene=(10.0, 10.0))) is True
    assert owner.finished_freehand == 1


def test_a_click_on_the_first_polygon_point_closes_it(owner: FakeViewer) -> None:
    owner.contour_state.stage = "polygon"
    owner.contour_state.active_arc_points = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]
    owner.contour_state.first_point_screen = (100.0, 120.0)
    assert handle_contour_mouse_click(owner, FakeEv(LMB, scene=(104.0, 122.0))) is True
    assert owner.finished_contours == 1


def test_a_duplicate_polygon_point_is_only_remembered(owner: FakeViewer) -> None:
    owner.contour_state.stage = "polygon"
    owner.contour_state.active_arc_points = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]
    owner.contour_state.last_point_screen = (100.0, 120.0)
    assert handle_contour_mouse_click(owner, FakeEv(LMB, scene=(100.0, 120.0))) is True
    assert len(owner.contour_state.active_arc_points) == 3  # unchanged
    assert owner.contour_state.remembered == [(100.0, 120.0)]


def test_the_first_polygon_click_records_the_first_point(owner: FakeViewer) -> None:
    owner.contour_state.stage = "polygon"
    ev = FakeEv(LMB, scene=(15.0, 25.0))
    assert handle_contour_mouse_click(owner, ev) is True
    assert owner.contour_state.first_point_screen == (15.0, 25.0)
    assert owner.contour_state.last_point_screen == (15.0, 25.0)
    assert owner.contour_state.active_arc_points == [(15.0, 25.0)]


def test_is_repeat_click_needs_a_reference_click() -> None:
    state = FakeContourState()
    v = SimpleNamespace(contour_state=state)
    assert is_repeat_click(v, (5.0, 5.0), qt_double=True) is False
    state.remember_click((5.0, 5.0))
    assert is_repeat_click(v, (5.0, 5.0), qt_double=True) is True
    assert is_repeat_click(v, (500.0, 500.0), qt_double=True) is False


def test_is_close_first_point_click_needs_three_points() -> None:
    state = FakeContourState()
    state.first_point_screen = (0.0, 0.0)
    v = SimpleNamespace(contour_state=state)
    assert is_close_first_point_click(v, (1.0, 1.0)) is False  # no points yet
    state.active_arc_points = [(0.0, 0.0), (9.0, 0.0), (9.0, 9.0)]
    assert is_close_first_point_click(v, (2.0, 2.0)) is True
    assert is_close_first_point_click(v, (50.0, 50.0)) is False


def test_is_duplicate_point_checks_view_and_screen() -> None:
    state = FakeContourState()
    state.active_arc_points = [(5.0, 5.0)]
    v = SimpleNamespace(contour_state=state)
    assert is_duplicate_point(v, (5.2, 5.2), None) is True
    assert is_duplicate_point(v, (50.0, 50.0), None) is False
    state.last_point_screen = (100.0, 100.0)
    assert is_duplicate_point(v, (50.0, 50.0), (100.2, 100.2)) is True
    assert is_duplicate_point(v, (50.0, 50.0), (150.0, 150.0)) is False


def test_undo_pops_the_freehand_stroke_and_refreshes_the_preview(owner: FakeViewer) -> None:
    from echo_personal_tool.presentation.viewer.contour_click import undo_last_contour_point

    owner.contour_state.freehand_recording = True
    owner.contour_state.freehand_points = [(1.0, 1.0), (2.0, 2.0)]
    assert undo_last_contour_point(owner) is True
    assert owner.contour_state.freehand_points == [(1.0, 1.0)]
    assert owner.previews_updated == 1


def test_undo_pops_the_polygon_point_and_resets_the_closing_state(owner: FakeViewer) -> None:
    from echo_personal_tool.presentation.viewer.contour_click import undo_last_contour_point

    owner.contour_state.stage = "polygon"
    owner.contour_state.active_arc_points = [(0.0, 0.0), (10.0, 0.0)]
    owner.contour_state.last_point_screen = (10.0, 0.0)
    assert undo_last_contour_point(owner) is True
    assert owner.contour_state.active_arc_points == [(0.0, 0.0)]
    assert owner.contour_state.last_point_screen is None
    assert owner.updated == 1


def test_undo_of_the_first_polygon_point_clears_the_close_anchor(owner: FakeViewer) -> None:
    from echo_personal_tool.presentation.viewer.contour_click import undo_last_contour_point

    owner.contour_state.stage = "polygon"
    owner.contour_state.active_arc_points = [(0.0, 0.0)]
    owner.contour_state.first_point_screen = (0.0, 0.0)
    assert undo_last_contour_point(owner) is True
    assert owner.contour_state.first_point_screen is None


def test_undo_without_points_is_refused(owner: FakeViewer) -> None:
    from echo_personal_tool.presentation.viewer.contour_click import undo_last_contour_point

    assert undo_last_contour_point(owner) is False
