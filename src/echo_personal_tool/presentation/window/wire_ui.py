"""Wiring the UI signals (extracted from MainWindow).

The UI wiring installs the study header controls and connects the
system bar, tool panel, protocol card and controller signals: playback
and heart-rate overrides, server load/send, session reset and
calibration requests, references and norms, report mode, viewing mode,
presenter toggle (when the bar ships the button), measurement actions
and context, Doppler mode overrides, patient metrics, calculator
inputs, results, magnetic snap, despeckle and auto-play switches, plus
the protocol card in tool-panel v2.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.presentation.decode_busy_feedback import install_decode_busy_feedback
from echo_personal_tool.presentation.study_header_controls import install_study_header_controls


def wire_ui(w: Any) -> None:

    install_decode_busy_feedback(w._controller, w._viewer)
    install_study_header_controls(w)
    w._viewer.fps_override_requested.connect(w._on_fps_override_requested)
    w._system_bar.open_folder_requested.connect(w._open_folder)
    w._system_bar.load_from_server_requested.connect(w._open_orthanc_dialog)
    w._system_bar.send_to_server_requested.connect(w._send_to_server)
    w._system_bar.reset_session_requested.connect(w._on_reset_measurements_requested)
    w._system_bar.calibration_requested.connect(w._on_calibration_requested)
    w._system_bar.doppler_calibration_requested.connect(w._on_doppler_calibration_requested)
    w._system_bar.heart_rate_requested.connect(w._on_heart_rate_requested)
    w._system_bar.references_requested.connect(w._show_references)
    w._system_bar.report_mode_changed.connect(w.report_coordinator.set_mode)
    w._system_bar.study_profile_changed.connect(w._on_study_profile_changed)
    w._system_bar.viewing_mode_changed.connect(w._set_viewing_mode)
    if w._system_bar._btn_presenter is not None:
        w._system_bar.presenter_toggle_requested.connect(w._presenter.toggle)
        w._install_presenter_menu()
    w._tool_panel.action_requested.connect(w._on_measure_action)
    w._tool_panel.measurement_context_changed.connect(w._on_tool_measurement_context_changed)
    w._tool_panel.doppler_mode_changed.connect(w._viewer.doppler.set_mode_override)
    # the S2 card of the rows (hover 400 ms / the registry key)
    # and the «Нормы» dots switch (UD-14/UQ-03 — the position is remembered).
    w._tool_panel.open_reference_requested.connect(w._open_reference_dialog)
    w._tool_panel.norms_toggled.connect(w._on_norms_toggled)
    w._tool_panel.set_reference_sex_provider(w._row_reference_sex)
    w._tool_panel.set_norms_visible(bool(getattr(w._user_preferences, "reference_norm_dots", False)))
    # the same chip tells the row and the rail which context to
    # dim against (D-03 TP); the window keeps no second copy of the mode.
    w._tool_panel.doppler_mode_changed.connect(w._on_tool_doppler_mode_changed)
    w._tool_panel.patient_metrics_changed.connect(w._controller.on_patient_metrics_changed)
    w._tool_panel.calculator_input_changed.connect(w._controller.set_calculator_input)
    w._tool_panel.results_requested.connect(w.report_coordinator.show_results)
    w._tool_panel.magnetic_snap_changed.connect(w._on_magnetic_snap_changed)
    w._tool_panel.despeckle_changed.connect(w._on_despeckle_changed)
    w._tool_panel.auto_play_changed.connect(w._on_auto_play_changed)
    # the protocol card of the 2.0 panel drives one session per
    # tab; the legacy Measures tab simply has no card.
    if w._tool_panel.is_v2:
        w._tool_panel.protocol_selected.connect(w.protocol.select)
        w._tool_panel.protocol_step_activated.connect(w.protocol.activate_step)
        w._tool_panel.protocol_stop_requested.connect(w.protocol.stop_requested)
        w._tool_panel.protocol_skip_requested.connect(w.protocol.skip)
        w._tool_panel.protocol_auto_advance_toggled.connect(w.protocol.auto_advance_toggled)
        w._tool_panel.set_protocols(w._available_protocols())
    w._controller.study_projection_changed.connect(w.protocol.study_projection_changed)
    w._controller.speckle_result_ready.connect(w._on_speckle_result_ready)
    w._apply_magnetic_snap_from_preferences()
    w._apply_despeckle_from_preferences()
