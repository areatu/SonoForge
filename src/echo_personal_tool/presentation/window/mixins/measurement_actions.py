"""Feature methods for WindowMeasurementActions (extracted)."""

from __future__ import annotations

from typing import Any, Literal, cast

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.doppler_catalog import HEART_RATE_INTERVAL_LABEL
from echo_personal_tool.domain.models.user import Permission
from echo_personal_tool.keyboard_shortcuts import shortcut_label
from echo_personal_tool.presentation.coordinators.user_session_coordinator import check_window_permission
from echo_personal_tool.presentation.measurement_action import MeasurementAction
from echo_personal_tool.presentation.strain_window import StrainWindow
from echo_personal_tool.presentation.viewer.compare_tools import start_hint
from echo_personal_tool.presentation.window.chamber_contour import start_chamber_contour
from echo_personal_tool.presentation.window.contour_completed import on_contour_completed
from echo_personal_tool.presentation.window.heart_rate import on_heart_rate_requested
from echo_personal_tool.presentation.window.measure_action import on_measure_action
from echo_personal_tool.presentation.window.measurement_requests import (
    on_caliper_requested,
    on_fps_override_requested,
    on_heart_rate_result,
)
from echo_personal_tool.presentation.window.reset_measurements import on_reset_measurements_requested
from echo_personal_tool.presentation.window.speckle import on_speckle_result_ready, on_speckle_tracking_requested
from echo_personal_tool.presentation.window.strain_curves import on_strain_curves_requested


class WindowMeasurementActionsMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _lav_bi_active: Any
    _manual_ed_frame: Any
    _manual_es_frame: Any
    _ste_position: Any
    _strain_window: Any

    def _on_measure_action(
        self: Any,
        action: object,
        view: str,
        phase: str,
        extra: str = "",
    ) -> None:
        on_measure_action(self, action, view, phase, extra)

    def _on_spline_area_requested(self: Any) -> None:
        from echo_personal_tool.presentation.window.teichholz_es import cancel_conflicting_planar_tool

        self._tool_panel.measure.clear_action_highlight()
        cancel_conflicting_planar_tool(self)
        if self._viewer.start_generic_area_contour():
            self._viewer.clear_frame_overlay()
            self._show_status(tr("status.area_tool"))
        else:
            self._show_status("Load a frame first (or finish the active tool)")

    def _on_spline_volume_requested(self: Any) -> None:
        from echo_personal_tool.presentation.window.teichholz_es import cancel_conflicting_planar_tool

        self._tool_panel.measure.clear_action_highlight()
        cancel_conflicting_planar_tool(self)
        if self._viewer.start_generic_volume_contour():
            self._viewer.clear_frame_overlay()
            self._show_status(tr("status.volume_tool"))
        else:
            self._show_status("Load a frame first (or finish the active tool)")

    def _on_doppler_peak_tool(self: Any, label: str | None = None) -> None:
        if not self._ensure_doppler_ready():
            return
        self._viewer.doppler.set_tool_mode("peak", peak_label=label or "E")
        self._show_status(tr("status.doppler_peak_tool", label=label or "E"))

    def _on_doppler_mitral_inflow(self: Any) -> None:
        if not self._ensure_doppler_ready(require_time=True):
            return
        if self._viewer.doppler.start_mitral_inflow_workflow():
            self._show_status(tr("status.mitral_inflow_tool"))
        else:
            self._show_status(tr("status.load_first_frame_doppler"))

    def _on_doppler_interval_tool(self: Any, label: str | None = None) -> None:
        if not self._ensure_doppler_ready(require_time=True):
            return
        self._viewer.doppler.set_tool_mode("interval", interval_label=label or "DT")
        if label == HEART_RATE_INTERVAL_LABEL:
            self._show_status(tr("status.doppler_heart_rate_tool"))
        else:
            self._show_status(tr("status.doppler_interval_tool", label=label or "DT"))

    def _on_doppler_trace_tool(self: Any, trace_label: str = "VTI") -> None:
        if not self._ensure_doppler_ready(require_time=True):
            return
        self._viewer.doppler.set_tool_mode("trace", trace_label=trace_label)
        self._show_status(tr("status.doppler_trace_tool", trace_label=trace_label))

    def _on_doppler_trace_auto(self: Any) -> None:
        if not self._ensure_doppler_ready(require_time=True):
            return
        if self._viewer.doppler.start_vti_auto_trace():
            self._show_status(tr("status.vti_auto_trace"))
        else:
            self._show_status(tr("status.load_first_frame_doppler"))

    def _on_doppler_trace_auto_region(self: Any, trace_label: str) -> None:
        if not self._ensure_doppler_ready(require_time=True):
            return
        self._viewer.doppler.set_tool_mode("autovti_region", trace_label=trace_label)
        self._show_status(tr("status.autovti_region_tool", trace_label=trace_label))

    def _on_rv_s_prime(self: Any) -> None:
        if not self._ensure_doppler_ready():
            return
        self._viewer.doppler.set_tool_mode("peak", peak_label="s_prime_rv")
        self._show_status(tr("status.rv_s_prime_tool"))

    def _on_rv_fac(self: Any) -> None:
        phase = "ES" if self._rv_fac_awaiting_es else "ED"
        if not start_chamber_contour(
            self,
            "RV",
            phase,
            "A4C",
            overlay=f"RV FAC {phase}: TV lateral → septal → free wall",
            status=f"RV FAC {phase}: 1) TV lateral  2) TV septal  3) free wall · Enter — {tr('status.ready_done', line='confirm')}",
        ):
            self._show_status(f"Load a frame first or cancel the active tool ({shortcut_label('cancel_tool')})")

    def _on_caliper_requested(self: Any, label: str | None = None) -> None:
        return on_caliper_requested(self, label)

    def _on_mmode_caliper_requested(self: Any) -> None:
        if self._viewer.mmode.start_vertical_caliper():
            self._show_status(tr("status.mmode_caliper_tool"))
        else:
            self._show_status("M-mode calibration required")

    def _on_mmode_time_hr_from_menu(self: Any) -> None:
        """Start horizontal time/HR caliper in the current viewer window (no anatomical M-mode panel)."""
        if not self._viewer.mmode.is_calibrated():
            self._viewer.mmode.try_apply_from_dicom_or_heuristic()

        if not self._viewer.mmode.is_calibrated():
            self._viewer.mmode.start_panel_calibration()
            self._show_status(tr("status.mmode_calibration_start"))
            return

        if self._viewer.start_linear_caliper_for("Time"):
            self._show_status(tr("status.mmode_time_ready"))
        else:
            self._show_status("M-mode calibration required")

    def _on_diameter_compare_requested(self: Any, kind: str = "diameter") -> None:
        if self._viewer.start_diameter_compare(kind=kind):
            self._show_status(tr(start_hint(kind)))
        else:
            self._show_status("Load a frame first")

    @_prof
    @_prof
    def _on_reset_measurements_requested(self: Any) -> None:
        on_reset_measurements_requested(self)

    def _on_calibration_requested(self: Any) -> None:
        if not check_window_permission(self, Permission.EDIT_MEASUREMENTS):
            return
        if self._multiview_tool_blocked("calibration"):
            return
        if self._viewer._current_frame is None:
            self._show_status("Load a frame first")
            return
        self._viewer.toggle_calibration_caliper()
        if self._viewer.is_calibration_active:
            self._show_status(tr("status.calibration_bmode_click", cancel_key=shortcut_label("cancel_tool")))
        else:
            self._show_status(tr("status.calibration_cancelled"))

    def _on_heart_rate_requested(self: Any) -> None:
        on_heart_rate_requested(self)

    def _on_heart_rate_result(self: Any, bpm: float, confidence: float, method: str) -> None:
        return on_heart_rate_result(self, bpm, confidence, method)

    def _on_heart_rate_failed(self: Any, error: str) -> None:
        self._show_status(f"HR estimation failed: {error}")

    def _on_fps_override_requested(self: Any) -> None:
        return on_fps_override_requested(self)

    def _get_current_frame_index(self: Any) -> int | None:
        snapshot = self._controller.state_manager.snapshot
        if snapshot.instance is None:
            return None
        return cast(int | None, snapshot.current_frame_index)

    def _mark_current_frame_as_ed(self: Any) -> None:
        idx = self._get_current_frame_index()
        if idx is None:
            self._show_status("Load a frame first")
            return
        self._manual_ed_frame = idx
        self._show_status(tr("status.ed_frame", idx=idx))

    def _mark_current_frame_as_es(self: Any) -> None:
        idx = self._get_current_frame_index()
        if idx is None:
            self._show_status("Load a frame first")
            return
        self._manual_es_frame = idx
        self._show_status(tr("status.es_frame", idx=idx))

    def _on_speckle_tracking_requested(self: Any) -> None:
        on_speckle_tracking_requested(self)

    def _reset_strain_window(self: Any) -> None:
        """Drop the strain window; it is built in the language it opened in."""
        window = self._strain_window
        if window is not None:
            self._strain_window = None
            window.close()

    def _ensure_strain_window(self: Any) -> StrainWindow:
        if self._strain_window is None:
            # Top-level window (no parent) so it is raised above a maximized or
            # fullscreen main window instead of only becoming visible after the
            # main window is closed.
            self._strain_window = StrainWindow()
            self._strain_window.closed.connect(self._on_strain_window_closed)
            # Stress-echo WMSI scoring (plan А.11): the window edits the session.
            self._strain_window.stress_echo_changed.connect(self._controller.set_stress_echo)
        return cast(StrainWindow, self._strain_window)

    def _on_speckle_result_ready(self: Any, result: object) -> None:
        on_speckle_result_ready(self, result)

    def _on_ste_view_selected(self: Any, view: str) -> None:
        """Record which apical view (A4C/A2C/A3C) the current clip represents.

        The choice is remembered on the main window and forwarded to the STE
        settings dialog (which the contours were drawn on), the results-window
        position label and the JSON export.
        """
        self._ste_position = view.upper()
        self._show_status(tr("status.strain_pos_selected", view=self._ste_position))

    def _on_strain_curves_requested(self: Any) -> None:
        return on_strain_curves_requested(self)

    @staticmethod
    def _format_speckle_preset_name(preset_name: str) -> str:
        mapping = {
            "standard": "Standard",
            "research": "Research",
            "debug": "Debug",
        }
        return mapping.get(preset_name, preset_name)

    def _on_doppler_calibration_requested(self: Any) -> None:
        if not check_window_permission(self, Permission.EDIT_MEASUREMENTS):
            return
        if self._multiview_tool_blocked("doppler_calibration"):
            return
        if self._viewer._current_frame is None:
            self._show_status("Load a frame first")
            return
        if self._viewer.doppler.start_scale_calibration():
            self._show_status(self._viewer.doppler.calibration_prompt())
        else:
            self._show_status(tr("status.load_first_frame"))

    def _on_manual_simpson_requested(self: Any, view: str, phase: str) -> None:
        if self._viewer.start_contour(phase=phase, view=view, chamber="LV"):
            self._viewer.clear_frame_overlay()
            self._viewer.append_frame_overlay(f"Manual LV {view} {phase}: annulus septal → lateral → apex")
            self._show_status(f"Manual Simpson {view} {phase}: click annulus septal, lateral, apex")
        else:
            self._show_status(f"Load a frame first or cancel the active tool ({shortcut_label('cancel_tool')})")

    def _on_mbs_simpson_requested(self: Any, view: str, phase: str) -> None:
        if view.upper() not in {"A4C", "A2C"}:
            self._show_status(tr("app.segmentation_unavailable"))
            return
        self._controller.set_simpson_workflow_context(phase=phase, view=view, chamber="LV")
        self._viewer.clear_frame_overlay()
        self._viewer.append_frame_overlay(tr("status.lv_auto_segmenting", view=view, phase=phase))
        self._controller.request_auto_segment(phase=phase, view=view, chamber="LV")

    def _maybe_prompt_es_auto(
        self: Any,
        view: str,
        phase: str,
        *,
        mode: Literal["manual", "mbs"],
    ) -> None:
        if phase.upper() != "ED":
            return
        view_label = "4C" if view.upper() == "A4C" else "2C"
        es_name = "ESV Auto" if mode == "mbs" else "Systole"
        status = tr("status.lv_go_systole", es_name=es_name, view_label=view_label)
        if self._controller.state_manager.snapshot.effective_pixel_spacing is None:
            status += tr("status.lv_no_pixel_spacing", calibration_key=shortcut_label("calibration_toggle"))
        self._show_status(status)
        self._viewer.append_frame_overlay(status)

    def _on_es_button_pressed(self: Any, view: str, phase: str) -> None:
        del view, phase

    def _on_lv2d_all_diastole(self: Any) -> None:
        if self._multiview_tool_blocked("lv2d"):
            return
        self._tool_panel.measure.clear_action_highlight()
        if self._viewer.start_linear_caliper_sequence(("IVSd", "LVEDD", "LVPWd")):
            self._viewer.clear_frame_overlay()
            self._viewer.append_frame_overlay(tr("status.lv_diastole_overlay"))
            self._show_status(tr("status.lv_diastole_sequence"))
        else:
            self._show_status(tr("status.load_frame"))

    def _on_organ_volume_requested(self: Any) -> None:
        """General ultrasound volume: three independent distance calipers.

        The three dimensions of one organ are measured on whatever frame or clip
        shows them best, so the sequence is resumed from the study instead of
        restarting here: two dimensions measured on the first frame, a press on
        another frame and the third caliper completes the same triplet.  The
        segments are independent (``chain=False``) — a width does not start
        where the length ended.  ``organ_volumes.derived_volumes`` computes the
        millilitres from the three labels once they are in the study, so the
        button only arms the caliper; the volume appears in the on-image results
        and in the report without a fourth click.
        """
        from echo_personal_tool.domain.services.organ_volumes import organ_volume_remaining_labels

        self._tool_panel.measure.clear_action_highlight()
        labels = organ_volume_remaining_labels(
            [measurement.label for measurement in self._controller.study_linear_measurements()]
        )
        if self._viewer.start_linear_caliper_sequence(labels, chain=False):
            self._viewer.clear_frame_overlay()
            self._viewer.append_frame_overlay(tr("status.organ_volume_sequence"))
            self._show_status(tr("status.organ_volume_sequence"))
        else:
            self._show_status(tr("status.load_frame"))

    def _on_linear_caliper_sequence_completed(self: Any) -> None:
        from echo_personal_tool.presentation.window.teichholz_es import handle_mmode_lv_sequence_completed

        # A resumed triplet may be armed from its second dimension on, so the
        # whole «ORGAN-VOL-» family — not only the first label — is the marker.
        if any(label.startswith("ORGAN-VOL-") for label in self._viewer.last_caliper_sequence()):
            self._show_status(tr("status.organ_volume_done"))
            return
        if handle_mmode_lv_sequence_completed(self, MeasurementAction.TEICHHOLZ_ES):
            return
        self._tool_panel.measure.highlight_action(MeasurementAction.LV2D_ES)
        # The diastole sequence is the first half of one measurement pair: the
        # operator scrolls the cine to the systolic frame and that click is
        # already LVIDs (ТЗ 2026-10-23, п. 2) — the panel shortcut is worth
        # using only when the second half continues by itself.  The chain is
        # resolved on the click, because scrolling cancels a running tool.
        if not self._viewer.is_protocol_active():
            self._viewer.arm_next_caliper("LVESD")
        self._show_status(tr("status.lv_diastole_done"))

    def _on_lv2d_es(self: Any) -> None:
        if self._multiview_tool_blocked("lv2d_es"):
            return
        if self._viewer.start_linear_caliper_for("LVESD"):
            self._show_status(tr("status.lv_systole_place"))
        else:
            self._show_status(tr("status.load_frame"))

    def _has_chamber_contour(self: Any, chamber: str, view: str, phase: str) -> bool:
        for contour in self._controller.state_manager.snapshot.contours:
            if (
                contour.chamber.upper() == chamber.upper()
                and contour.view.upper() == view.upper()
                and contour.phase.upper() == phase.upper()
            ):
                return True
        return False

    def _on_la_diameter(self: Any) -> None:
        if self._viewer.start_linear_caliper_for("LA"):
            self._show_status("Left atrium: place AP diameter caliper")
        else:
            self._show_status("Load a frame first")

    def _on_lav_4c(self: Any) -> None:
        self._lav_bi_active = False
        if not start_chamber_contour(
            self,
            "LA",
            "ES",
            "A4C",
            overlay=tr("status.lav4c_overlay"),
            status=tr("status.lav4c_status"),
        ):
            self._show_status(f"Load a frame first or cancel the active tool ({shortcut_label('cancel_tool')})")

    def _on_lav_4c_auto(self: Any) -> None:
        """Trigger LA auto-segmentation on current A4C ES frame."""
        self._viewer.clear_frame_overlay()
        self._viewer.append_frame_overlay(tr("status.lav4c_auto_overlay"))
        self._controller.request_la_auto_segment()

    def _on_ra_diameter(self: Any) -> None:
        if self._viewer.start_linear_caliper_for("RA"):
            self._show_status("Right atrium: place diameter caliper")
        else:
            self._show_status("Load a frame first")

    def _on_ra_area(self: Any) -> None:
        if not start_chamber_contour(
            self,
            "RA",
            "ES",
            "A4C",
            overlay=tr("status.ra_s_overlay"),
            status=tr("status.ra_s_status"),
        ):
            self._show_status(f"Load a frame first or cancel the active tool ({shortcut_label('cancel_tool')})")

    def _on_rav_volume(self: Any) -> None:
        if start_chamber_contour(
            self,
            "RA",
            "ES",
            "A4C",
            overlay="RAV 4C: TV septal → lateral → apex",
            status=tr("status.rav4c_status"),
        ):
            pass
        else:
            self._show_status(f"Load a frame first or cancel the active tool ({shortcut_label('cancel_tool')})")

    def _on_contour_completed(self: Any, contour: object) -> None:
        on_contour_completed(self, contour)

    def _on_rv_basal(self: Any) -> None:
        if self._viewer.start_linear_caliper_for("RV basal"):
            self._show_hint("RV: place basal diameter caliper")
        else:
            self._show_status("Load a frame first")
