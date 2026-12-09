"""Feature methods for ViewerTools (extracted)."""

from __future__ import annotations

from typing import Any, cast

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.contour import RV_FREE_WALL_CHAMBER
from echo_personal_tool.domain.models.doppler_roi import DopplerSpectrogramRoi
from echo_personal_tool.domain.models.frame_panels import FramePanelLayout
from echo_personal_tool.presentation import ecg_strip_loader
from echo_personal_tool.presentation.viewer.compare_activation import (
    activate_generic_dist_caliper,
    start_area_compare,
    start_diameter_compare,
    start_vessel_stenosis_area,
    start_vessel_stenosis_diameter,
)
from echo_personal_tool.presentation.viewer.compare_press import (
    build_comparison_s_overlay,
    build_stenosis_area_overlay,
    build_stenosis_diameter_overlay,
)
from echo_personal_tool.presentation.viewer.compare_tools import resolve_frame_panels
from echo_personal_tool.presentation.viewer.crosshair import (
    clear_crosshair,
    crosshair_panel_bounds,
    ensure_crosshair_graphics,
    measurement_crosshair_active,
    update_measurement_crosshair,
)
from echo_personal_tool.presentation.viewer.frame_panels import refresh_frame_panel_layout
from echo_personal_tool.presentation.viewer.hint_bar import position_hint_bar, refresh_hint_theme, show_hint
from echo_personal_tool.presentation.viewer.linear_caliper_press import begin_linear_caliper, cycle_caliper_label
from echo_personal_tool.presentation.viewer.mmode_controller import MModeCalibrationKind
from echo_personal_tool.presentation.viewer.viewport_cursor import apply_viewport_cursor


class ViewerToolsMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _calibration_active: Any
    _calibration_kind: Any
    _calibration_start_y: Any
    _calibration_x: Any
    _caliper_repeat_mode: Any
    _caliper_sequence: Any
    _caliper_sequence_size: Any
    _caliper_unchained_sequence: Any
    _dist_serial: Any
    _last_caliper_sequence_labels: Any

    @_prof
    def toggle_linear_caliper(self: Any) -> None:
        if self._linear_caliper_active:
            self._clear_linear_caliper()
            return
        self._clear_calibration_caliper()
        self.activate_generic_dist_caliper()

    def start_diameter_compare(self: Any, *, kind: str = "diameter") -> bool:
        return start_diameter_compare(self, kind=kind)

    def start_area_compare(self: Any, *, kind: str = "area") -> bool:
        return start_area_compare(self, kind=kind)

    def _handle_area_compare_contour(self: Any, contour: Contour) -> None:
        self._compare_press_controller.handle_area_contour(contour)

    def _build_comparison_s_overlay(self: Any) -> str:
        return build_comparison_s_overlay(self._comparison_state)

    def start_vessel_stenosis_diameter(self: Any) -> bool:
        return start_vessel_stenosis_diameter(self)

    def start_vessel_stenosis_area(self: Any) -> bool:
        return start_vessel_stenosis_area(self)

    def _build_stenosis_diameter_overlay(self: Any) -> str:
        return build_stenosis_diameter_overlay(
            self._comparison_state,
            self._length_display_unit,
            self._vessel_measurement_mode or self._tenth_mm_precision,
        )

    def _build_stenosis_area_overlay(self: Any) -> str:
        return build_stenosis_area_overlay(self._comparison_state)

    def _handle_stenosis_area_contour(self: Any, contour: Contour) -> None:
        self._compare_press_controller.handle_stenosis_area_contour(contour)

    def activate_generic_dist_caliper(self: Any) -> str | None:
        """Start click-click caliper with the next DistN label; return label or None."""
        return activate_generic_dist_caliper(self)

    def reset_dist_caliper_serial(self: Any) -> None:
        self._dist_serial = 1

    @property
    def dist_caliper_serial(self: Any) -> int:
        return cast(int, self._dist_serial)

    @property
    def is_linear_caliper_active(self: Any) -> bool:
        return cast(bool, self._linear_caliper_active)

    @property
    def is_caliper_repeat_mode(self: Any) -> bool:
        """True while the generic caliper stays armed for multiple measurements."""
        return cast(bool, self._caliper_repeat_mode and self._linear_caliper_active)

    @_prof
    def toggle_calibration_caliper(self: Any) -> None:
        self._calibration_press_controller.toggle_caliper(self)

    @_prof
    def start_calibration_caliper(self: Any) -> bool:
        return cast(bool, self._calibration_press_controller.start_caliper(self))

    def current_instance_uid(self: Any) -> str | None:
        if self._current_state is None or self._current_state.instance is None:
            return None
        return cast(str | None, self._current_state.instance.sop_instance_uid)

    def _current_frame_index(self: Any) -> int | None:
        if self._current_state is None:
            return None
        return cast(int | None, self._current_state.current_frame_index)

    def set_hint(self: Any, text: str) -> None:
        """Show a tool prompt in the viewer's black hint strip (empty text hides it)."""
        show_hint(self, text)

    def _position_hint_bar(self: Any) -> None:
        position_hint_bar(self)

    def refresh_hint_theme(self: Any) -> None:
        """Re-apply the hint overlay style after a theme switch."""
        refresh_hint_theme(self)

    def set_vessel_measurement_mode(self: Any, enabled: bool) -> None:
        self._vessel_tools_controller.set_measurement_mode(enabled)

    def _vessel_spatial_calibration_ready(self: Any) -> bool:
        return cast(bool, self._vessel_tools_controller.spatial_calibration_ready())

    def is_vessel_available(self: Any) -> bool:
        return cast(bool, self._vessel_tools_controller.is_available())

    def start_vessel_psv(self: Any, site_label: str = "") -> bool:
        return cast(bool, self._vessel_tools_controller.start_psv(site_label))

    def start_vessel_auto_trace(self: Any, preset: str = "normal", direction: str | None = None) -> bool:
        """Run the auto-trace envelope over the current Doppler frame."""
        return cast(bool, self._vessel_tools_controller.start_auto_trace(preset, direction))

    def _show_vessel_sensitivity_overlay(self: Any) -> None:
        self._vessel_tools_controller.show_sensitivity_overlay()

    def _position_vessel_sensitivity_overlay(self: Any) -> None:
        self._vessel_tools_controller.position_sensitivity_overlay()

    def average_vessel_cycles(self: Any) -> bool:
        """Average PSV/EDV over up to 3 ECG cycles."""
        return cast(bool, self._vessel_tools_controller.average_cycles())

    def _update_vessel_cycle_selection_label(self: Any) -> None:
        self._vessel_tools_controller.update_cycle_selection_label()

    def _restore_vessel_average_label(self: Any) -> None:
        self._vessel_tools_controller.restore_average_label()

    def accept_vessel_measurement(self: Any) -> bool:
        return cast(bool, self._vessel_tools_controller.accept_measurement())

    def clear_vessel_measurement(self: Any) -> bool:
        return cast(bool, self._vessel_tools_controller.clear_measurement())

    def show_ecg_strip(self: Any) -> None:
        ecg_strip_loader.show_ecg_strip(self)

    def hide_ecg_strip(self: Any) -> None:
        ecg_strip_loader.hide_ecg_strip(self)

    def set_ecg_waveform_for_strip(self: Any, ecg: object | None) -> None:
        ecg_strip_loader.set_ecg_waveform_for_strip(self, ecg)

    def set_cardiac_cycles_for_strip(self: Any, cycles: object) -> None:
        ecg_strip_loader.set_cardiac_cycles_for_strip(self, cycles)

    def highlight_ecg_cycle_for_strip(self: Any, cycle_index: int | None) -> None:
        ecg_strip_loader.highlight_ecg_cycle_for_strip(self, cycle_index)

    def _load_ecg_for_strip(self: Any) -> None:
        """Load ECG for the strip; shows it only when a usable waveform exists."""
        ecg_strip_loader.load_ecg_for_strip(self)

    def _arm_doppler_velocity_calibration(self: Any, x: float, start_y: float | None) -> None:
        self._calibration_kind = "doppler_velocity"
        self._calibration_active = True
        self._calibration_x = x
        self._calibration_start_y = start_y

    def _show_doppler_message(self: Any, text: str, show: bool) -> None:
        self._measurement_label.setText(text)
        if show:
            self._measurement_label.show()

    def _arm_mmode_calibration(self: Any, kind: MModeCalibrationKind, x: float | None) -> None:
        """Arm the generic calibration caliper for an M-mode step (x: depth caliper column)."""
        self._calibration_kind = kind
        self._calibration_active = True
        if x is not None:
            self._calibration_x = x
        self._calibration_start_y = None

    def _apply_viewport_cursor(self: Any) -> None:
        apply_viewport_cursor(self)

    def _refresh_frame_panel_layout(self: Any) -> None:
        refresh_frame_panel_layout(self)

    def _resolve_frame_panels(self: Any) -> FramePanelLayout | None:
        """Vendor panel geometry with the user's spectral zone applied.

        The merge rule lives in ``compare_tools.resolve_frame_panels`` so the
        hint veto and the tests read the very same rule.
        """
        if self._frame_panel_layout is None:
            self._refresh_frame_panel_layout()
        return resolve_frame_panels(self._frame_panel_layout, self.doppler.spectral_zone())

    def _crosshair_panel_bounds(self: Any) -> DopplerSpectrogramRoi | None:
        return crosshair_panel_bounds(self)

    def _measurement_crosshair_active(self: Any) -> bool:
        return measurement_crosshair_active(self)

    def _ensure_crosshair_graphics(self: Any) -> None:
        ensure_crosshair_graphics(self)

    def _clear_crosshair(self: Any) -> None:
        clear_crosshair(self)

    def _update_measurement_crosshair(self: Any, x: float, y: float) -> None:
        update_measurement_crosshair(self, x, y)

    def finish_calibration(self: Any) -> bool:
        return False

    @property
    def is_calibration_active(self: Any) -> bool:
        return cast(bool, self._calibration_active)

    def start_linear_caliper_for(self: Any, label: str) -> bool:
        # Anatomical calipers are single-shot; only the generic Dist caliper
        # (activate_generic_dist_caliper) re-arms itself after each commit.
        self._caliper_repeat_mode = False
        self.mmode.reset_session_vertical_labels()
        self._caliper_sequence = []
        self._caliper_sequence_size = 0
        self._caliper_unchained_sequence = False
        self._last_caliper_sequence_labels = ()
        return begin_linear_caliper(self, label)

    def activate_linear_caliper(self: Any) -> bool:
        """Start (or restart) click-click caliper for the next Dist label."""
        self._clear_calibration_caliper()
        return self.activate_generic_dist_caliper() is not None

    @_prof
    def start_linear_caliper_sequence(self: Any, labels: tuple[str, ...], *, chain: bool = True) -> bool:
        """Arm a multi-segment caliper sequence.

        ``chain=True`` is the anatomical convention (Teichholz, LV diastole):
        the next segment starts where the previous one ended, because the
        segments describe one continuous structure.  ``chain=False`` starts
        every segment at the first click: the three dimensions of «объём по
        трём измерениям» are independent lengths of one organ, and a chained
        second dimension would begin at the end of the first one.  Either way
        the caller names only the segments that are still missing, so a
        sequence can be resumed on another frame or clip.
        """
        if not labels:
            return False
        self._caliper_repeat_mode = False
        self.mmode.reset_session_vertical_labels()
        self._caliper_sequence = list(labels[1:])
        self._caliper_sequence_size = len(labels)
        self._caliper_unchained_sequence = not chain
        self._last_caliper_sequence_labels = tuple(labels)
        return begin_linear_caliper(self, labels[0])

    def last_caliper_sequence(self: Any) -> tuple[str, ...]:
        """Labels of the last started caliper sequence (empty for a single one)."""
        return cast(tuple[str, ...], self._last_caliper_sequence_labels)

    def cycle_caliper_label(self: Any) -> None:
        cycle_caliper_label(self)

    def _trace_enabled_for(self: Any, chamber: str) -> bool:
        key = chamber.upper()
        if key == "LV":
            return cast(bool, self.contour_state.lv_input == "trace")
        if key in {"LA", "RA"}:
            return cast(bool, self.contour_state.atrial_input == "trace")
        return key == RV_FREE_WALL_CHAMBER  # the wall is always freehand (А.7)
