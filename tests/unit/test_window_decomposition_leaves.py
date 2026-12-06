"""Behavioral seams of step 5; exercise leaves without constructing the shell."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QMenu, QPushButton

from echo_personal_tool.application.localization import tr
from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation import main_window as shell
from echo_personal_tool.presentation.layout.presets import LayoutConfigV2
from echo_personal_tool.presentation.window import (
    active_tool,
    app_menu,
    chamber_contour,
    diagnostics,
    events,
    focus_surfaces,
    folder_loading,
    fullscreen,
    language,
    layout_preferences,
    measurement_requests,
    measurement_storage,
    mmode_surface,
    overlay_position,
    phase_markers,
    prepared_anatomy_edit,
    presenter_menu,
    protocol_port,
    reference_window,
    restore_frame_tools,
    status_bar,
    strain_curves,
    study_profile,
    tool_panel_frame,
    window_frame,
)

pytestmark = pytest.mark.gui


def test_cancel_prepared_draw_always_refreshes_button_state():
    host = NS(_prepared_draw=Mock(structure="LV"), _sync_tool_button_active=Mock())
    active_tool.cancel_active_tool(host)
    host._prepared_draw.cancel.assert_called_once_with()
    host._sync_tool_button_active.assert_called_once_with()


def test_layout_menu_checks_follow_document(qtbot):
    menu = QMenu()
    qtbot.addWidget(menu)
    layout = menu.addMenu("Layout")
    layout.setObjectName("appMenuLayout")
    selected, other = layout.addAction("A"), layout.addAction("B")
    for action, preset in ((selected, "a"), (other, "b")):
        action.setCheckable(True)
        action.setData(("preset", preset))
        action.setChecked(True)
    host = NS(_title_bar=NS(app_button=NS(menu=lambda: menu)), _layout_document=NS(preset="a"))
    app_menu.sync_layout_menu_selection(host)
    assert selected.isChecked()
    assert not other.isChecked()


def test_failed_chamber_start_does_not_replace_overlay():
    host = NS(_viewer=Mock(), _show_status=Mock())
    host._viewer.start_contour.return_value = False
    assert not chamber_contour.start_chamber_contour(host, "LA", "ES", "A4C", overlay="new", status="draw")
    host._viewer.clear_frame_overlay.assert_not_called()
    host._show_status.assert_not_called()


def test_diagnostics_uses_current_shell_message_box(monkeypatch, tmp_path):
    import echo_personal_tool.application.diagnostics as bundle
    import echo_personal_tool.presentation.styled_dialogs as dialogs

    destination = tmp_path / "diagnostics.zip"
    monkeypatch.setattr(dialogs, "styled_save_file", lambda *a: (str(destination), ""))
    monkeypatch.setattr(bundle, "create_diagnostic_bundle", lambda *a, **kw: destination)
    boxes = Mock()
    monkeypatch.setattr(shell, "QMessageBox", boxes)
    host = NS()
    shell.MainWindow._save_diagnostics(host)
    boxes.information.assert_called_once()
    assert boxes.information.call_args.args[0] is host
    assert str(destination) in boxes.information.call_args.args[2]
    # The actual export was performed by the leaf, not a replacement shell implementation.
    assert diagnostics.save_diagnostics is shell.save_diagnostics


def test_event_fallback_calls_base_once(qapp):
    base = Mock(return_value=True)
    event = QEvent(QEvent.Type.User)
    assert events.handle_event(qapp, event, base_event=base) is True
    base.assert_called_once_with(event)


def test_deleted_qobject_event_never_calls_base(qapp):
    from PySide6.QtCore import QObject
    from shiboken6 import delete

    obj = QObject()
    delete(obj)
    base = Mock()
    assert events.handle_event(obj, QEvent(QEvent.Type.User), base_event=base) is False
    base.assert_not_called()


def test_leaving_focus_resyncs_overlay():
    host = NS(
        _focus_layout_active=False,
        _focus_header=Mock(),
        _focus_layer=Mock(),
        _viewer=Mock(),
        _controller=NS(state_manager=NS(snapshot="latest")),
        _sync_results_overlay=Mock(),
    )
    focus_surfaces.apply_focus_surfaces(host)
    host._viewer.set_transport_visible.assert_called_once_with(True)
    host._viewer.set_results_overlay_suppressed.assert_called_once_with(False)
    host._sync_results_overlay.assert_called_once_with("latest")


def test_session_source_uses_current_shell_preferences_writer(monkeypatch):
    save = Mock()
    monkeypatch.setattr(shell, "save_user_preferences", save)
    host = NS(_profile_capabilities=NS(continue_last_session=True), _user_preferences=UserPreferences())
    shell.MainWindow._remember_session_source(host, "folder", "/study", clip_count=3)
    save.assert_called_once_with(host._user_preferences)
    assert host._user_preferences.last_opened_folder == "/study"
    assert host._user_preferences.last_session_clip_count == 3
    assert folder_loading.remember_session_source is shell.remember_session_source


def test_kiosk_exit_restores_unpinned_rail_panel(monkeypatch):
    monkeypatch.setattr(fullscreen, "resolve_buttons", lambda doc: fullscreen.TOOL_BUTTONS_RAIL)
    host = Mock()
    host._profile_capabilities.tabs = True
    host._user_preferences.tabs_enabled = False
    host._rail_panels_pinned = False
    host.is_native_window_frame.return_value = True
    fullscreen.exit_fullscreen_kiosk(host)
    host._tool_panel.setVisible.assert_called_once_with(False)
    host._title_bar.set_tabs_visible.assert_called_once_with(False)
    host._title_bar.set_window_controls_visible.assert_called_once_with(False)


def test_language_change_drops_cached_reference_and_strain_windows(monkeypatch):
    menu = object()
    monkeypatch.setattr(language, "build_app_menu", lambda host: menu)
    monkeypatch.setattr(language, "sync_window_user_session_ui", lambda host: None)
    host = Mock()
    host._tool_row = host._tool_rail = host._focus_header = host._focus_layer = None
    host._prepared_dirty = False
    language.reload_ui_language(host)
    host._title_bar.set_app_menu.assert_called_once_with(menu)
    host._reset_reference_window.assert_called_once_with()
    host._reset_strain_window.assert_called_once_with()


def test_strip_only_preferences_do_not_rebuild_content():
    previous = LayoutConfigV2()
    document = replace(previous, compact_row=not previous.compact_row)
    host = NS(
        _layout_document=previous,
        _apply_tool_strip_preferences=Mock(),
        _rebuild_layout=Mock(),
        _title_bar=NS(app_button=NS(menu=lambda: None)),
    )
    prefs = UserPreferences(layout_state_v2_json=document.to_json())
    layout_preferences.apply_layout_preferences(host, prefs)
    host._apply_tool_strip_preferences.assert_called_once_with(document)
    host._rebuild_layout.assert_not_called()


def test_heart_rate_result_replaces_previous_hr_line():
    host = NS(_viewer=Mock(), _controller=Mock(), _show_status=Mock())
    host._viewer.results_overlay_text.return_value = "EF: 60%\nHR: 50 BPM\nHR: 55 BPM"
    measurement_requests.on_heart_rate_result(host, 72.0, 0.9, "ecg")
    text = host._viewer.set_results_overlay.call_args.args[0]
    assert text.startswith("EF: 60%\n")
    assert text.count("HR:") == 1
    host._controller.record_heart_rate_estimate.assert_called_once_with(72.0, "ecg")


def test_clean_persistence_does_not_construct_prompt():
    host = NS(_controller=NS(measurement_persistence=NS(flush=lambda: True)))
    boxes = Mock()
    assert measurement_storage.settle_unsaved_measurements(host, QMessageBox=boxes)
    boxes.assert_not_called()


def test_prepared_anatomy_warning_uses_shell_patch_point(monkeypatch):
    boxes = Mock()
    monkeypatch.setattr(shell, "QMessageBox", boxes)
    host = NS(_confirm_prepared_discard=lambda: True, _controller=NS(state_manager=NS(snapshot=NS(instance=None))))
    shell.MainWindow._create_prepared_anatomy(host)
    boxes.warning.assert_called_once_with(host, tr("teaching_anatomy.title"), tr("teaching_anatomy.error"))
    assert prepared_anatomy_edit.create_prepared_anatomy is shell.create_prepared_anatomy


def test_mmode_deactivation_without_splitter_is_safe():
    host = NS(_mmode_widget=None, _mmode_vertical_splitter=None)
    mmode_surface.finish_mmode_deactivation(host)
    assert host._mmode_vertical_splitter is None


def test_overlay_study_position_wins_over_instance_position():
    host = NS(
        _controller=NS(state_manager=NS(snapshot=NS(instance="clip")), resolve_study_uid=lambda _: "study"),
        _current_overlay_study_uid="old",
        _study_overlay_positions={"study": (0.2, 0.3)},
        _instance_overlay_positions={"clip": (0.8, 0.9)},
        _viewer=Mock(),
    )
    overlay_position.restore_results_overlay_position(host, "clip")
    host._viewer.set_results_overlay_position.assert_called_once_with(0.2, 0.3, custom=True)
    assert host._current_overlay_study_uid == "study"


def test_phase_marker_override_toggles_per_clip():
    forced = set()
    state = NS(instance=NS(sop_instance_uid="clip", clip_mode="2d"))
    host = NS(
        _controller=NS(state_manager=NS(snapshot=state)),
        _phase_markers_forced=lambda: forced,
        _show_hint=Mock(),
        _sync_phase_timeline=Mock(),
        _sync_tool_button_active=Mock(),
    )
    phase_markers.toggle_phase_markers(host)
    assert forced == {"clip"}
    assert host._phase_timeline_key is None
    phase_markers.toggle_phase_markers(host)
    assert forced == set()
    assert host._sync_phase_timeline.call_count == 2


def test_presenter_menu_rebuild_does_not_accumulate_screen_submenus(qtbot):
    button = QPushButton()
    qtbot.addWidget(button)
    presenter = Mock()
    presenter.prefs_for_options.return_value = NS()
    presenter.screen_action_checked_name.return_value = ""
    host = NS(_system_bar=NS(_btn_presenter=button), _presenter=presenter)
    menu = presenter_menu.build_presenter_menu(host)
    button.setMenu(menu)
    assert presenter_menu.build_presenter_menu(host) is menu
    assert len(menu.actions()) == 4
    menu.actions()[0].trigger()
    presenter.toggle.assert_called_once_with()


def test_protocol_port_reads_current_panel_not_construction_panel():
    host = NS(_tool_panel="old", _viewer=Mock(), _controller=Mock())
    port = protocol_port.build_protocol_port(host)
    host._tool_panel = "new"
    assert port.tool_panel() == "new"
    port.set_rap(12.0)
    host._controller.set_calculator_input.assert_called_once_with("rap", 12.0)


def test_reference_patient_binding_normalizes_demographics():
    from echo_personal_tool.domain.models.measurements import MeasurementSnapshot

    host = NS(
        _controller=NS(compute_study_snapshot=MeasurementSnapshot),
        report_coordinator=NS(patient_info=lambda _: NS(sex="женский", age="42 года")),
    )
    sex, age, values = reference_window.reference_patient_binding(host)
    assert (sex, age, values) == ("female", 42, {})


def test_restoring_tools_without_instance_does_not_touch_viewer():
    viewer = Mock()
    host = NS(_controller=NS(state_manager=NS(snapshot=NS(instance=None))), _viewer=viewer)
    restore_frame_tools.restore_doppler_for_current_frame(host)
    restore_frame_tools.restore_vessel_for_current_frame(host)
    assert viewer.mock_calls == []


def test_status_tokens_before_status_bar_construction_are_noop():
    host = NS()
    status_bar.apply_status_bar_tokens(host)
    assert vars(host) == {}


def test_strain_curves_without_data_shows_hint():
    host = NS(_strain_result_for_window=None, _show_status=Mock())
    strain_curves.on_strain_curves_requested(host)
    host._show_status.assert_called_once_with(tr("status.strain_curves_need_data"))


def test_protocol_prevents_study_profile_switch():
    preferences = UserPreferences()
    host = NS(
        _protocol_is_running=lambda: True,
        _study_profile_id=lambda: "echo_adult",
        _system_bar=Mock(),
        _show_status=Mock(),
        _user_preferences=preferences,
    )
    study_profile.on_study_profile_changed(host, "echo_adult")
    assert host._user_preferences is preferences
    host._system_bar.set_study_profile.assert_called_once_with("echo_adult")
    host._show_status.assert_called_once_with(tr("system_bar.study_profile_locked"))


def test_panel_outside_splitter_uses_saved_width():
    host = NS(_tool_panel=Mock(preferred_width=350), _content_splitter=Mock())
    host._content_splitter.indexOf.return_value = -1
    host._tool_panel.height.return_value = 600
    tool_panel_frame.apply_tool_panel_frame(host, NS(tool_panel_v2=True))
    host._tool_panel.set_splitter_resizable.assert_called_once_with(False)
    host._tool_panel.resize.assert_called_once_with(350, 600)
    host._content_splitter.setSizes.assert_not_called()


def test_window_frame_uses_injected_maximize_policy():
    host = Mock()
    host.isVisible.return_value = True
    host._is_effectively_maximized.return_value = True
    maximize = Mock()
    window_frame.apply_window_frame_flags(host, native=True, apply_maximized_to_work_area=maximize)
    maximize.assert_called_once_with(host)
    host._title_bar.set_window_controls_visible.assert_called_once_with(False)


def test_preferences_delegate_resolves_both_patch_points_at_call_time(monkeypatch):
    apply = Mock()
    save = Mock()
    theme = Mock()
    monkeypatch.setattr(shell, "apply_user_preferences_inner", apply)
    monkeypatch.setattr(shell, "save_user_preferences", save)
    monkeypatch.setattr(shell, "apply_clinical_theme", theme)
    host, preferences = NS(), UserPreferences()
    shell.MainWindow._apply_user_preferences_inner(host, preferences)
    apply.assert_called_once_with(host, preferences, save_user_preferences=save, apply_clinical_theme=theme)


def test_event_filter_preserves_base_return_value():
    host = NS(isFullScreen=lambda: False)
    base = Mock(return_value=False)
    watched, event = object(), QEvent(QEvent.Type.User)
    assert events.handle_event_filter(host, watched, event, base_event=base) is False
    base.assert_called_once_with(watched, event)
