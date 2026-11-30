"""Unit tests for the frame-wheel navigation (seam 24).

``presentation.viewer.wheel_navigation.handle_wheel`` routes one wheel tick:
Ctrl+scroll goes to the viewport zoom, plain scroll queues one frame step
(honouring the transport's pending debounced index and wrapping at the ends).
The fake viewer mirrors the duck-typed surface the real widget exposes
(``_current_state``, ``zoom``, ``transport``); the events mirror the historical
``_WheelEvent`` fakes (``angleDelta``, no ``modifiers`` attribute).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import QPoint, Qt

from echo_personal_tool.presentation.viewer.wheel_navigation import handle_wheel


class WheelEvent:
    """Duck-typed Qt wheel event: ``angleDelta`` only, no ``modifiers``."""

    def __init__(self, delta_y: int) -> None:
        self.accepted = False
        self._delta_y = delta_y

    def angleDelta(self) -> QPoint:
        return QPoint(0, self._delta_y)

    def accept(self) -> None:
        self.accepted = True


class ModifiedWheelEvent(WheelEvent):
    """A real Qt wheel event also exposes ``modifiers``."""

    def __init__(self, delta_y: int, modifiers: Qt.KeyboardModifier) -> None:
        super().__init__(delta_y)
        self._modifiers = modifiers

    def modifiers(self) -> Qt.KeyboardModifier:
        return self._modifiers


class LegacyWheelEvent:
    """The oldest fake shape: a bare ``delta()`` instead of ``angleDelta``."""

    def __init__(self, delta_y: int) -> None:
        self.accepted = False
        self._delta_y = delta_y

    def delta(self) -> int:
        return self._delta_y

    def accept(self) -> None:
        self.accepted = True


class FakeTransport:
    """The transport surface the wheel uses; ``pending_scroll_index`` is a property."""

    def __init__(self, owner: FakeViewer) -> None:
        self._owner = owner
        self.queued: list[int] = []

    @property
    def pending_scroll_index(self) -> int | None:
        return self._owner._pending

    def queue_scroll(self, index: int) -> None:
        self.queued.append(index)


class FakeViewer:
    def __init__(self, total_frames: int = 10, current: int = 0) -> None:
        self._current_state = SimpleNamespace(
            total_frames=total_frames,
            current_frame_index=current,
        )
        self._pending: int | None = None
        self.transport = FakeTransport(self)
        self.zoom_ctrl_calls: list[tuple] = []
        self.zoom = SimpleNamespace(
            handle_ctrl_wheel=lambda ev, delta_y: self.zoom_ctrl_calls.append((ev, delta_y)) or True,
        )


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_no_state_leaves_the_event_unhandled() -> None:
    v = FakeViewer()
    v._current_state = None
    assert handle_wheel(v, WheelEvent(120)) is False


def test_an_event_without_delta_is_not_a_wheel_event(owner: FakeViewer) -> None:
    assert handle_wheel(owner, object()) is False


def test_a_zero_delta_is_ignored(owner: FakeViewer) -> None:
    assert handle_wheel(owner, WheelEvent(0)) is False


def test_ctrl_wheel_goes_to_the_zoom(owner: FakeViewer) -> None:
    ev = ModifiedWheelEvent(120, Qt.KeyboardModifier.ControlModifier)
    assert handle_wheel(owner, ev) is True
    assert owner.zoom_ctrl_calls == [(ev, 120)]
    assert owner.transport.queued == []


def test_plain_wheel_without_modifiers_attribute_navigates(owner: FakeViewer) -> None:
    assert handle_wheel(owner, WheelEvent(-120)) is True
    assert owner.zoom_ctrl_calls == []
    assert owner.transport.queued == [1]


def test_single_frame_clip_does_not_navigate() -> None:
    v = FakeViewer(total_frames=1)
    assert handle_wheel(v, WheelEvent(-120)) is False


def test_scroll_down_steps_forward(owner: FakeViewer) -> None:
    owner._current_state.current_frame_index = 3
    ev = WheelEvent(-120)
    assert handle_wheel(owner, ev) is True
    assert owner.transport.queued == [4]
    assert ev.accepted is True


def test_scroll_up_steps_backward(owner: FakeViewer) -> None:
    owner._current_state.current_frame_index = 3
    assert handle_wheel(owner, WheelEvent(120)) is True
    assert owner.transport.queued == [2]


def test_navigation_wraps_at_both_ends(owner: FakeViewer) -> None:
    assert handle_wheel(owner, WheelEvent(120)) is True
    assert owner.transport.queued == [9]
    v = FakeViewer(total_frames=10, current=9)
    assert handle_wheel(v, WheelEvent(-120)) is True
    assert v.transport.queued == [0]


def test_pending_debounced_index_wins_over_the_current_frame(owner: FakeViewer) -> None:
    owner._pending = 5
    assert handle_wheel(owner, WheelEvent(-120)) is True
    assert owner.transport.queued == [6]


def test_a_pending_index_is_used_even_when_it_differs_from_the_state(owner: FakeViewer) -> None:
    owner._pending = 9
    assert handle_wheel(owner, WheelEvent(120)) is True
    assert owner.transport.queued == [8]


def test_the_event_is_accepted_when_consumed(owner: FakeViewer) -> None:
    ev = WheelEvent(-120)
    assert handle_wheel(owner, ev) is True
    assert ev.accepted is True


def test_an_unconsumed_event_is_not_accepted(owner: FakeViewer) -> None:
    ev = WheelEvent(0)
    assert handle_wheel(owner, ev) is False
    assert ev.accepted is False


def test_legacy_delta_events_navigate_too(owner: FakeViewer) -> None:
    assert handle_wheel(owner, LegacyWheelEvent(-120)) is True
    assert owner.transport.queued == [1]
