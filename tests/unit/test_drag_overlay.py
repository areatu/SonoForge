"""Unit tests for the drag overlay marking and begin/cancel entry points (seam 62).

``presentation.viewer.drag_overlay`` guards the contour node drag against
the editing locks and the contour/point ranges, resolves the tier, clears
the hover, records the session and marks the contour as actively dragged
(painting the tier-locked node highlights when a session is live).
Cancelling ends the overlay, clears the session and the hover.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer import drag_overlay

pytestmark = pytest.mark.gui


class FakeViewer:
    def __init__(self, *, blocked: bool = False, drag_session=None) -> None:
        self.contour_state = SimpleNamespace(visible=[_contour()])
        self._blocked = blocked
        self._drag_session = drag_session
        self._drag_overlay_contour_index = None
        self.events: list[tuple] = []
        self.weights = np.array([0.25, 1.0, 0.25])
        self.highlight_color = "#4caf50"

    def _contour_editing_blocked(self) -> bool:
        return self._blocked

    def _resolve_locked_tier(self, contour_index, grab_index, cursor):
        self.events.append(("tier", contour_index, grab_index, cursor))
        return 2

    def _clear_contour_hover(self) -> None:
        self.events.append(("hover_cleared",))

    def _start_drag_session(self, contour_index, x, y, grab_index, tier) -> None:
        self.events.append(("session", contour_index, x, y, grab_index, tier))

    def _begin_drag_overlay(self, contour_index: int) -> None:
        self.events.append(("overlay", contour_index))

    def _locked_drag_weights(self, contour, grab_index, tier):
        self.events.append(("weights", grab_index, tier, contour))
        return self.weights

    def _rbf_highlight_color(self, _contour) -> str:
        return self.highlight_color

    def _update_contour_node_highlights(self, contour_index, weights, *, color) -> None:
        self.events.append(("highlights", contour_index, weights, color))

    def _end_drag_overlay(self, contour_index: int) -> None:
        self.events.append(("overlay_ended", contour_index))

    def _clear_drag_session(self) -> None:
        self.events.append(("session_cleared",))


def _contour() -> Contour:
    points = [(float(x), 0.0) for x in range(0, 101, 10)]
    return Contour(
        phase="ED",
        view="A4C",
        chamber="LV",
        points=points,
        mitral_annulus=((0.0, 0.0), (100.0, 0.0)),
    )


def test_beginning_the_drag_is_blocked_while_editing_is_locked() -> None:
    v = FakeViewer(blocked=True)
    drag_overlay.begin_contour_node_drag(v, 0, 2, 30.0, 5.0)
    assert v.events == []
    assert v._drag_overlay_contour_index is None


def test_beginning_the_drag_rejects_an_out_of_range_contour_index() -> None:
    v = FakeViewer()
    drag_overlay.begin_contour_node_drag(v, -1, 2, 30.0, 5.0)
    drag_overlay.begin_contour_node_drag(v, 1, 2, 30.0, 5.0)
    assert v.events == []


def test_beginning_the_drag_rejects_an_out_of_range_point_index() -> None:
    v = FakeViewer()
    drag_overlay.begin_contour_node_drag(v, 0, -1, 30.0, 5.0)
    drag_overlay.begin_contour_node_drag(v, 0, 11, 30.0, 5.0)
    assert v.events == []


def test_beginning_the_drag_resolves_the_tier_and_starts_the_session() -> None:
    v = FakeViewer()
    contour = v.contour_state.visible[0]
    drag_overlay.begin_contour_node_drag(v, 0, 2, 30.0, 5.0)
    assert v.events == [
        ("tier", 0, 2, (30.0, 5.0)),
        ("hover_cleared",),
        ("session", 0, contour.points[2][0], contour.points[2][1], 2, 2),
        ("overlay", 0),
    ]


def test_beginning_the_drag_overlay_marks_the_contour_and_paints_the_highlights() -> None:
    v = FakeViewer(drag_session=(0, 20.0, 0.0, 2, 3))
    contour = v.contour_state.visible[0]
    drag_overlay.begin_drag_overlay(v, 0)
    assert v._drag_overlay_contour_index == 0
    assert v.events == [
        ("weights", 2, 3, contour),
        ("highlights", 0, v.weights, "#4caf50"),
    ]


def test_the_drag_overlay_ignores_an_out_of_range_contour() -> None:
    v = FakeViewer()
    drag_overlay.begin_drag_overlay(v, -1)
    drag_overlay.begin_drag_overlay(v, 1)
    assert v._drag_overlay_contour_index is None
    assert v.events == []


def test_the_drag_overlay_without_a_session_marks_but_skips_the_highlights() -> None:
    v = FakeViewer(drag_session=None)
    drag_overlay.begin_drag_overlay(v, 0)
    assert v._drag_overlay_contour_index == 0
    assert v.events == []


def test_ending_the_drag_overlay_clears_the_mark() -> None:
    v = FakeViewer()
    v._drag_overlay_contour_index = 0
    drag_overlay.end_drag_overlay(v, 0)
    assert v._drag_overlay_contour_index is None


def test_cancelling_the_drag_ends_the_overlay_and_clears_the_session_and_hover() -> None:
    v = FakeViewer(drag_session=(0, 20.0, 0.0, 2, 3))
    drag_overlay.cancel_contour_drag(v)
    assert v.events == [
        ("overlay_ended", 0),
        ("session_cleared",),
        ("hover_cleared",),
    ]


def test_cancelling_without_a_session_skips_the_overlay_end() -> None:
    v = FakeViewer(drag_session=None)
    drag_overlay.cancel_contour_drag(v)
    assert v.events == [
        ("session_cleared",),
        ("hover_cleared",),
    ]
