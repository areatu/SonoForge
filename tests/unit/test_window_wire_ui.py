"""Unit tests for the UI signal wiring (seam 87).

``presentation.window.wire_ui`` installs the study header controls and
connects the system bar, tool panel, protocol card and controller
signals; presenter wiring happens only when the bar ships its toggle
button, and the protocol card only for tool-panel v2.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.window import wire_ui as wire_ui_module

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _signal(log: list, name: str):
    return SimpleNamespace(connect=_recorder(log, f"{name}.connect"))


def _setter(log: list, name: str, result=None):
    return _recorder(log, name, result)


class FakeWindow:
    def __init__(self, *, has_presenter_btn=True, is_v2=True, norms_pref=True) -> None:
        self.log: list = []
        self.findChild = lambda *args, **kwargs: None
        self._viewer = SimpleNamespace(
            fps_override_requested=_signal(self.log, "viewer.fps"),
            doppler=SimpleNamespace(set_mode_override=_recorder(self.log, "doppler.set_mode_override")),
            set_magnetic_snap_enabled=_recorder(self.log, "viewer.set_magnetic_snap"),
            set_despeckle_enabled=_recorder(self.log, "viewer.set_despeckle"),
        )
        self._system_bar = SimpleNamespace(
            _btn_presenter="BTN" if has_presenter_btn else None,
            open_folder_requested=_signal(self.log, "bar.open_folder"),
            load_from_server_requested=_signal(self.log, "bar.load_server"),
            send_to_server_requested=_signal(self.log, "bar.send_server"),
            reset_session_requested=_signal(self.log, "bar.reset"),
            calibration_requested=_signal(self.log, "bar.calibration"),
            doppler_calibration_requested=_signal(self.log, "bar.doppler_cal"),
            heart_rate_requested=_signal(self.log, "bar.heart_rate"),
            references_requested=_signal(self.log, "bar.references"),
            report_mode_changed=_signal(self.log, "bar.report_mode"),
            study_profile_changed=_signal(self.log, "bar.study_profile"),
            viewing_mode_changed=_signal(self.log, "bar.viewing_mode"),
            presenter_toggle_requested=_signal(self.log, "bar.presenter_toggle"),
        )
        self._presenter = SimpleNamespace(toggle="PRESENTER.TOGGLE")
        self._install_presenter_menu = _recorder(self.log, "_install_presenter_menu")
        self._tool_panel = SimpleNamespace(
            is_v2=is_v2,
            action_requested=_signal(self.log, "panel.action"),
            measurement_context_changed=_signal(self.log, "panel.context"),
            doppler_mode_changed=_signal(self.log, "panel.doppler_mode"),
            open_reference_requested=_signal(self.log, "panel.open_reference"),
            norms_toggled=_signal(self.log, "panel.norms"),
            set_reference_sex_provider=_recorder(self.log, "panel.set_reference_sex_provider"),
            set_norms_visible=_recorder(self.log, "panel.set_norms_visible"),
            patient_metrics_changed=_signal(self.log, "panel.patient_metrics"),
            calculator_input_changed=_signal(self.log, "panel.calculator"),
            results_requested=_signal(self.log, "panel.results"),
            magnetic_snap_changed=_signal(self.log, "panel.magnetic"),
            despeckle_changed=_signal(self.log, "panel.despeckle"),
            auto_play_changed=_signal(self.log, "panel.auto_play"),
            protocol_selected=_signal(self.log, "panel.protocol_selected"),
            protocol_step_activated=_signal(self.log, "panel.protocol_step"),
            protocol_stop_requested=_signal(self.log, "panel.protocol_stop"),
            protocol_skip_requested=_signal(self.log, "panel.protocol_skip"),
            protocol_auto_advance_toggled=_signal(self.log, "panel.protocol_auto"),
            set_protocols=_recorder(self.log, "panel.set_protocols"),
            controls=SimpleNamespace(
                _magnetic_snap_check=SimpleNamespace(
                    setChecked=_recorder(self.log, "snap_check.setChecked"),
                ),
                _despeckle_check=SimpleNamespace(setChecked=_recorder(self.log, "despeckle_check.setChecked")),
            ),
        )
        self._controller = SimpleNamespace(
            study_projection_changed=_signal(self.log, "ctrl.study_projection"),
            speckle_result_ready=_signal(self.log, "ctrl.speckle"),
            on_patient_metrics_changed="CTRL.PATIENT",
            set_calculator_input="CTRL.CALC",
        )
        self.report_coordinator = SimpleNamespace(
            set_mode="REPORT.SET_MODE",
            show_results="REPORT.SHOW",
        )
        self.protocol = SimpleNamespace(
            study_projection_changed="PROTOCOL.PROJ",
            select="PROTOCOL.SELECT",
            activate_step="PROTOCOL.ACTIVATE",
            stop_requested="PROTOCOL.STOP",
            skip="PROTOCOL.SKIP",
            auto_advance_toggled="PROTOCOL.AUTO",
        )
        self._on_fps_override_requested = "W.FPS"
        self._open_folder = "W.OPEN_FOLDER"
        self._open_orthanc_dialog = "W.ORTHANC"
        self._send_to_server = "W.SEND"
        self._on_reset_measurements_requested = "W.RESET"
        self._on_calibration_requested = "W.CAL"
        self._on_doppler_calibration_requested = "W.DOPPLER_CAL"
        self._on_heart_rate_requested = "W.HR"
        self._show_references = "W.REFS"
        self._on_study_profile_changed = "W.PROFILE"
        self._set_viewing_mode = "W.VIEWING"
        self._on_measure_action = "W.MEASURE"
        self._on_tool_measurement_context_changed = "W.CONTEXT"
        self._open_reference_dialog = "W.REF_DIALOG"
        self._on_norms_toggled = "W.NORMS"
        self._row_reference_sex = "W.ROW_SEX"
        self._on_tool_doppler_mode_changed = "W.DOPPLER_MODE"
        self._on_magnetic_snap_changed = "W.MAGNETIC"
        self._on_despeckle_changed = "W.DESPECKLE"
        self._on_auto_play_changed = "W.AUTO_PLAY"
        self._on_speckle_result_ready = "W.SPECKLE"
        self._user_preferences = SimpleNamespace(
            reference_norm_dots=norms_pref,
            magnetic_snap_enabled=True,
            despeckle_enabled=False,
        )
        self._available_protocols = _recorder(self.log, "_available_protocols", ["P1", "P2"])
        self._apply_magnetic_snap_from_preferences = _recorder(self.log, "_apply_magnetic_snap")
        self._apply_despeckle_from_preferences = _recorder(self.log, "_apply_despeckle")


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    calls: list = []
    monkeypatch.setattr(wire_ui_module, "install_decode_busy_feedback", lambda *_args: None)
    monkeypatch.setattr(
        wire_ui_module,
        "install_study_header_controls",
        lambda w: calls.append(w),
    )
    return calls


def test_the_study_header_controls_receive_the_window(_patch) -> None:
    w = FakeWindow()
    wire_ui_module.wire_ui(w)
    assert _patch == [w]


def test_the_system_bar_connects_every_request(_patch) -> None:
    w = FakeWindow()
    wire_ui_module.wire_ui(w)
    names = [e[0] for e in w.log]
    for expected in (
        "bar.open_folder.connect",
        "bar.load_server.connect",
        "bar.send_server.connect",
        "bar.reset.connect",
        "bar.calibration.connect",
        "bar.doppler_cal.connect",
        "bar.heart_rate.connect",
        "bar.references.connect",
        "bar.report_mode.connect",
        "bar.study_profile.connect",
        "bar.viewing_mode.connect",
    ):
        assert expected in names


def test_the_reset_request_reuses_the_seam85_delegate(_patch) -> None:
    w = FakeWindow()
    wire_ui_module.wire_ui(w)
    entry = [e for e in w.log if e[0] == "bar.reset.connect"][0]
    assert entry[1] == (w._on_reset_measurements_requested,)


def test_the_presenter_wires_only_with_the_bar_button(_patch) -> None:
    w = FakeWindow(has_presenter_btn=True)
    wire_ui_module.wire_ui(w)
    assert ("bar.presenter_toggle.connect", ("PRESENTER.TOGGLE",), {}) in w.log
    assert ("_install_presenter_menu", (), {}) in w.log

    w2 = FakeWindow(has_presenter_btn=False)
    wire_ui_module.wire_ui(w2)
    assert [e for e in w2.log if e[0] == "bar.presenter_toggle.connect"] == []
    assert ("_install_presenter_menu", (), {}) not in w2.log


def test_the_tool_panel_connects_actions_and_switches(_patch) -> None:
    w = FakeWindow()
    wire_ui_module.wire_ui(w)
    names = [e[0] for e in w.log]
    for expected in (
        "panel.action.connect",
        "panel.context.connect",
        "panel.doppler_mode.connect",
        "panel.open_reference.connect",
        "panel.norms.connect",
        "panel.patient_metrics.connect",
        "panel.calculator.connect",
        "panel.results.connect",
        "panel.magnetic.connect",
        "panel.despeckle.connect",
        "panel.auto_play.connect",
    ):
        assert expected in names
    assert ("panel.set_reference_sex_provider", ("W.ROW_SEX",), {}) in w.log
    assert ("panel.set_norms_visible", (True,), {}) in w.log


def test_the_doppler_mode_override_drives_both_viewer_and_row(_patch) -> None:
    w = FakeWindow()
    wire_ui_module.wire_ui(w)
    entries = [e for e in w.log if e[0] == "panel.doppler_mode.connect"]
    assert len(entries) == 2
    assert entries[0][1] == (w._viewer.doppler.set_mode_override,)
    assert entries[1][1] == (w._on_tool_doppler_mode_changed,)


def test_the_v2_panel_wires_the_protocol_card(_patch) -> None:
    w = FakeWindow(is_v2=True)
    wire_ui_module.wire_ui(w)
    assert ("_available_protocols", (), {}) in w.log
    assert ("panel.set_protocols", (["P1", "P2"],), {}) in w.log
    names = [e[0] for e in w.log]
    for expected in (
        "panel.protocol_selected.connect",
        "panel.protocol_step.connect",
        "panel.protocol_stop.connect",
        "panel.protocol_skip.connect",
        "panel.protocol_auto.connect",
    ):
        assert expected in names


def test_the_legacy_panel_skips_the_protocol_card(_patch) -> None:
    w = FakeWindow(is_v2=False)
    wire_ui_module.wire_ui(w)
    assert ("panel.set_protocols", (), {}) not in w.log
    assert [e for e in w.log if e[0].startswith("panel.protocol")] == []


def test_the_controller_projection_and_speckle_connect(_patch) -> None:
    w = FakeWindow()
    wire_ui_module.wire_ui(w)
    assert ("ctrl.speckle.connect", ("W.SPECKLE",), {}) in w.log
    assert ("ctrl.study_projection.connect", ("PROTOCOL.PROJ",), {}) in w.log


def test_the_preference_appliers_run_last(_patch) -> None:
    w = FakeWindow()
    wire_ui_module.wire_ui(w)
    names = [e[0] for e in w.log]
    assert names[-2:] == ["_apply_magnetic_snap", "_apply_despeckle"]
    assert ("panel.set_norms_visible", (True,), {}) in w.log

    w2 = FakeWindow(norms_pref=False)
    wire_ui_module.wire_ui(w2)
    assert ("panel.set_norms_visible", (False,), {}) in w2.log
