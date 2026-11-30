"""Unit tests for the contour hover target and zone press (seam 48).

``presentation.viewer.contour_hover`` picks the grab candidate nearest to the
cursor (arc-distance winner over the visible contours, RBF tiers) and turns a
left press inside the zone into a drag session start.  Real domain geometry
(nearest point, RBF tiers); the drag machinery is faked.
"""

from __future__ import annotations

import numpy as np
import pytest
from PySide6.QtCore import Qt

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer.contour_hover import (
    compute_hover_target,
    handle_contour_zone_press,
    update_contour_hover,
)

pytestmark = pytest.mark.gui

LMB = Qt.MouseButton.LeftButton
RMB = Qt.MouseButton.RightButton


class FakeState:
    def __init__(self, contours: list[Contour]) -> None:
        self.visible = contours


class FakeViewer:
    def __init__(self, contours: list[Contour], *, blocked: bool = False) -> None:
        self.contour_state = FakeState(contours)
        self._blocked = blocked
        self._drag_session = None
        self._view_metrics_for_rbf = lambda: (100.0, 800.0)
        self._pinned_indices_for_contour = lambda _c: frozenset()
        self._contour_editing_blocked = lambda: self._blocked
        self.zone_sessions: list[tuple] = []
        self.overlays: list[int] = []
        self._zone_drag_active = False
        self._hover_contour_index = None
        self._hover_grab_index = None
        self._hover_tier = None
        self.cursors: list = []

    def _map_view_event(self, ev):
        return self.cursors.pop(0) if self.cursors else None

    def _start_drag_session(self, contour_index, x, y, grab_index, tier) -> None:
        self.zone_sessions.append((contour_index, x, y, grab_index, tier))

    def _begin_drag_overlay(self, contour_index: int) -> None:
        self.overlays.append(contour_index)


def _line_contour(y: float = 0.0, x0: float = 0.0, x1: float = 100.0) -> Contour:
    points = [(float(x), y) for x in range(int(x0), int(x1) + 1, 10)]
    return Contour(phase="ED", view="A4C", chamber="LV", points=points, mitral_annulus=((x0, y), (x1, y)))


def _far_contour() -> Contour:
    return _line_contour(y=500.0)


class FakeEv:
    def __init__(self, button) -> None:
        self._button = button

    def button(self):
        return self._button


def test_hover_needs_visible_contours() -> None:
    v = FakeViewer([])
    assert compute_hover_target(v, (5.0, 5.0)) is None


def test_hover_refuses_while_editing_is_blocked() -> None:
    v = FakeViewer([_line_contour()], blocked=True)
    assert compute_hover_target(v, (5.0, 0.0)) is None


def test_hover_skips_tiny_contours_and_picks_the_near_one() -> None:
    tiny = Contour(phase="ED", view="A4C", chamber="LV", points=[(1.0, 1.0)])
    near = _line_contour(y=0.0)
    far = _far_contour()
    v = FakeViewer([tiny, far, near])
    target = compute_hover_target(v, (50.0, 3.0))
    assert target is not None
    contour_index, grab_index, weights, tier = target
    assert contour_index == 2  # the near line, not the far one, not the 1-point one
    assert grab_index == 5  # point (50.0, 0.0)
    assert isinstance(weights, np.ndarray)
    assert weights.shape == (len(near.points),)
    assert tier >= 1


def test_hover_far_off_the_arc_is_none() -> None:
    v = FakeViewer([_line_contour()])
    assert compute_hover_target(v, (50.0, 400.0)) is None


def test_zone_press_requires_the_left_button() -> None:
    v = FakeViewer([_line_contour()])
    assert handle_contour_zone_press(v, FakeEv(RMB)) is False
    assert v.zone_sessions == []


def test_zone_press_refuses_when_blocked_or_dragging() -> None:
    v = FakeViewer([_line_contour()], blocked=True)
    v.cursors = [(50.0, 1.0)]
    assert handle_contour_zone_press(v, FakeEv(LMB)) is False
    v2 = FakeViewer([_line_contour()])
    v2._drag_session = object()
    v2.cursors = [(50.0, 1.0)]
    assert handle_contour_zone_press(v2, FakeEv(LMB)) is False


def test_zone_press_refuses_without_a_mapped_cursor() -> None:
    v = FakeViewer([_line_contour()])
    assert handle_contour_zone_press(v, FakeEv(LMB)) is False  # no cursor queued


def test_zone_press_starts_the_session_and_records_the_hover_triple() -> None:
    v = FakeViewer([_line_contour()])
    v.cursors = [(50.0, 1.0)]
    assert handle_contour_zone_press(v, FakeEv(LMB)) is True
    assert len(v.zone_sessions) == 1
    contour_index, x, y, grab_index, tier = v.zone_sessions[0]
    assert (contour_index, x, y) == (0, 50.0, 1.0)
    assert grab_index == 5
    assert tier >= 1
    assert v.overlays == [0]
    assert v._zone_drag_active is True
    assert (v._hover_contour_index, v._hover_grab_index) == (0, 5)
    assert v._hover_tier == tier


def test_zone_press_without_a_target_does_not_start() -> None:
    v = FakeViewer([_far_contour()])
    v.cursors = [(50.0, 1.0)]  # near nothing
    assert handle_contour_zone_press(v, FakeEv(LMB)) is False
    assert v.zone_sessions == []
    assert v._zone_drag_active is False


class HighlightViewer(FakeViewer):
    """Adds the highlight surface update_contour_hover touches."""

    def __init__(self, contours, *, blocked: bool = False) -> None:
        super().__init__(contours, blocked=blocked)
        self.cleared_hover = 0
        self.cleared_highlights: list[int] = []
        self.highlight_calls: list[tuple] = []
        self.colors: list[str] = []

    def _clear_contour_hover(self) -> None:
        self.cleared_hover += 1

    def _clear_contour_node_highlights(self, contour_index: int) -> None:
        self.cleared_highlights.append(contour_index)

    def _update_contour_node_highlights(self, contour_index, weights, *, color: str) -> None:
        self.highlight_calls.append((contour_index, tuple(weights)))
        self.colors.append(color)

    def _rbf_highlight_color(self, contour) -> str:
        return "#ffaa00"


def test_hover_update_without_a_target_clears_the_highlights() -> None:
    v = HighlightViewer([_far_contour()])
    assert update_contour_hover(v, (50.0, 1.0)) is False
    assert v.cleared_hover == 1


def test_hover_update_highlights_the_nearest_contour() -> None:
    near = _line_contour(y=0.0)
    v = HighlightViewer([near])
    assert update_contour_hover(v, (50.0, 1.0)) is True
    assert v._hover_contour_index == 0
    assert v._hover_grab_index == 5
    assert v.colors == ["#ffaa00"]
    ((contour_index, weights),) = v.highlight_calls
    assert contour_index == 0
    assert len(weights) == len(near.points)


def test_hover_update_clears_the_previous_contour_highlights() -> None:
    near = _line_contour(y=0.0)
    other = _line_contour(y=60.0)
    v = HighlightViewer([near, other])
    v._hover_contour_index = 1  # previously hovering the other contour
    assert update_contour_hover(v, (50.0, 1.0)) is True
    assert v.cleared_highlights == [1]
    assert v._hover_contour_index == 0


def test_hover_update_keeps_highlights_on_the_same_contour() -> None:
    near = _line_contour(y=0.0)
    v = HighlightViewer([near])
    v._hover_contour_index = 0  # already hovering this contour
    assert update_contour_hover(v, (60.0, 1.0)) is True
    assert v.cleared_highlights == []  # no clear-then-redraw flicker
