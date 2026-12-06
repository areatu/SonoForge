"""Assembling the viewer stack and start page (extracted from MainWindow.__init__).

Creates the ultrasound viewer (with prepared-anatomy wiring), connects
it to the controller and the presenter, builds the start page with its
actions, assembles the viewer stack (viewer + CT/MR surface + start
page + loading overlay) and seeds the saved-records state.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QSizePolicy, QStackedWidget

from echo_personal_tool import __version__
from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.loop_coordinator import LoopCoordinator
from echo_personal_tool.presentation.start_page import StartPage
from echo_personal_tool.presentation.study_loading_overlay import StudyLoadingOverlay
from echo_personal_tool.presentation.view_recognition_ui import ViewRecognitionUi
from echo_personal_tool.presentation.window.restore_frame_tools import (
    restore_doppler_for_current_frame,
)


def build_viewer_stack(w: Any, view_coordinator: Any) -> None:
    w._viewer = w._create_viewer_with_prepared_anatomy()
    # Keep a strong reference: the UI owns the coordinator connections, and an
    # unreferenced QObject is garbage-collected, leaving an empty badge.
    w._view_recognition_ui = (
        ViewRecognitionUi(view_coordinator, w._viewer, w._show_status) if view_coordinator else None
    )
    w._wire_viewer_controller_providers()
    w._viewer.set_protocol_active_provider(w.protocol.is_active)
    w._viewer.set_label_picker_enabled(w._user_preferences.label_picker_enabled)
    w._viewer.set_scroll_debounce_ms(w._controller.playback_config.scroll_debounce_ms)
    w._viewer.play_pause_requested.connect(lambda: w._comparison.on_main_play_pause_requested())
    w._viewer.frame_selected.connect(w._on_slider_frame_selected)
    w._viewer.scroll_frame_selected.connect(lambda index: w._controller.state_manager.set_frame(index, scroll=True))
    LoopCoordinator(w._viewer, w._controller, w._show_status, parent=w)
    w._viewer.contour_completed.connect(w._on_contour_completed)
    w._viewer.contour_landmark_rejected.connect(lambda _code: w._show_status(tr("status.contour_landmark_rejected")))
    w._viewer.contours_changed.connect(w._controller.on_contours_changed)
    w._viewer.linear_measurements_changed.connect(w._controller.on_linear_measurements_changed)
    # Edits stored with emit=False still need an explicit presenter forward.
    w._viewer.contours_changed.connect(w._presenter.forward_contours)
    w._viewer.linear_measurements_changed.connect(w._presenter.forward_linear_measurements)
    # Doppler markers/VTI traces/calibration/vessel live viewer-locally
    # and never reach state_changed — forward them explicitly.
    w._viewer.doppler_markers_changed.connect(w._presenter.forward_doppler)
    # Results-overlay drags reposition the audience label live.
    w._viewer.results_overlay_position_changed.connect(w._presenter.forward_results_overlay_position)
    w._viewer.doppler_calibration_changed.connect(w._presenter.forward_doppler)
    w._viewer.spectral_calibration_completed.connect(w._presenter.forward_doppler)
    w._viewer.doppler.vessel_changed.connect(w._presenter.forward_doppler)
    w._viewer.linear_caliper_sequence_completed.connect(w._on_linear_caliper_sequence_completed)
    w._viewer.calibration_completed.connect(w._controller.on_manual_calibration)
    w._viewer.doppler_markers_changed.connect(w._controller.on_doppler_markers_changed)
    w._viewer.doppler_calibration_changed.connect(w._controller.on_doppler_calibration_changed)
    w._viewer.doppler_frame_changing.connect(w._on_doppler_frame_changing)
    w._viewer.doppler_frame_changed.connect(lambda frame_index: restore_doppler_for_current_frame(w))
    w._viewer.mmode_time_calibration_completed.connect(w._controller.on_mmode_time_calibration)
    w._viewer.mmode_calibration_changed.connect(w._controller.on_mmode_calibration_changed)
    w._viewer.results_overlay_position_changed.connect(w._on_results_overlay_position_changed)
    w._viewer.results_overlay_parameter_clicked.connect(lambda param_id: w._open_reference_dialog(param_id=param_id))
    w._viewer.gold_export_requested.connect(w._on_gold_export_requested)
    w._viewer.mmode_column_ready.connect(w._on_mmode_column_ready)
    w._viewer.mmode_line_completed.connect(w._on_mmode_line_completed)
    w._viewer.vessel_accept_requested.connect(w._on_vessel_accept_requested)
    w._viewer.context_calibration_bmode_requested.connect(w._on_calibration_requested)
    w._viewer.context_doppler_calibration_requested.connect(w._on_doppler_calibration_requested)
    w._viewer.context_properties_requested.connect(lambda: w._tool_panel.show_properties_tab())
    w._viewer.context_reset_requested.connect(w._on_reset_measurements_requested)
    w._start_page = StartPage(
        recent_store=w._recent_store,
        version=__version__,
        profile_name=w._profile_name,
        profile_capabilities=w._profile_capabilities,
        measurement_persistence_enabled=w._user_preferences.measurement_persistence_enabled,
        ui_font_size=w._user_preferences.ui_font_size,
    )
    w._start_page.set_continue_target(
        w._user_preferences.last_session_source,
        w._user_preferences.last_opened_folder,
        date=w._user_preferences.last_session_date,
        clip_count=w._user_preferences.last_session_clip_count,
    )
    w._viewer_stack = QStackedWidget(w._content_widget)
    w._viewer_stack.setObjectName("viewerStack")
    w._viewer_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    w._viewer_stack.addWidget(w._viewer)
    w._ctmr.create_viewer()
    w._viewer_stack.addWidget(w._start_page)
    w._viewer_stack.setCurrentWidget(w._start_page)
    w._study_loading_overlay = StudyLoadingOverlay(w._viewer_stack)
    w._start_page.open_folder_requested.connect(w._open_folder)
    w._start_page.load_from_server_requested.connect(w._open_orthanc_dialog)
    w._start_page.continue_requested.connect(w._continue_last_session)
    w._start_page.recent_folder_requested.connect(w._open_recent_folder)
    w._start_page.references_requested.connect(w._show_references)
    w._start_page.documents_requested.connect(lambda: w._open_reference_dialog(open_document=True))
    w._start_page.feedback_requested.connect(w._show_support_feedback)
    w._start_page.settings_requested.connect(w._show_user_preferences)
    w._start_page.help_requested.connect(w._show_help)
    w._start_page.theme_changed.connect(lambda theme: w._apply_welcome_preference("theme_mode", theme))
    w._start_page.language_changed.connect(lambda language: w._apply_welcome_preference("language", language))
    w._start_page.recent_study_requested.connect(w._on_start_page_recent_study)
    # Cached summaries of the stored records; filled by the persistence
    # worker (QH-1a). None means "not read yet", never "nothing stored".
    w._saved_records_listing = None
    w._saved_records_pending = False
    w._refresh_start_page_recents()
    w._controller.state_manager.state_changed.connect(w._viewer.set_state)
    w._doppler_frame_context = (None, None)
    w._strain_window = None
