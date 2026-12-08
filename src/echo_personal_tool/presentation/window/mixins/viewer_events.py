"""Feature methods for WindowViewerEvents (extracted)."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.multiview import PaneId, PlaybackMode
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.presentation.window.frame_loaded import on_frame_loaded
from echo_personal_tool.presentation.window.instance_selected import on_instance_selected
from echo_personal_tool.presentation.window.phase_timeline import sync_phase_timeline
from echo_personal_tool.presentation.window.properties_panel import update_properties_panel
from echo_personal_tool.presentation.window.restore_frame_tools import restore_doppler_for_current_frame
from echo_personal_tool.presentation.window.results_overlay_sync import sync_results_overlay
from echo_personal_tool.presentation.window.state_changed import on_state_changed
from echo_personal_tool.presentation.window.status_bar import apply_status_bar_tokens


class WindowViewerEventsMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _slider_navigating: Any

    def _wire_gallery_signals(self: Any) -> None:
        """Connect the clip gallery's signals (kept out of __init__'s length budget)."""
        self._gallery.instance_selected.connect(self._on_instance_selected)
        self._gallery.export_mp4_requested.connect(self._on_export_mp4_requested)
        self._gallery.export_dcm_requested.connect(self._on_export_dcm_requested)
        self._gallery.dismiss_doppler_hint_requested.connect(self._on_dismiss_doppler_hint_requested)
        self._gallery.open_in_pane_requested.connect(
            lambda instance, side: self._comparison.open_in_pane(instance, side)
        )

    def _wire_viewer_controller_providers(self: Any) -> None:
        self._viewer.set_last_segment_roi_provider(lambda: self._controller.last_segment_roi_xyxy)
        self._viewer.set_fusion_result_provider(lambda: self._controller.fusion_result)
        self._viewer.set_la_assist_provider(
            self._controller.request_la_assist_for_manual,
            self._controller.la_assist_contour_ready,
        )
        # A manual Doppler calibration (and the wizard ROI that precedes it)
        # makes the calibrated zone a Doppler context even when the file is
        # tagged as B-mode — common on Samsung — so the panel must offer the
        # Doppler tools right away, not on the next study-state change.
        self._viewer.doppler_calibration_changed.connect(lambda *_: self._sync_tool_panel_context())
        self._viewer.spectral_calibration_completed.connect(lambda *_: self._sync_tool_panel_context())

    def _on_instance_selected(self: Any, selected: object) -> None:
        on_instance_selected(self, selected)

    def _sync_phase_timeline(self: Any, state: ViewerState, instance_uid: str | None) -> None:
        sync_phase_timeline(self, state, instance_uid)

    def _on_phase_timeline_ready(self: Any, timeline: object, instance_uid: str, generation: int) -> None:
        self._phase_workers.pop(generation, None)
        if generation != self._phase_timeline_generation or instance_uid != self._phase_timeline_uid:
            return
        cache_key = (
            instance_uid,
            getattr(timeline, "n_frames", 0),
            self._phase_timeline_key[-1] if self._phase_timeline_key else None,
        )
        self._phase_timelines[cache_key] = timeline
        self._viewer.set_phase_timeline(timeline)
        self._show_phase_markers_hint(instance_uid, timeline)

    def _show_phase_markers_hint(self: Any, instance_uid: str | None, timeline: object) -> None:
        """Speak the D/S result after an explicit «D/S маркеры» request only."""
        forced = getattr(self, "_phase_markers_forced_uids", None) or set()
        if not instance_uid or instance_uid not in forced:
            return
        if not getattr(timeline, "markers", lambda: ())():
            self._show_hint(tr("status.ds_markers_no_signal"))
        else:
            self._show_hint(tr("status.ds_markers_found"))

    def _on_frame_loaded(self: Any, pixels: object) -> None:
        on_frame_loaded(self, pixels)

    def _on_slider_frame_selected(self: Any, index: int) -> None:
        if (
            self._multiview_enabled()
            and self._multiview.session.playback_mode is not PlaybackMode.INDEPENDENT
            and self._multiview.session.is_playing
        ):
            # Manual positioning in a synchronised mode moves the shared playhead.
            self._multiview.seek_marker(PaneId.LEFT, index)
            return
        self._slider_navigating = True
        self._controller.state_manager.set_frame(index)

    def _show_status(self: Any, message: str) -> None:
        """Load/function status — bottom status bar only.

        The top system bar keeps just the study/file name; tool prompts go to
        the viewer's black hint strip via :meth:`_show_hint`.
        """
        if self.statusBar():
            self.statusBar().showMessage(message)

    def apply_status_bar_tokens(self: Any) -> None:
        return apply_status_bar_tokens(self)

    def _show_hint(self: Any, message: str) -> None:
        """Tool prompt shown in the viewer's black hint strip."""
        self._viewer.set_hint(message)

    @_prof
    @_prof
    def _on_state_changed(self: Any, state: object) -> None:
        on_state_changed(self, state)

    def _update_properties_panel(self: Any, state: ViewerState) -> None:
        update_properties_panel(self, state)

    def _restore_doppler_for_current_instance(self: Any) -> None:
        restore_doppler_for_current_frame(self)

    def _on_doppler_frame_changing(self: Any, previous_frame: int, dto: object) -> None:
        from echo_personal_tool.domain.models.doppler import DopplerMeasurementDTO

        instance = self._controller.state_manager.snapshot.instance
        if instance is None:
            return
        if isinstance(dto, DopplerMeasurementDTO):
            self._controller.save_doppler_for_frame(
                instance.sop_instance_uid,
                previous_frame,
                dto,
            )
        calibration = self._viewer.doppler.get_calibration_state()
        if calibration is not None:
            self._controller.save_doppler_calibration_for_frame(
                instance.sop_instance_uid,
                previous_frame,
                calibration,
            )

    def _on_vessel_accept_requested(self: Any, measurement: object) -> None:
        from echo_personal_tool.domain.models.vessel_measurement import VesselMeasurement

        if not isinstance(measurement, VesselMeasurement):
            return
        if self._controller.accept_vessel_measurement(measurement):
            self._show_status(tr("status.vessel_accepted"))

    def _restore_mmode_for_current_instance(self: Any) -> None:
        instance = self._controller.state_manager.snapshot.instance
        if instance is None:
            return
        calibration = self._controller.get_mmode_calibration_for_instance(instance.sop_instance_uid)
        self._viewer.mmode.restore_state(calibration)

    def _ensure_mmode_ready_for_tapse(self: Any) -> bool:
        if self._viewer.mmode.is_calibrated():
            return True
        instance = self._controller.state_manager.snapshot.instance
        if instance is not None:
            saved = self._controller.get_mmode_calibration_for_instance(instance.sop_instance_uid)
            if saved is not None:
                self._viewer.mmode.apply_calibration_state(saved)
                return True
        if self._viewer.mmode.try_apply_from_dicom_or_heuristic():
            state = self._viewer.mmode.calibration_state
            if state is not None:
                self._controller.on_mmode_calibration_changed(state)
            return True
        if self._viewer.mmode.start_panel_calibration():
            self._show_status(tr("status.mmode_tapse_click"))
        else:
            self._show_status(tr("status.load_first_frame_mmode"))
        return False

    @_prof
    @_prof
    def _sync_results_overlay(self: Any, state: object) -> None:
        sync_results_overlay(self, state)
