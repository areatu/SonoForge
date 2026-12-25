"""Unit tests for the measurement-reset request (seam 85).

``presentation.window.reset_measurements`` gates the reset behind the
``EDIT_MEASUREMENTS`` permission with an optional confirmation, clears
session flags, overlay caches and every viewer measurement surface,
closes the strain window, resets the controller and re-runs depth or
Doppler calibration when the current frame needs one.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.window import reset_measurements

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeWindow:
    def __init__(
        self,
        *,
        allowed=True,
        confirm_reset=False,
        has_frame=True,
        needs_manual=False,
        auto_depth_ok=True,
        doppler_context=False,
        scale_ok=True,
        strain=None,
    ) -> None:
        self.log: list = []
        self.allowed = allowed
        self._user_preferences = SimpleNamespace(confirm_reset=confirm_reset)
        self._lav_bi_active = True
        self._rv_fac_awaiting_es = True
        self.protocol = SimpleNamespace(study_changed=_recorder(self.log, "study_changed"))
        self._instance_overlay_cache = {"sop-1": "TEXT"}
        self._viewer = SimpleNamespace(
            cancel_active_tool=_recorder(self.log, "cancel_active_tool"),
            set_results_overlay=_recorder(self.log, "set_results_overlay"),
            results_overlay_controller=SimpleNamespace(reset_hidden=_recorder(self.log, "reset_hidden")),
            clear_speckle_overlay=_recorder(self.log, "clear_speckle"),
            reset_dist_caliper_serial=_recorder(self.log, "reset_dist_serial"),
            _current_frame=None if not has_frame else "FRAME",
            _auto_calibration_succeeded=True,
            show_calibration_ok_overlay=_recorder(self.log, "show_cal_ok"),
            start_calibration_caliper=_recorder(self.log, "start_cal_caliper"),
            doppler=SimpleNamespace(
                clear_calibration_display=_recorder(self.log, "clear_cal_display"),
                clear_measurements=_recorder(self.log, "clear_measurements"),
                is_context=_recorder(self.log, "is_context", doppler_context),
                start_scale_calibration=_recorder(self.log, "start_scale", scale_ok),
                calibration_prompt=_recorder(self.log, "calibration_prompt", "PROMPT"),
            ),
        )
        self._strain_window = strain
        self._controller = SimpleNamespace(
            reset_measurements_and_calibration=_recorder(self.log, "reset_measurements"),
            needs_manual_calibration=_recorder(self.log, "needs_manual", needs_manual),
            try_auto_depth_calibration=_recorder(self.log, "try_auto_depth", auto_depth_ok),
        )
        self._last_overlay_state = "STATE"
        self._show_status = _recorder(self.log, "_show_status")
        self._sync_doppler_tool_availability = _recorder(self.log, "_sync_doppler")


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    state: dict = {}

    def fake_check(w, permission):
        state["permission"] = permission
        return w.allowed

    monkeypatch.setattr(reset_measurements, "check_window_permission", fake_check)
    monkeypatch.setattr(reset_measurements, "tr", lambda key: f"TR[{key}]")

    class FakeQMessageBox:
        StandardButton = SimpleNamespace(Yes=0x4000, No=0x10000)
        answer = 0x10000

        @staticmethod
        def question(*args, **kwargs):
            state["question_args"] = args
            return FakeQMessageBox.answer

    monkeypatch.setattr(reset_measurements, "QMessageBox", FakeQMessageBox)
    return SimpleNamespace(state=state, box=FakeQMessageBox)


def test_without_the_edit_permission_nothing_happens(_patch) -> None:
    w = FakeWindow(allowed=False)
    reset_measurements.on_reset_measurements_requested(w)
    assert _patch.state["permission"].name == "EDIT_MEASUREMENTS"
    assert w.log == []


def test_a_declined_confirmation_aborts_the_reset(_patch) -> None:
    w = FakeWindow(confirm_reset=True)
    _patch.box.answer = 0x10000
    reset_measurements.on_reset_measurements_requested(w)
    assert ("study_changed", (), {}) not in w.log
    assert w._instance_overlay_cache == {"sop-1": "TEXT"}
    assert w._last_overlay_state == "STATE"


def test_an_accepted_confirmation_proceeds(_patch) -> None:
    w = FakeWindow(confirm_reset=True)
    _patch.box.answer = 0x4000
    reset_measurements.on_reset_measurements_requested(w)
    assert ("study_changed", (), {}) in w.log
    assert ("reset_measurements", (), {}) in w.log


def test_the_dialog_defaults_to_no(_patch) -> None:
    w = FakeWindow(confirm_reset=True)
    reset_measurements.on_reset_measurements_requested(w)
    args = _patch.state["question_args"]
    assert args[1] == "TR[status.reset_session_title]"
    assert args[2] == "TR[status.reset_session_body]"
    assert args[4] == 0x10000


def test_the_reset_clears_the_session_surfaces(_patch) -> None:
    strain = SimpleNamespace(close=_recorder([], "strain.close"))
    w = FakeWindow(strain=strain)
    reset_measurements.on_reset_measurements_requested(w)
    assert w._lav_bi_active is False
    assert w._rv_fac_awaiting_es is False
    assert w._instance_overlay_cache == {}
    assert w._last_overlay_state is None
    assert w._strain_window is None
    assert ("cancel_active_tool", (), {}) in w.log
    assert ("clear_cal_display", (), {"keep_time_scale": True}) in w.log
    assert ("clear_measurements", (), {}) in w.log
    assert ("clear_speckle", (), {}) in w.log
    assert ("reset_dist_serial", (), {}) in w.log
    assert ("reset_measurements", (), {}) in w.log
    assert ("reset_hidden", (), {}) in w.log, "a reset shows the box again"
    assert [e for e in w.log if e[0] == "set_results_overlay" and e[1] == ("",)] != []


def test_a_frameless_reset_reports_without_doppler_sync(_patch) -> None:
    w = FakeWindow(has_frame=False)
    reset_measurements.on_reset_measurements_requested(w)
    assert ("_show_status", ("TR[status.measurements_reset]",), {}) in w.log
    assert ("_sync_doppler", (), {}) not in w.log
    assert ("needs_manual", (), {}) not in w.log


def test_a_manual_calibration_need_reruns_the_depth_auto_calibration(_patch) -> None:
    w = FakeWindow(needs_manual=True, auto_depth_ok=True)
    reset_measurements.on_reset_measurements_requested(w)
    assert w._viewer._auto_calibration_succeeded is False
    assert ("try_auto_depth", ("FRAME",), {}) in w.log
    assert ("show_cal_ok", (), {}) in w.log
    assert ("start_cal_caliper", (), {}) not in w.log


def test_a_failed_depth_calibration_falls_back_to_the_caliper(_patch) -> None:
    w = FakeWindow(needs_manual=True, auto_depth_ok=False)
    reset_measurements.on_reset_measurements_requested(w)
    assert ("start_cal_caliper", (), {}) in w.log
    assert ("show_cal_ok", (), {}) not in w.log


def test_a_doppler_context_starts_the_scale_calibration(_patch) -> None:
    w = FakeWindow(needs_manual=False, doppler_context=True, scale_ok=True)
    reset_measurements.on_reset_measurements_requested(w)
    assert ("_show_status", ("PROMPT",), {}) in w.log
    assert ("_sync_doppler", (), {}) in w.log
    assert ("_show_status", ("TR[status.measurements_reset]",), {}) in w.log


def test_a_doppler_context_without_a_scale_prompt_reports_the_first_frame(_patch) -> None:
    w = FakeWindow(needs_manual=False, doppler_context=True, scale_ok=False)
    reset_measurements.on_reset_measurements_requested(w)
    assert ("_show_status", ("TR[status.load_first_frame_doppler]",), {}) in w.log


def test_a_plain_reset_syncs_and_reports(_patch) -> None:
    w = FakeWindow()
    reset_measurements.on_reset_measurements_requested(w)
    assert ("is_context", (), {}) in w.log
    assert [e for e in w.log if e[0] == "_show_status"] == [("_show_status", ("TR[status.measurements_reset]",), {})]
    assert ("_sync_doppler", (), {}) in w.log
