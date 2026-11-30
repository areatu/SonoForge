"""Unit tests for the drag move gating and the release handlers (seam 64).

``presentation.viewer.drag_release`` accepts left-button moves only for a
live zone drag, finalizes the grabbed contour point at the resolved cursor
on release, cancels the drag when the cursor cannot be resolved, handles
the release from a global position (mouse left the viewport), and routes
the zone release through the plain release once the zone guards pass.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt

from echo_personal_tool.presentation.viewer import drag_release

pytestmark = pytest.mark.gui

LMB = Qt.MouseButton.LeftButton
RMB = Qt.MouseButton.RightButton


class FakeViewer:
    def __init__(self, *, zone: bool = False, drag_session=None, cursor=None) -> None:
        self._zone_drag_active = zone
        self._drag_session = drag_session
        self._cursor = cursor
        self.events: list[tuple] = []

    def _map_view_event(self, ev):
        self.events.append(("map", ev))
        return self._cursor

    def _cursor_from_global(self, global_pos):
        self.events.append(("global", global_pos))
        return self._cursor

    def _cancel_contour_drag(self) -> None:
        self.events.append(("cancel",))

    def _finalize_contour_point_drag(self, contour_index, grab_index, x, y) -> None:
        self.events.append(("finalize", contour_index, grab_index, x, y))

    def _handle_contour_drag_release(self, ev) -> bool:
        self.events.append(("plain_release", ev))
        return True


class FakeEv:
    def __init__(self, button) -> None:
        self._button = button

    def button(self):
        return self._button


SESSION = (0, 20.0, 30.0, 2, 3)


def test_the_zone_drag_ignores_moves_without_a_live_session() -> None:
    assert drag_release.handle_contour_zone_drag(FakeViewer(zone=False, drag_session=SESSION), FakeEv(LMB)) is False
    assert drag_release.handle_contour_zone_drag(FakeViewer(zone=True, drag_session=None), FakeEv(LMB)) is False


def test_the_zone_drag_needs_the_left_button() -> None:
    v = FakeViewer(zone=True, drag_session=SESSION)
    assert drag_release.handle_contour_zone_drag(v, FakeEv(RMB)) is False


def test_the_zone_drag_accepts_a_left_button_move() -> None:
    v = FakeViewer(zone=True, drag_session=SESSION)
    assert drag_release.handle_contour_zone_drag(v, FakeEv(LMB)) is True


def test_the_release_ignores_events_without_a_live_session() -> None:
    v = FakeViewer(drag_session=None, cursor=(55.0, 65.0))
    assert drag_release.handle_contour_drag_release(v, FakeEv(LMB)) is False
    assert v.events == []


def test_the_release_needs_the_left_button() -> None:
    v = FakeViewer(drag_session=SESSION, cursor=(55.0, 65.0))
    assert drag_release.handle_contour_drag_release(v, FakeEv(RMB)) is False
    assert v.events == []


def test_the_release_finalizes_the_grabbed_point_at_the_cursor() -> None:
    v = FakeViewer(drag_session=SESSION, cursor=(55.0, 65.0))
    ev = FakeEv(LMB)
    assert drag_release.handle_contour_drag_release(v, ev) is True
    assert v.events == [("map", ev), ("finalize", 0, 2, 55.0, 65.0)]


def test_the_release_cancels_when_the_cursor_cannot_be_resolved() -> None:
    v = FakeViewer(drag_session=SESSION, cursor=None)
    ev = FakeEv(LMB)
    assert drag_release.handle_contour_drag_release(v, ev) is True
    assert v.events == [("map", ev), ("cancel",)]


def test_the_global_release_is_ignored_without_a_live_session() -> None:
    v = FakeViewer(drag_session=None, cursor=(12.0, 34.0))
    drag_release.handle_contour_drag_release_from_global(v, "gp")
    assert v.events == []


def test_the_global_release_finalizes_through_the_cursor_resolver() -> None:
    v = FakeViewer(drag_session=SESSION, cursor=(12.0, 34.0))
    drag_release.handle_contour_drag_release_from_global(v, "gp")
    assert v.events == [("global", "gp"), ("finalize", 0, 2, 12.0, 34.0)]


def test_the_global_release_cancels_when_the_cursor_is_unresolvable() -> None:
    v = FakeViewer(drag_session=SESSION, cursor=None)
    drag_release.handle_contour_drag_release_from_global(v, "gp")
    assert v.events == [("global", "gp"), ("cancel",)]


def test_the_zone_release_guards_then_delegates_to_the_plain_release() -> None:
    inactive = FakeViewer(zone=False, drag_session=SESSION)
    assert drag_release.handle_contour_zone_release(inactive, FakeEv(LMB)) is False
    assert inactive.events == []

    active = FakeViewer(zone=True, drag_session=SESSION)
    ev = FakeEv(LMB)
    assert drag_release.handle_contour_zone_release(active, ev) is True
    assert active.events == [("plain_release", ev)]
