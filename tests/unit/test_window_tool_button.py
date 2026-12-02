"""Unit tests for the tool-button dispatch (seam 94).

``presentation.window.tool_button`` is the one entry of both views: a
measurement button carries its catalogue payload into the measurement
action sink (with the freehand/plain area-tool mode handling and the
last-contour-button memory); a mode button calls the handler its own
shortcut is bound to.  Unknown ids are logged and ignored.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.window import tool_button

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeWindow:
    def __init__(self, *, area_tool_mode="click", handlers=None) -> None:
        self.log: list = []
        self._viewer = SimpleNamespace(set_area_tool_mode=_recorder(self.log, "set_area_tool_mode"))
        self._user_preferences = SimpleNamespace(area_tool_mode=area_tool_mode)
        self._last_contour_button = "tool.area"
        self._on_measure_action = _recorder(self.log, "_on_measure_action")
        self._sync_tool_button_active = _recorder(self.log, "_sync_tool_button_active")
        self._prepared_draw = SimpleNamespace(cancel=_recorder(self.log, "prepared_cancel"))
        self._handlers = handlers or {}

    def _tool_button_handlers(self):
        return self._handlers


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    state: dict = {}

    def fake_spec(button_id):
        return state.get("spec")

    def fake_payload(spec):
        return state.get("payload")

    monkeypatch.setattr(tool_button.tool_buttons, "tool_button_spec", fake_spec)
    monkeypatch.setattr(tool_button.tool_buttons, "payload", fake_payload)
    logged: list = []
    monkeypatch.setattr(tool_button.logger, "warning", lambda *a, **kw: logged.append(a))
    return SimpleNamespace(state=state, logged=logged)


def test_an_unknown_button_is_logged_and_ignored(_patch) -> None:
    w = FakeWindow()
    _patch.state["spec"] = None
    tool_button.on_tool_button_requested(w, "nope")
    assert w.log == []
    assert _patch.logged == [("unknown tool button: %s", "nope")]


def test_a_measurement_button_dispatches_the_payload(_patch) -> None:
    w = FakeWindow()
    _patch.state["spec"] = SimpleNamespace(id="caliper", ref=None)
    _patch.state["payload"] = SimpleNamespace(action="A", view="V", phase="P", extra="E")
    tool_button.on_tool_button_requested(w, "caliper")
    assert ("_on_measure_action", ("A", "V", "P", "E"), {}) in w.log
    assert ("_sync_tool_button_active", (), {}) in w.log


def test_the_freehand_pair_arms_stroke_mode_without_touching_prefs(_patch) -> None:
    w = FakeWindow()
    _patch.state["spec"] = SimpleNamespace(id="freehand_area", ref=None)
    _patch.state["payload"] = SimpleNamespace(action="A", view="V", phase="P", extra=None)
    tool_button.on_tool_button_requested(w, "freehand_area")
    assert ("set_area_tool_mode", ("freehand",), {}) in w.log
    assert w._last_contour_button == "freehand_area"


def test_the_plain_pair_restores_the_stored_preference(_patch) -> None:
    w = FakeWindow(area_tool_mode="drag")
    _patch.state["spec"] = SimpleNamespace(id="tool.volume", ref=None)
    _patch.state["payload"] = SimpleNamespace(action="A", view="V", phase="P", extra=None)
    tool_button.on_tool_button_requested(w, "tool.volume")
    assert ("set_area_tool_mode", ("drag",), {}) in w.log
    assert w._last_contour_button == "tool.volume"


def test_a_non_contour_measurement_button_keeps_the_last_contour_button(_patch) -> None:
    w = FakeWindow()
    _patch.state["spec"] = SimpleNamespace(id="caliper", ref=None)
    _patch.state["payload"] = SimpleNamespace(action="A", view="V", phase="P", extra=None)
    tool_button.on_tool_button_requested(w, "caliper")
    assert w._last_contour_button is None


def test_a_mode_button_calls_its_bound_handler(_patch) -> None:
    calls: list = []
    w = FakeWindow(handlers={"vti_trace": lambda: calls.append("vti")})
    _patch.state["spec"] = SimpleNamespace(id="vti_trace", ref="vti_trace")
    _patch.state["payload"] = None
    tool_button.on_tool_button_requested(w, "vti_trace")
    assert calls == ["vti"]
    assert ("prepared_cancel", (), {}) in w.log
    assert ("_sync_tool_button_active", (), {}) in w.log


def test_a_mode_button_without_a_handler_is_logged(_patch) -> None:
    w = FakeWindow()
    _patch.state["spec"] = SimpleNamespace(id="ghost", ref="ghost")
    _patch.state["payload"] = None
    tool_button.on_tool_button_requested(w, "ghost")
    assert w.log == []
    assert _patch.logged == [("tool button %s has no handler", "ghost")]
