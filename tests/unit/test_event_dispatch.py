"""Unit tests for the graphics event dispatch seam.

``viewer.event_dispatch.dispatch_graphics_event`` owns the eventFilter
body for events on the graphics view; the widget keeps a thin delegate.
These tests drive the dispatcher with a recording fake viewer and stub
events, so the consumption order — loupe click, freehand rollback, point
naming, radial gesture, save menu, hover/loupe follow, drag release, key
forwarding — and the fall-through contract stay pinned.
"""

from __future__ import annotations

from typing import Any

import pytest
from PySide6.QtCore import QEvent, QPointF, Qt

from echo_personal_tool.presentation.viewer import event_dispatch as ed
from echo_personal_tool.presentation.viewer.event_dispatch import dispatch_graphics_event


class StubEvent:
    """Minimal QKeyEvent/QMouseEvent stand-in with accept tracking."""

    def __init__(
        self,
        event_type: QEvent.Type,
        *,
        button: Qt.MouseButton | None = None,
        position: QPointF | None = None,
        global_position: QPointF | None = None,
        accepted: bool = True,
    ) -> None:
        self._type = event_type
        self._button = button
        self._accepted = accepted
        # Qt exposes position()/globalPosition() as *methods* on mouse
        # events and not at all on key events — mirror that.
        if position is not None:
            self.position = lambda: position  # type: ignore[method-assign]
        if global_position is not None:
            self.globalPosition = lambda: global_position  # type: ignore[method-assign]

    def type(self) -> QEvent.Type:
        return self._type

    def button(self) -> Qt.MouseButton:
        assert self._button is not None
        return self._button

    def isAccepted(self) -> bool:
        return self._accepted


class FakeZoom:
    def __init__(self) -> None:
        self.loupe_active = False
        self.click_result = False
        self.click_events: list[Any] = []

    def loupe_click(self, event: Any) -> bool:
        self.click_events.append(event)
        return self.click_result


class FakeMagnifier:
    def __init__(self) -> None:
        self.lens = None
        self.held = False
        self.persistent_active = False


class FakeRadial:
    def __init__(self) -> None:
        self.gesture_active = False
        self.press_result = False
        self.move_result = False
        self.release_result = False
        self.calls: list[str] = []

    def on_right_press(self, pos: Any) -> bool:
        self.calls.append("press")
        return self.press_result

    def on_pointer_move(self, pos: Any) -> bool:
        self.calls.append("move")
        return self.move_result

    def on_right_release(self, pos: Any) -> bool:
        self.calls.append("release")
        return self.release_result


class SimpleContourState:
    mode_active = False
    freehand_recording = False


class FakeViewer:
    """Recording stand-in exposing every hook the dispatcher touches."""

    def __init__(self) -> None:
        self.zoom = FakeZoom()
        self.magnifier_controller = FakeMagnifier()
        self.radial_controller: FakeRadial | None = None
        self.contour_state = SimpleContourState()
        self._drag_session = None
        self.calls: list[tuple[str, ...]] = []
        self.rollback_result = False
        self.offer_result = False

    def rollback_freehand_segment(self) -> bool:
        self.calls.append(("rollback",))
        return self.rollback_result

    def _show_save_context_menu(self, event: Any) -> None:
        self.calls.append(("save_menu",))

    def _handle_contour_hover_at_global(self, pos: Any) -> None:
        self.calls.append(("hover",))

    def _update_magnifier_loupe(self, scene_pos: Any) -> None:
        self.calls.append(("loupe_move", scene_pos))

    def _position_hint_bar(self) -> None:
        self.calls.append(("hint_bar",))

    def _handle_contour_drag_release_from_global(self, pos: Any) -> None:
        self.calls.append(("drag_release",))

    def keyPressEvent(self, event: Any) -> None:
        self.calls.append(("key_press",))

    def keyReleaseEvent(self, event: Any) -> None:
        self.calls.append(("key_release",))


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def press(button: Qt.MouseButton = Qt.MouseButton.LeftButton, **kw: Any) -> StubEvent:
    """A mouse press: Qt mouse events always carry globalPosition()."""
    kw.setdefault("global_position", QPointF(0, 0))
    return StubEvent(QEvent.Type.MouseButtonPress, button=button, **kw)


def move_event(**kw: Any) -> StubEvent:
    """A mouse move: Qt mouse events always carry globalPosition()."""
    kw.setdefault("global_position", QPointF(0, 0))
    return StubEvent(QEvent.Type.MouseMove, **kw)


def test_loupe_armed_consumes_left_press(owner: FakeViewer) -> None:
    owner.zoom.loupe_active = True
    owner.zoom.click_result = True
    event = press(position=QPointF(1, 2))
    assert dispatch_graphics_event(owner, object(), event) is True
    assert owner.zoom.click_events == [event]
    assert owner.calls == []


def test_loupe_declined_left_press_falls_through(owner: FakeViewer) -> None:
    owner.zoom.loupe_active = True
    assert dispatch_graphics_event(owner, object(), press()) is False
    assert owner.calls == []


def test_right_press_rollback_consumes(owner: FakeViewer) -> None:
    owner.rollback_result = True
    assert dispatch_graphics_event(owner, object(), press(Qt.MouseButton.RightButton)) is True
    assert owner.calls == [("rollback",)]


def test_right_press_offer_point_consumes(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ed, "offer_point", lambda host, pos: True)
    assert dispatch_graphics_event(owner, object(), press(Qt.MouseButton.RightButton)) is True
    assert owner.calls == [("rollback",)]


def test_right_press_starts_radial_gesture(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ed, "offer_point", lambda host, pos: False)
    owner.radial_controller = FakeRadial()
    owner.radial_controller.press_result = True
    assert dispatch_graphics_event(owner, object(), press(Qt.MouseButton.RightButton)) is True
    assert owner.radial_controller.calls == ["press"]
    assert owner.calls == [("rollback",)]


def test_right_press_radial_blocked_by_contour_mode_reaches_save_menu(owner: FakeViewer) -> None:
    owner.radial_controller = FakeRadial()
    owner.radial_controller.press_result = True
    owner.contour_state.mode_active = True
    assert dispatch_graphics_event(owner, object(), press(Qt.MouseButton.RightButton)) is True
    assert owner.radial_controller.calls == []
    assert owner.calls[-1] == ("save_menu",)


def test_right_press_without_radial_reaches_save_menu(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ed, "offer_point", lambda host, pos: False)
    assert dispatch_graphics_event(owner, object(), press(Qt.MouseButton.RightButton)) is True
    assert owner.calls == [("rollback",), ("save_menu",)]


def test_left_press_without_loupe_is_not_consumed(owner: FakeViewer) -> None:
    assert dispatch_graphics_event(owner, object(), press()) is False
    assert owner.calls == []


def test_move_radial_gesture_consumes(owner: FakeViewer) -> None:
    owner.radial_controller = FakeRadial()
    owner.radial_controller.gesture_active = True
    owner.radial_controller.move_result = True
    event = move_event(global_position=QPointF(3, 4))
    assert dispatch_graphics_event(owner, object(), event) is True
    assert owner.radial_controller.calls == ["move"]
    assert owner.calls == []


def test_move_without_drag_session_hovers(owner: FakeViewer) -> None:
    event = move_event(global_position=QPointF(3, 4))
    assert dispatch_graphics_event(owner, object(), event) is False
    assert owner.calls == [("hover",)]


def test_move_skips_hover_during_drag_session(owner: FakeViewer) -> None:
    owner._drag_session = (0, 1.0, 1.0, 0, 1)
    event = move_event(global_position=QPointF(3, 4))
    assert dispatch_graphics_event(owner, object(), event) is False
    assert owner.calls == []


def test_move_held_loupe_follows_cursor(owner: FakeViewer) -> None:
    lens = object()
    owner.magnifier_controller.lens = lens
    owner.magnifier_controller.held = True

    class Graphics:
        def mapToScene(self, point: Any) -> str:
            return f"scene@{point}"

    owner._graphics = Graphics()
    event = move_event(position=QPointF(5, 6))
    dispatch_graphics_event(owner, object(), event)
    assert owner.calls[0] == ("hover",)
    assert owner.calls[1][0] == "loupe_move"
    assert str(owner.calls[1][1]).startswith("scene@PySide6.QtCore.QPoint")


def test_move_persistent_loupe_also_follows(owner: FakeViewer) -> None:
    class Graphics:
        def mapToScene(self, point: Any) -> str:
            return "scene"

    owner._graphics = Graphics()
    owner.magnifier_controller.lens = object()
    owner.magnifier_controller.persistent_active = True
    event = move_event(position=QPointF(5, 6))
    dispatch_graphics_event(owner, object(), event)
    assert [c[0] for c in owner.calls if c[0] == "loupe_move"] == ["loupe_move"]


def test_resize_repositions_hint_bar_and_falls_through(owner: FakeViewer) -> None:
    assert dispatch_graphics_event(owner, object(), StubEvent(QEvent.Type.Resize)) is False
    assert owner.calls == [("hint_bar",)]


def test_left_release_during_drag_finalizes(owner: FakeViewer) -> None:
    owner._drag_session = (0, 1.0, 1.0, 0, 1)
    event = StubEvent(
        QEvent.Type.MouseButtonRelease,
        button=Qt.MouseButton.LeftButton,
        global_position=QPointF(7, 8),
    )
    assert dispatch_graphics_event(owner, object(), event) is False
    assert owner.calls == [("drag_release",)]


def test_right_release_ends_radial_gesture(owner: FakeViewer) -> None:
    owner.radial_controller = FakeRadial()
    owner.radial_controller.release_result = True
    event = StubEvent(
        QEvent.Type.MouseButtonRelease,
        button=Qt.MouseButton.RightButton,
        global_position=QPointF(7, 8),
    )
    assert dispatch_graphics_event(owner, object(), event) is True
    assert owner.radial_controller.calls == ["release"]


def test_key_press_forwarding_returns_acceptance(owner: FakeViewer) -> None:
    consumed = StubEvent(QEvent.Type.KeyPress, accepted=True)
    assert dispatch_graphics_event(owner, object(), consumed) is True
    assert owner.calls == [("key_press",)]
    rejected = StubEvent(QEvent.Type.KeyPress, accepted=False)
    assert dispatch_graphics_event(owner, object(), rejected) is False
    assert owner.calls == [("key_press",), ("key_press",)]


def test_key_release_forwarding_returns_acceptance(owner: FakeViewer) -> None:
    assert dispatch_graphics_event(owner, object(), StubEvent(QEvent.Type.KeyRelease)) is True
    assert owner.calls == [("key_release",)]


def test_unrelated_event_type_falls_through(owner: FakeViewer) -> None:
    assert dispatch_graphics_event(owner, object(), StubEvent(QEvent.Type.Close)) is False
    assert owner.calls == []
