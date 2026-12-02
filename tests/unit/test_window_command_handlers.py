"""Unit tests for the command-catalogue dispatch table (seam 89).

``presentation.window.command_handlers`` maps every catalogue action id
to a handler of the window: direct methods for the requests, wrapped
calls for the free-function dialogs and the tool buttons, and the user
session actions routed through the coordinator free functions.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import echo_personal_tool.presentation.window.command_handlers as handlers_module
from echo_personal_tool.presentation.window import command_handlers

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeWindow:
    def __init__(self) -> None:
        self.log: list = []
        self._open_folder = _recorder(self.log, "open_folder")
        self._open_orthanc_dialog = _recorder(self.log, "open_orthanc_dialog")
        self._open_empty_tab_shortcut = _recorder(self.log, "open_empty_tab_shortcut")
        self._show_user_preferences = _recorder(self.log, "show_user_preferences")
        self._show_layout_menu = _recorder(self.log, "show_layout_menu")
        self._open_calculators = _recorder(self.log, "open_calculators")
        self._show_references = _recorder(self.log, "show_references")
        self._show_help = _recorder(self.log, "show_help")
        self._open_user_guide = _recorder(self.log, "open_user_guide")
        self._show_about = _recorder(self.log, "show_about")
        self._on_caliper_requested = _recorder(self.log, "on_caliper_requested")
        self._on_tool_button_requested = _recorder(self.log, "on_tool_button_requested")
        self._on_heart_rate_requested = _recorder(self.log, "on_heart_rate_requested")
        self._on_calibration_requested = _recorder(self.log, "on_calibration_requested")
        self._on_doppler_calibration_requested = _recorder(self.log, "on_doppler_calibration_requested")
        self._on_reset_measurements_requested = _recorder(self.log, "on_reset_measurements_requested")
        self._on_multiview_button = _recorder(self.log, "on_multiview_button")
        self.toggle_focus_mode = _recorder(self.log, "toggle_focus_mode")
        self._presenter = SimpleNamespace(toggle=_recorder(self.log, "presenter.toggle"))
        self.close = _recorder(self.log, "close")


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    calls: list = []

    def fake(name, module_name=None):
        target = handlers_module if module_name is None else __import__(module_name, fromlist=["x"])
        result = lambda w: calls.append((name, w))  # noqa: E731
        monkeypatch.setattr(target, name, result)
        return result

    fakes = {
        "show_key_images": fake("show_key_images"),
        "show_doppler_repeats": fake("show_doppler_repeats"),
        "open_previous_study_comparison": fake("open_previous_study_comparison"),
        "open_window_users": fake("open_window_users"),
        "switch_window_user": fake("switch_window_user"),
        "lock_window_session": fake("lock_window_session"),
    }
    return SimpleNamespace(calls=calls, fakes=fakes)


def test_every_catalogue_action_has_a_handler(_patch) -> None:
    from echo_personal_tool.presentation.command_catalog import COMMANDS

    w = FakeWindow()
    handlers = command_handlers.command_handlers(w)
    missing = sorted(command.action for command in COMMANDS if command.action not in handlers)
    assert missing == []


def test_the_dialog_commands_call_the_free_functions(_patch) -> None:
    w = FakeWindow()
    handlers = command_handlers.command_handlers(w)
    handlers["key_images"]()
    handlers["compare_previous"]()
    handlers["doppler_repeats"]()
    assert _patch.calls == [
        ("show_key_images", w),
        ("open_previous_study_comparison", w),
        ("show_doppler_repeats", w),
    ]


def test_the_user_session_commands_route_through_the_coordinator(_patch) -> None:
    w = FakeWindow()
    handlers = command_handlers.command_handlers(w)
    handlers["users"]()
    handlers["switch_user"]()
    handlers["lock_session"]()
    assert _patch.calls == [
        ("open_window_users", w),
        ("switch_window_user", w),
        ("lock_window_session", w),
    ]


def test_the_tool_buttons_carry_their_action_ids(_patch) -> None:
    w = FakeWindow()
    handlers = command_handlers.command_handlers(w)
    handlers["tool_spline_area"]()
    handlers["tool_spline_volume"]()
    handlers["tool_manual_contour"]()
    handlers["tool_model_contour"]()
    handlers["tool_vti_trace"]()
    handlers["tool_doppler_interval"]()
    handlers["tool_auto_segment"]()
    requested = [e[1][0] for e in w.log if e[0] == "on_tool_button_requested"]
    assert requested == [
        "tool.area",
        "tool.volume",
        "manual_contour",
        "model_contour",
        "vti_trace",
        "doppler_interval",
        "auto_segment",
    ]


def test_the_direct_method_commands(_patch) -> None:
    w = FakeWindow()
    handlers = command_handlers.command_handlers(w)
    assert handlers["open_folder"] == w._open_folder
    assert handlers["load_server"] == w._open_orthanc_dialog
    assert handlers["new_tab"] == w._open_empty_tab_shortcut
    assert handlers["settings"] == w._show_user_preferences
    assert handlers["layout"] == w._show_layout_menu
    assert handlers["open_calculators"] == w._open_calculators
    assert handlers["references"] == w._show_references
    assert handlers["help"] == w._show_help
    assert handlers["guide"] == w._open_user_guide
    assert handlers["about"] == w._show_about
    assert handlers["heart_rate"] == w._on_heart_rate_requested
    assert handlers["calibration_bmode"] == w._on_calibration_requested
    assert handlers["calibration_doppler"] == w._on_doppler_calibration_requested
    assert handlers["reset"] == w._on_reset_measurements_requested
    assert handlers["multiview"] == w._on_multiview_button
    assert handlers["focus"] == w.toggle_focus_mode
    assert handlers["presenter"] == w._presenter.toggle
    assert handlers["quit"] == w.close


def test_the_caliper_command_invokes_the_request(_patch) -> None:
    w = FakeWindow()
    handlers = command_handlers.command_handlers(w)
    handlers["caliper"]()
    assert ("on_caliper_requested", (), {}) in w.log
