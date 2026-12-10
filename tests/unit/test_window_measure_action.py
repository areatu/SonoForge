"""Unit tests for the measurement-menu dispatcher (seam 71).

``presentation.window.measure_action`` funnels every measurement action
through the gates (enum coercion, the edit-measurements permission, the
multiview tool block), cancels the prepared draw, sets the Simpson
workflow context for the LV volume actions, and dispatches through the
handler table plus the caliper / comparison / Doppler / vessel special
cases.  ``tr`` and every consumer are recorders.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.domain.models.user import Permission
from echo_personal_tool.presentation.measurement_action import MeasurementAction
from echo_personal_tool.presentation.window import measure_action

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeWindow:
    """The handler table is built eagerly, so every ``_on_*`` attribute the
    table touches is auto-recorded through ``__getattr__``."""

    def __getattr__(self, name: str):
        recorder = _recorder(self.log, name)
        object.__setattr__(self, name, recorder)
        return recorder

    def __init__(self, *, vessel_result: bool = True) -> None:
        self.log: list = []
        self._controller = SimpleNamespace(
            set_simpson_workflow_context=_recorder(self.log, "simpson_context"),
        )
        self._multiview_tool_blocked = _recorder(self.log, "multiview_blocked", False)
        self._prepared_draw = SimpleNamespace(cancel=_recorder(self.log, "prepared_cancel"))
        self._tool_panel = SimpleNamespace(
            measure=SimpleNamespace(
                vessel_preset=_recorder(self.log, "vessel_preset", "femoral"),
                clear_action_highlight=_recorder(self.log, "clear_highlight"),
            )
        )
        self._viewer = SimpleNamespace(
            start_vessel_psv=_recorder(self.log, "start_vessel_psv", vessel_result),
            start_vessel_auto_trace=_recorder(self.log, "start_vessel_auto_trace", vessel_result),
            average_vessel_cycles=_recorder(self.log, "average_vessel_cycles", vessel_result),
            clear_vessel_measurement=_recorder(self.log, "clear_vessel_measurement"),
            accept_vessel_measurement=_recorder(self.log, "accept_vessel_measurement"),
            start_vessel_stenosis_diameter=_recorder(self.log, "start_stenosis_diameter", vessel_result),
            start_vessel_stenosis_area=_recorder(self.log, "start_stenosis_area", vessel_result),
        )
        self._show_status = _recorder(self.log, "show_status")
        self._on_caliper_requested = _recorder(self.log, "on_caliper_requested")
        self._on_diameter_compare_requested = _recorder(self.log, "on_diameter_compare")
        self._on_doppler_trace_tool = _recorder(self.log, "on_doppler_trace_tool")
        self._on_calibration_requested = _recorder(self.log, "on_calibration_requested")


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(measure_action, "check_window_permission", lambda _w, _p: True)

    def _tr(key: str, **kw) -> str:
        return f"TR[{key}]"

    monkeypatch.setattr(measure_action, "tr", _tr)


def test_a_plain_string_payload_is_coerced_to_the_enum() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, "caliper", view="A4C", phase="ED", extra="diameter")
    assert ("on_caliper_requested", ("diameter",), {}) in w.log


def test_imt_semiauto_menu_action_opens_the_auto_review_editor(monkeypatch) -> None:
    w = FakeWindow()
    opened = []
    monkeypatch.setattr(measure_action, "show_imt_editor", opened.append)

    measure_action.on_measure_action(w, "imt_semiauto", view="", phase="")

    assert opened == [w]
    assert ("clear_highlight", (), {}) in w.log


def test_an_unknown_payload_is_silently_dropped() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, "no-such-action", view="A4C", phase="ED")
    assert w.log == []


def test_the_permission_gate_blocks_the_dispatch(monkeypatch) -> None:
    w = FakeWindow()
    seen: list = []

    def deny(window, permission) -> bool:
        seen.append((window, permission))
        return False

    monkeypatch.setattr(measure_action, "check_window_permission", deny)
    measure_action.on_measure_action(w, MeasurementAction.CALIPER, view="A4C", phase="ED")
    assert seen == [(w, Permission.EDIT_MEASUREMENTS)]
    assert w.log == []


def test_the_multiview_block_blocks_the_dispatch() -> None:
    w = FakeWindow()
    w._multiview_tool_blocked = _recorder(w.log, "multiview_blocked", True)
    measure_action.on_measure_action(w, MeasurementAction.CALIPER, view="A4C", phase="ED")
    assert ("multiview_blocked", ("measure:caliper",), {}) in w.log  # str-enum value
    assert ("on_caliper_requested", ("diameter",), {}) not in w.log


def test_the_prepared_draw_is_always_cancelled_before_dispatch() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.MMODE, view="A4C", phase="ED")
    assert ("prepared_cancel", (), {}) in w.log


def test_the_simpson_actions_set_the_lv_workflow_context() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.MBS_SIMPSON, view="A2C", phase="ED")
    assert (
        "simpson_context",
        (),
        {"phase": "ED", "view": "A2C", "chamber": "LV"},
    ) in w.log


def test_plain_caliper_does_not_touch_the_simpson_context() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.CALIPER, view="A4C", phase="ED")
    assert ("simpson_context", (), {}) not in w.log


def test_the_caliper_special_case_carries_the_extra_payload() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.CALIPER, view="A4C", phase="ED")
    assert ("on_caliper_requested", (None,), {}) in w.log
    measure_action.on_measure_action(w, MeasurementAction.CALIPER, view="A4C", phase="ED", extra="diameter")
    assert ("on_caliper_requested", ("diameter",), {}) in w.log


def test_the_doppler_trace_defaults_to_vti() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.DOPPLER_TRACE, view="A4C", phase="ED")
    assert ("on_doppler_trace_tool", ("VTI",), {}) in w.log


def test_the_diameter_compare_special_case_has_no_arguments() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.DIAMETER_COMPARE, view="A4C", phase="ED")
    assert ("on_diameter_compare", (), {}) in w.log


def test_the_vessel_psv_reports_only_on_a_successful_start() -> None:
    w = FakeWindow(vessel_result=True)
    measure_action.on_measure_action(w, MeasurementAction.VESSEL_PSV_EDV, view="A4C", phase="ED", extra="cfa")
    assert ("start_vessel_psv", ("cfa",), {}) in w.log
    assert ("show_status", ("TR[status.vessel_psv]",), {}) in w.log

    w2 = FakeWindow(vessel_result=False)
    measure_action.on_measure_action(w2, MeasurementAction.VESSEL_PSV_EDV, view="A4C", phase="ED", extra="cfa")
    assert ("show_status", ("TR[status.vessel_psv]",), {}) not in w2.log


def test_the_vessel_auto_trace_uses_the_panel_preset_and_the_direction() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.VESSEL_AUTO_TRACE_UP, view="A4C", phase="ED")
    assert ("vessel_preset", (), {}) in w.log
    assert ("start_vessel_auto_trace", ("femoral",), {"direction": "up"}) in w.log
    w2 = FakeWindow()
    measure_action.on_measure_action(w2, MeasurementAction.VESSEL_AUTO_TRACE_DOWN, view="A4C", phase="ED")
    assert ("start_vessel_auto_trace", ("femoral",), {"direction": "down"}) in w2.log


def test_the_vessel_care_actions_dispatch_directly() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.VESSEL_CLEAR, view="A4C", phase="ED")
    assert ("clear_vessel_measurement", (), {}) in w.log
    measure_action.on_measure_action(w, MeasurementAction.VESSEL_ACCEPT, view="A4C", phase="ED")
    assert ("accept_vessel_measurement", (), {}) in w.log


def test_the_vessel_stenosis_starts_report_only_on_success() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.VESSEL_STENOSIS_DIAMETER, view="A4C", phase="ED")
    assert ("show_status", ("TR[status.vessel_stenosis_diameter]",), {}) in w.log
    w2 = FakeWindow(vessel_result=False)
    measure_action.on_measure_action(w2, MeasurementAction.VESSEL_STENOSIS_AREA, view="A4C", phase="ED")
    assert ("show_status", ("TR[status.vessel_stenosis_area]",), {}) not in w2.log


def test_the_handler_table_dispatches_the_remaining_actions() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.CALIBRATION, view="A4C", phase="ED")
    assert ("on_calibration_requested", (), {}) in w.log


def test_the_table_handler_runs_through_the_auto_recorded_attribute() -> None:
    w = FakeWindow()
    measure_action.on_measure_action(w, MeasurementAction.MMODE_CALIPER, view="A4C", phase="ED")
    assert ("_on_mmode_caliper_requested", (), {}) in w.log
