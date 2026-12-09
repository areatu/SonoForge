"""Feature methods for WindowSession (extracted)."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtWidgets import QDialog

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.user_preferences import (
    SESSION_SOURCE_FOLDER,
    SESSION_SOURCE_SERVER,
    UserPreferences,
)
from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.domain.models.user import Permission
from echo_personal_tool.presentation.coordinators.user_session_coordinator import check_window_permission
from echo_personal_tool.presentation.frame_range_export_dialog import FrameExportChoice
from echo_personal_tool.presentation.layout.presets import LayoutConfigV2
from echo_personal_tool.presentation.start_page import RecentStudySummary
from echo_personal_tool.presentation.tool_buttons import buttons as tool_buttons
from echo_personal_tool.presentation.window.export_mp4 import on_export_mp4_requested
from echo_personal_tool.presentation.window.folder_loading import open_folder
from echo_personal_tool.presentation.window.language import reload_ui_language
from echo_personal_tool.presentation.window.layout_preferences import apply_layout_preferences
from echo_personal_tool.presentation.window.loaded_studies import on_loaded_studies
from echo_personal_tool.presentation.window.measurement_storage import request_saved_records
from echo_personal_tool.presentation.window.mmode_line import on_mmode_line_completed
from echo_personal_tool.presentation.window.overlay_position import restore_results_overlay_position
from echo_personal_tool.presentation.window.start_page_recents import refresh_start_page_recents
from echo_personal_tool.presentation.window.teichholz_ed import on_teichholz_ed_complete
from echo_personal_tool.presentation.window.teichholz_es import on_teichholz_es_complete

if TYPE_CHECKING:
    from echo_personal_tool.application.controller.burn_in import BurnInSource


class WindowSessionMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _applying_preferences: Any
    _has_loaded_study: Any
    _last_overlay_position: Any
    _saved_records_listing: Any
    _saved_records_pending: Any

    def _apply_user_preferences(self: Any, preferences: UserPreferences) -> None:
        # Re-entrancy guard: a stylesheet/flag change can re-enter through a
        # resize or show event (X11 ghost windows, crashed the app on theme
        # switch — 2026-10-25). The nested call must not start a second pass.
        if getattr(self, "_applying_preferences", False):
            return
        self._applying_preferences = True
        try:
            self._apply_user_preferences_inner(preferences)
        finally:
            self._applying_preferences = False

    def _apply_tool_button_gates(self: Any, preferences: UserPreferences) -> None:
        """Hide the experimental buttons the settings keep off (item 5).

        The row and the rail are the same table, so both take the filtered list
        from :func:`visible_buttons`; the patient line has one extra button of
        that branch («ЧСС») and takes a plain visibility flag.
        """
        specs = tool_buttons.visible_buttons(self._tool_button_state(), preferences)
        for widget in (self._tool_row, self._tool_rail):
            if widget is not None:
                widget.set_specs(specs)
        self._system_bar.set_heart_rate_visible(bool(getattr(preferences, "show_heart_rate_tools", False)))

    def _apply_layout_preferences(self: Any, preferences: UserPreferences) -> None:
        return apply_layout_preferences(self, preferences)

    def _apply_tool_strip_preferences(self: Any, document: LayoutConfigV2) -> None:
        """Push the caption switches to the row and the rail (item 1, no rebuild)."""
        if self._tool_row is not None:
            self._tool_row.set_labels_mode(document.tool_labels)
            self._tool_row.set_compact_allowed(document.compact_row)
        if self._tool_rail is not None:
            self._tool_rail.set_labels_mode(document.tool_labels)

    def _reload_status_labels(self: Any) -> None:
        """Refresh the permanent status-bar labels, which no widget reloads.

        They are plain ``QLabel``s added directly to the bar, so a live
        language switch would otherwise leave the old wording on screen.
        """
        label = getattr(self, "_persistence_label", None)
        if label is not None:
            label.setText(
                tr("persistence.ready")
                if self._user_preferences.measurement_persistence_enabled
                else tr("persistence.disabled")
            )
            label.setToolTip(tr("persistence.privacy"))
        warning = getattr(self, "_research_warning", None)
        if warning is not None:
            warning.setText(tr("layout.research_use_only"))

    def _reload_ui_language(self: Any) -> None:
        return reload_ui_language(self)

    def _on_results_overlay_position_changed(self: Any, x_ratio: float, y_ratio: float) -> None:
        self._last_overlay_position = (x_ratio, y_ratio)
        instance = self._controller.state_manager.snapshot.instance
        if instance is not None:
            self._instance_overlay_positions[instance.sop_instance_uid] = (x_ratio, y_ratio)
        if self._viewer.results_overlay_controller.is_pinned():
            study_uid = self._controller.resolve_study_uid(instance)
            self._study_overlay_positions[study_uid] = (x_ratio, y_ratio)

    def _restore_results_overlay_position(self: Any, instance_uid: str | None) -> None:
        return restore_results_overlay_position(self, instance_uid)

    def _on_gold_export_requested(self: Any, phase: str, frame_index: int, chamber: str) -> None:
        self._controller.save_gold_annotation(phase=phase, frame_index=frame_index, chamber=chamber)

    def _on_mmode_column_ready(self: Any, column: object, frame_index: object) -> None:
        if self._mmode_widget is not None and self._mmode_active:
            import numpy as np

            if isinstance(column, np.ndarray):
                self._mmode_widget.on_new_column(column)

    def _on_mmode_line_completed(self: Any, start: object, end: object) -> None:
        on_mmode_line_completed(self, start, end)

    def _on_teichholz_ed_complete(self: Any, measurements: Any) -> None:
        on_teichholz_ed_complete(self, measurements)

    def _on_teichholz_es_complete(self: Any, measurement: Any) -> None:
        on_teichholz_es_complete(self, measurement)

    def _wire_wl_persistence(self: Any) -> None:
        for slider_widget in (
            self._tool_panel.controls.window_slider,
            self._tool_panel.controls.level_slider,
            self._tool_panel.controls.dr_slider,
        ):
            slider_widget.slider().valueChanged.connect(self._persist_window_level_preferences)

    def _refresh_dicom_inspector(self: Any) -> None:
        instance = self._controller.state_manager.snapshot.instance
        path = instance.path if instance is not None and getattr(instance, "media_format", "dicom") == "dicom" else None
        self._tool_panel.load_dicom_inspector(path)

    def open_server_dialog(self: Any, *, preselect_study_uid: str | None = None) -> None:
        """Open the "load from server" dialog (also used at startup, D-27)."""
        if not self._profile_capabilities.server_dialog:
            return
        self._open_orthanc_dialog(preselect_study_uid=preselect_study_uid)

    def _reset_doppler_mode_override(self: Any) -> None:
        """Drop the explicit Doppler mode back to Auto on study open (Э2).

        The override is a per-study assumption (typically for MP4/JPEG clips
        without DICOM metadata); a new study starts from the DICOM mode.
        """
        self._tool_panel.reset_doppler_mode()
        self._viewer.doppler.reset_mode_override()
        self._sync_tool_panel_context()

    @_prof
    def _open_folder(self: Any) -> None:
        return open_folder(self)

    def _open_recent_folder(self: Any, path_text: str) -> None:
        if not self._profile_capabilities.recent_folders:
            return
        folder = Path(path_text)
        if not folder.is_dir():
            self._start_page.refresh_recent_places()
            self._show_status(tr("start_page.missing_folder"))
            return
        self._remember_session_source(SESSION_SOURCE_FOLDER, str(folder))
        self.open_folder_path(folder)

    def _continue_last_session(self: Any) -> None:
        if not self._profile_capabilities.continue_last_session:
            return
        source = self._user_preferences.last_session_source
        if source == SESSION_SOURCE_SERVER:
            self.open_server_dialog()
            return
        folder = Path(self._user_preferences.last_opened_folder) if self._user_preferences.last_opened_folder else None
        if folder is None or not folder.is_dir():
            self._start_page.set_continue_target(
                SESSION_SOURCE_FOLDER,
                str(folder or ""),
                date=self._user_preferences.last_session_date,
                clip_count=self._user_preferences.last_session_clip_count,
            )
            self._show_status(tr("start_page.missing_folder"))
            return
        self._remember_session_source(SESSION_SOURCE_FOLDER, str(folder))
        self.open_folder_path(folder)

    def _focus_start_page_search(self: Any) -> None:
        """Ctrl+F: focus the study-browser search while the start page shows.

        Registered window-wide like the other «main-window» actions, so the
        handler first checks that the empty-tab page is the visible surface;
        with a study open the key does nothing here (UI-7).
        """
        start_page = getattr(self, "_start_page", None)
        if start_page is None:
            return
        stack = getattr(self, "_viewer_stack", None)
        if stack is not None and stack.currentWidget() is not start_page:
            return
        start_page.focus_search()

    def _on_start_page_recent_study(self: Any, summary: object) -> None:
        """Open the folder or the server loader for a «Недавние исследования» row (Э5 §7.3)."""
        if not isinstance(summary, RecentStudySummary) or not summary.available:
            return
        if summary.origin == "server":
            self._open_orthanc_dialog(preselect_study_uid=summary.study_uid or None)
            return
        if summary.folder:
            self._open_recent_folder(summary.folder)
            return
        self._show_status(tr("start_page.recent_study_missing"))

    def _request_saved_records(self: Any, *, force: bool = False) -> object | None:
        return request_saved_records(self, force=force)

    def _on_saved_records_listed(self: Any, listing: object) -> None:
        """Worker result: cache it and re-render the start page block."""
        self._saved_records_pending = False
        self._saved_records_listing = listing
        if not getattr(self._user_preferences, "measurement_persistence_enabled", False):
            return
        self._refresh_start_page_recents()

    def _invalidate_saved_records(self: Any) -> None:
        """Drop the cached summaries after a save, delete or toggle change."""
        self._saved_records_listing = None

    def _refresh_start_page_recents(self: Any) -> None:
        refresh_start_page_recents(self)

    def _ask_frame_range(
        self: Any, instance: InstanceMetadata, *, offer_burn_in: bool = True
    ) -> FrameExportChoice | bool:
        """Ask «whole file or a consecutive frame range?» before an export.

        Returns the :class:`FrameExportChoice` — range (``None`` for the whole
        file), the privacy choice and whether the measurement layer is burned
        into the frames — or ``False`` when the user cancelled.
        ``offer_burn_in`` is ``False`` for callers that cannot draw the layer
        (a clip without measurements), so the switch is not offered there.
        """
        from echo_personal_tool.presentation.frame_range_export_dialog import (
            FrameExportChoice,
            FrameRangeExportDialog,
        )

        dialog = FrameRangeExportDialog(
            self,
            total_frames=max(1, instance.number_of_frames),
            offer_burn_in=offer_burn_in,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return False
        return FrameExportChoice(dialog.frame_range(), dialog.anonymize(), dialog.burn_in())

    def _on_export_mp4_requested(self: Any, instance: object) -> None:
        on_export_mp4_requested(self, instance)

    def _on_mp4_export_progress(self: Any, current: int, total: int) -> None:
        self._show_status(tr("status.mp4_export_progress", current=current, total=total))

    def _on_mp4_export_finished(self: Any, path: str) -> None:
        self._show_status(tr("status.mp4_exported", path=path))

    def export_burn_layer(self: Any, instance: object) -> BurnInSource | None:
        """The burn-in layer this window can offer for *instance*, if any.

        ``None`` means «do not even ask»: a clip with no measurements and no
        contour has nothing to burn, and offering the switch would promise a
        layer the export cannot draw.
        """
        controller = getattr(self, "_controller", None)
        if controller is None or not isinstance(instance, InstanceMetadata):
            return None
        # Deliberately not wrapped in a catch-all: exporting a file without the
        # layer the physician asked to burn in — and saying nothing — is worse
        # than a failure that surfaces.
        source = controller.burn_in_source(
            instance, length_display_unit=getattr(self._user_preferences, "length_display_unit", "mm")
        )
        return None if source.empty else source

    def _on_export_dcm_requested(self: Any, instance: object) -> None:
        if not check_window_permission(self, Permission.EXPORT_DATA):
            return
        from echo_personal_tool.presentation.dicom_export import request_dicom_export

        request_dicom_export(
            self,
            instance,
            self._ask_frame_range,
            self._show_status,
            self._on_dcm_export_failed,
            self.export_burn_layer(instance),
        )

    def _on_dismiss_doppler_hint_requested(self: Any, instance: object) -> None:
        # The warning is per open clip: dismissing it hides the manual
        # calibration hint even when a B-mode clip was misread as Doppler.
        if isinstance(instance, InstanceMetadata) and instance.clip_mode != "doppler":
            return
        self._viewer.doppler.dismiss_manual_calibration_hint()

    @_prof
    def _open_orthanc_dialog(self: Any, *, preselect_study_uid: str | None = None) -> None:
        self._download_coordinator.open_dialog(preselect_study_uid=preselect_study_uid)

    def _send_to_server(self: Any) -> None:
        self._download_coordinator.send_to_server()

    @_prof
    def _on_studies_loaded(self: Any, studies: object) -> None:
        try:
            with self._batch_study_surface_updates():
                on_loaded_studies(self, studies)
        except Exception:  # noqa: BLE001 - reviewed boundary
            self._abort_tab_load()
            raise

    def _autoload_first_instance(self: Any, study_list: list) -> None:
        """Show the new study at once: load its first clip without a click.

        Otherwise the viewer keeps the previous study's frame until the user
        picks a thumbnail by hand. Skipped when a tab switch just restored
        the tab's own instance (the caller reports it via ``_after_tab_loaded``).
        """
        for study in study_list:
            for series in study.series:
                for instance in series.instances:
                    self._gallery.select_instance(instance)
                    self._on_instance_selected(instance)
                    return

    def _set_start_page_visible(self: Any, visible: bool) -> None:
        """Empty tabs use the full surface; loaded tabs restore the workspace."""
        from echo_personal_tool.presentation.window.welcome_surface import select_welcome_surface

        select_welcome_surface(self, visible)

    def _sync_ctmr_surface(self: Any) -> None:
        """Re-evaluate the CT/MR surface for the currently active tab."""
        self._ctmr.sync()

    def show_empty_start_page(self: Any) -> None:
        """Show the empty-workspace page (also used by future empty tabs)."""
        self._has_loaded_study = False
        if self._multiview_mode:
            self._rebuild_layout()
        else:
            self._set_start_page_visible(True)
