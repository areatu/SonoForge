"""Unit tests for the viewer keyboard dispatch seam.

``KeyboardDispatcher`` owns shortcut matching and dispatch order for the
viewer widget's key events; the widget keeps only thin Qt delegates.
These tests drive the dispatcher with a recording fake and a scripted
shortcut matcher (one integration case uses the real registry matcher),
so the order — label picker, magnifier hold, caliper cancel, vessel PSV,
finish/cancel, delete-selection, debug overlay, zoom, vessel cycle — and
the consumption contract stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent

from echo_personal_tool.presentation.viewer import keyboard_dispatch as kd
from echo_personal_tool.presentation.viewer.keyboard_dispatch import KeyboardDispatcher


class StubEvent:
    """Minimal stand-in for QKeyEvent (auto-repeat + accept tracking)."""

    def __init__(
        self,
        *,
        autorepeat: bool = False,
        event_type: QEvent.Type = QEvent.Type.KeyPress,
    ) -> None:
        self._autorepeat = autorepeat
        self._type = event_type
        self.accepted = False

    def type(self) -> QEvent.Type:
        return self._type

    def isAutoRepeat(self) -> bool:
        return self._autorepeat

    def accept(self) -> None:
        self.accepted = True


class FakeMagnifier:
    def __init__(self) -> None:
        self.enabled = True
        self.held = False
        self.hold_calls: list[bool] = []

    def set_held(self, value: bool) -> None:
        self.held = value
        self.hold_calls.append(value)


class FakeOverlay:
    def __init__(self) -> None:
        self.cycle_active = False
        self.status = "none"
        self.assign_ok = False
        self.moves: list[int] = []
        self.cancelled = False

    def vessel_cycle_selection_active(self) -> bool:
        return self.cycle_active

    def assign_vessel_cycle_psv(self) -> bool:
        return self.assign_ok

    def vessel_status(self) -> str:
        return self.status

    def cancel_vessel_cycle_selection(self) -> None:
        self.cancelled = True

    def move_vessel_cycle(self, step: int) -> bool:
        self.moves.append(step)
        return True


class FakeDoppler:
    def __init__(self) -> None:
        self.overlay = FakeOverlay()
        self.removed = False

    def remove_measurement_at_cursor(self) -> bool:
        return self.removed


class FakeZoom:
    def __init__(self) -> None:
        self.steps: list[int] = []
        self.modes: list[str] = []

    def step_mode(self, steps: int) -> None:
        self.steps.append(steps)

    def set_mode(self, mode: str) -> None:
        self.modes.append(mode)


class FakeGraphics:
    """Stand-in for the graphics view: a stable viewport like Qt returns."""

    def __init__(self) -> None:
        self._viewport = object()

    def viewport(self) -> object:
        return self._viewport


class SimpleContourState:
    freehand_recording = False
    mode_active = False


class FakeViewer:
    """Recording stand-in exposing every hook the dispatcher touches.

    The state the dispatcher reads directly (the caliper-drag flag, the
    graphics view) is mirrored by public helpers so the tests never poke
    underscore attributes on a ``viewer`` receiver.
    """

    def __init__(self) -> None:
        self.magnifier_controller = FakeMagnifier()
        self.doppler = FakeDoppler()
        self.zoom = FakeZoom()
        self.contour_state = SimpleContourState()
        self.calls: list[tuple[str, ...]] = []
        self.label_picker_visible = False
        self.label_picker_handles_key = False
        self._caliper_drag_active = False
        self.vessel_available = False
        self.caliper_delete_ok = False
        self._graphics: Any = None
        self.visible = True
        self.text_input_focus = False
        self._vessel_tools_controller = SimpleNamespace(
            restore_average_label=lambda: self.calls.append(("vessel_label_restore",)),
            update_cycle_selection_label=lambda: self.calls.append(("vessel_cycle_label",)),
        )

    # -- test helpers over dispatcher-owned hooks ----------------------------
    def begin_caliper_drag(self) -> None:
        self._caliper_drag_active = True

    def show_with_graphics(self) -> FakeGraphics:
        self._graphics = FakeGraphics()
        return self._graphics

    # -- label picker --------------------------------------------------------
    def is_label_picker_visible(self) -> bool:
        return self.label_picker_visible

    def handle_label_picker_key(self, event: object) -> bool:
        return self.label_picker_handles_key

    # -- tools / vessel ------------------------------------------------------
    def _finish_caliper_node_drag(self, *, cancel: bool) -> None:
        self.calls.append(("caliper_cancel", str(cancel)))

    def is_vessel_available(self) -> bool:
        return self.vessel_available

    def start_vessel_psv(self) -> None:
        self.calls.append(("vessel_psv",))

    def accept_vessel_measurement(self) -> None:
        self.calls.append(("vessel_accept",))

    def clear_vessel_measurement(self) -> None:
        self.calls.append(("vessel_clear",))

    def _finish_active_freehand_contour(self) -> bool:
        return False

    # -- selection / overlays -------------------------------------------------
    def _delete_selected_caliper(self) -> bool:
        return self.caliper_delete_ok

    def toggle_debug_overlay(self) -> None:
        self.calls.append(("debug_overlay",))

    # -- app-level relay hooks ------------------------------------------------
    def isVisible(self) -> bool:
        return self.visible

    def _text_input_has_focus(self) -> bool:
        return self.text_input_focus

    def _scene_pos_under_cursor(self) -> object:
        return object()

    def keyPressEvent(self, event: object) -> None:
        self.calls.append(("key_press_relayed",))

    def keyReleaseEvent(self, event: object) -> None:
        self.calls.append(("key_release_relayed",))


@pytest.fixture()
def viewer() -> FakeViewer:
    return FakeViewer()


@pytest.fixture()
def dispatcher(viewer: FakeViewer) -> KeyboardDispatcher:
    return KeyboardDispatcher(viewer)


@pytest.fixture()
def match(monkeypatch: pytest.MonkeyPatch):
    """Install a scripted ``event_matches_shortcut`` inside the dispatcher."""

    def install(mapping: dict[str, bool]) -> list[str]:
        seen: list[str] = []

        def fake_match(event: object, shortcut_id: str, **_: object) -> bool:
            seen.append(shortcut_id)
            return mapping.get(shortcut_id, False)

        monkeypatch.setattr(kd, "event_matches_shortcut", fake_match)
        return seen

    return install


def test_label_picker_key_is_consumed_first(match, viewer, dispatcher) -> None:
    viewer.label_picker_visible = True
    viewer.label_picker_handles_key = True
    event = StubEvent()
    assert dispatcher.press(event) is True
    assert event.accepted is False
    assert viewer.calls == []


def test_magnifier_hold_press_then_release(match, viewer, dispatcher) -> None:
    match({"magnifier_hold": True})
    press = StubEvent()
    assert dispatcher.press(press) is True
    assert press.accepted is True
    assert viewer.magnifier_controller.hold_calls == [True]
    release = StubEvent(event_type=QEvent.Type.KeyRelease)
    assert dispatcher.release(release) is True
    assert viewer.magnifier_controller.hold_calls == [True, False]


def test_magnifier_hold_ignores_auto_repeat(match, viewer, dispatcher) -> None:
    match({"magnifier_hold": True})
    event = StubEvent(autorepeat=True)
    assert dispatcher.press(event) is False
    assert viewer.magnifier_controller.hold_calls == []
    assert event.accepted is False


def test_magnifier_hold_requires_enabled_controller(match, viewer, dispatcher) -> None:
    match({"magnifier_hold": True})
    viewer.magnifier_controller.enabled = False
    assert dispatcher.press(StubEvent()) is False
    assert viewer.magnifier_controller.hold_calls == []


def test_cancel_tool_finishes_caliper_drag_first(match, viewer, dispatcher) -> None:
    match({"cancel_tool": True})
    viewer.begin_caliper_drag()
    viewer.doppler.overlay.status = "done"
    event = StubEvent()
    assert dispatcher.press(event) is True
    assert viewer.calls == [("caliper_cancel", "True")]
    assert event.accepted is True


def test_cancel_tool_clears_vessel_measurement(match, viewer, dispatcher) -> None:
    match({"cancel_tool": True})
    viewer.doppler.overlay.status = "done"
    event = StubEvent()
    assert dispatcher.press(event) is True
    assert viewer.calls == [("vessel_clear",)]
    assert event.accepted is True


def test_cancel_tool_cancels_cycle_selection(match, viewer, dispatcher) -> None:
    match({"cancel_tool": True})
    viewer.doppler.overlay.cycle_active = True
    assert dispatcher.press(StubEvent()) is True
    assert viewer.doppler.overlay.cancelled is True
    assert viewer.calls == [("vessel_label_restore",)]


def test_vessel_psv_starts_only_when_available(match, viewer, dispatcher) -> None:
    match({"vessel_psv": True})
    assert dispatcher.press(StubEvent()) is False
    viewer.vessel_available = True
    assert dispatcher.press(StubEvent()) is True
    assert viewer.calls == [("vessel_psv",)]


def test_finish_tool_accepts_cycle_selection(match, viewer, dispatcher) -> None:
    match({"finish_tool": True})
    viewer.doppler.overlay.cycle_active = True
    viewer.doppler.overlay.assign_ok = True
    assert dispatcher.press(StubEvent()) is True
    assert viewer.calls == [("vessel_accept",)]


def test_delete_selection_prefers_doppler_then_caliper(match, viewer, dispatcher) -> None:
    match({"delete_selection": True})
    viewer.doppler.removed = True
    assert dispatcher.press(StubEvent()) is True
    viewer.doppler.removed = False
    viewer.caliper_delete_ok = True
    assert dispatcher.press(StubEvent()) is True
    assert viewer.calls == []


def test_debug_overlay_and_zoom_steps(match, viewer, dispatcher) -> None:
    match({"debug_overlay": True})
    assert dispatcher.press(StubEvent()) is True
    match({"zoom_in": True})
    assert dispatcher.press(StubEvent()) is True
    match({"zoom_out": True})
    assert dispatcher.press(StubEvent()) is True
    match({"zoom_fit": True})
    assert dispatcher.press(StubEvent()) is True
    assert viewer.calls == [("debug_overlay",)]
    assert viewer.zoom.steps == [1, -1]
    assert viewer.zoom.modes == ["fit"]


def test_vessel_cycle_steps_prev_and_next(match, viewer, dispatcher) -> None:
    match({"vessel_previous_cycle": True})
    assert dispatcher.press(StubEvent()) is False
    viewer.doppler.overlay.cycle_active = True
    assert dispatcher.press(StubEvent()) is True
    match({"vessel_next_cycle": True})
    assert dispatcher.press(StubEvent()) is True
    assert viewer.doppler.overlay.moves == [-1, 1]
    assert viewer.calls == [("vessel_cycle_label",), ("vessel_cycle_label",)]


def test_unmatched_press_falls_through(match, viewer, dispatcher) -> None:
    match({})
    event = StubEvent()
    assert dispatcher.press(event) is False
    assert event.accepted is False
    assert viewer.calls == []


def test_magnifier_hold_wins_over_later_actions(match, viewer, dispatcher) -> None:
    match({"magnifier_hold": True, "zoom_in": True, "cancel_tool": True})
    assert dispatcher.press(StubEvent()) is True
    assert viewer.magnifier_controller.hold_calls == [True]
    assert viewer.zoom.steps == []
    assert viewer.calls == []


def test_app_key_event_relays_press_when_focus_is_elsewhere(match, viewer, dispatcher) -> None:
    match({"magnifier_hold": True})
    viewer.show_with_graphics()
    event = StubEvent()
    assert dispatcher.app_key_event(object(), event) is True
    assert viewer.calls == [("key_press_relayed",)]


def test_app_key_event_ignores_graphics_and_release_without_hold(match, viewer, dispatcher) -> None:
    match({"magnifier_hold": True})
    graphics = viewer.show_with_graphics()
    assert dispatcher.app_key_event(graphics, StubEvent()) is False
    assert dispatcher.app_key_event(graphics.viewport(), StubEvent()) is False
    release = StubEvent(event_type=QEvent.Type.KeyRelease)
    assert dispatcher.app_key_event(object(), release) is False
    viewer.magnifier_controller.held = True
    release = StubEvent(event_type=QEvent.Type.KeyRelease)
    assert dispatcher.app_key_event(object(), release) is True
    assert viewer.calls == [("key_release_relayed",)]


def test_app_key_event_requires_visible_viewer_with_graphics(match, viewer, dispatcher) -> None:
    match({"magnifier_hold": True})
    assert dispatcher.app_key_event(object(), StubEvent()) is False
    viewer.show_with_graphics()
    viewer.visible = False
    assert dispatcher.app_key_event(object(), StubEvent()) is False
    viewer.visible = True
    viewer.text_input_focus = True
    assert dispatcher.app_key_event(object(), StubEvent()) is False


def test_real_registry_matches_hold_z_and_forbids_ctrl(qtbot) -> None:  # noqa: ARG001
    """Integration: the real registry matcher routes plain Z, rejects Ctrl+Z."""
    viewer = FakeViewer()
    dispatcher = KeyboardDispatcher(viewer)
    plain = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Z, Qt.KeyboardModifier.NoModifier)
    assert dispatcher.press(plain) is True
    assert viewer.magnifier_controller.hold_calls == [True]
    with_ctrl = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert dispatcher.press(with_ctrl) is False
    assert viewer.magnifier_controller.hold_calls == [True]
    release = QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Z, Qt.KeyboardModifier.NoModifier)
    assert dispatcher.release(release) is True
    assert viewer.magnifier_controller.hold_calls == [True, False]
