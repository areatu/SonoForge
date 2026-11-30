"""The late-bound controller ports of the viewer (extracted from ViewerWidget).

The Doppler and M-mode controllers never reach back into the widget class:
they receive a port of small callables built once at construction.  Every
field is a lambda over the widget surface, so the controllers stay testable
against a stub while the widget keeps owning the real behaviour.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QInputDialog

from echo_personal_tool.application.dicom_io import (
    load_samsung_tick_calibration,
    read_ecg_waveform,
    try_parse_dicom_doppler_calibration,
)
from echo_personal_tool.domain.services.auto_doppler_velocity_calibration import (
    try_auto_doppler_velocity_calibration,
)
from echo_personal_tool.presentation.doppler_overlay import DopplerOverlayTools
from echo_personal_tool.presentation.viewer.doppler_controller import DopplerViewerPort
from echo_personal_tool.presentation.viewer.mmode_controller import MModeViewerPort


def build_doppler_port(v: Any) -> DopplerViewerPort:
    """Late-bound access the Doppler controller needs (issue 420)."""
    return DopplerViewerPort(
        frame=lambda: v._current_frame,
        instance_metadata=lambda: v._current_instance_metadata(),
        instance_uid=lambda: v.current_instance_uid(),
        frame_index=lambda: v._current_frame_index(),
        contour_frame_index=lambda: v._contour_frame_index(),
        resolve_panels=lambda: v._resolve_frame_panels(),
        vendor_panels=lambda: (
            v._frame_panel_layout if v._frame_panels_from_dicom and v._frame_panel_layout is not None else None
        ),
        dicom_doppler_panel=lambda: (
            v._frame_panel_layout.doppler if v._frame_panels_from_dicom and v._frame_panel_layout is not None else None
        ),
        syncing=lambda: v._syncing_state,
        calibration_active=lambda: v._calibration_active,
        calibration_kind=lambda: v._calibration_kind,
        vessel_measurement_mode=lambda: v._vessel_measurement_mode,
        tick_snap_enabled=lambda: v._calibration_tick_snap_enabled,
        tick_snap_radius_px=lambda: v._calibration_tick_snap_radius_px,
        last_cursor_xy=lambda: v._last_view_cursor_xy,
        create_overlay=lambda: DopplerOverlayTools(v._view, v),
        map_event=lambda ev: v._map_view_event(ev),
        cancel_tool=lambda: v.cancel_active_tool(),
        clear_calibration_caliper=lambda: v._clear_calibration_caliper(),
        clear_active_contour=lambda: v._clear_active_contour_drawing(),
        arm_velocity_calibration=v._arm_doppler_velocity_calibration,
        ensure_crosshair_graphics=lambda: v._ensure_crosshair_graphics(),
        load_ecg_strip=lambda: v._load_ecg_for_strip(),
        show_message=v._show_doppler_message,
        set_hint=lambda text: v.set_hint(text),
        ask_double=lambda title, prompt, value, low, high, decimals: QInputDialog.getDouble(
            v, title, prompt, value, low, high, decimals
        ),
        on_trace_committed=v._on_doppler_trace_committed,
        parse_dicom_calibration=lambda path, *, kind, frame: try_parse_dicom_doppler_calibration(
            path, kind=kind, frame=frame
        ),
        auto_detect_velocity=lambda frame, *, roi, baseline_y, kind: try_auto_doppler_velocity_calibration(
            frame, roi=roi, baseline_y=baseline_y, kind=kind
        ),
        load_tick_calibration=lambda: load_samsung_tick_calibration(),
        read_ecg=lambda path: read_ecg_waveform(path),
    )


def build_mmode_port(v: Any) -> MModeViewerPort:
    """Late-bound access the M-mode controller needs (issue 479)."""
    return MModeViewerPort(
        frame=lambda: v._current_frame,
        frame_time_ms=lambda: v._current_state.frame_time_ms if v._current_state is not None else None,
        resolve_panels=lambda: v._resolve_frame_panels(),
        syncing=lambda: v._syncing_state,
        view=lambda: v._view,
        map_event=lambda ev: v._map_view_event(ev),
        cancel_tool=lambda: v.cancel_active_tool(),
        clear_calibration_caliper=lambda: v._clear_calibration_caliper(),
        arm_calibration=v._arm_mmode_calibration,
        show_message=lambda text: v._measurement_label.setText(text),
        unset_cursor=lambda: v.unsetCursor(),
        apply_viewport_cursor=lambda: v._apply_viewport_cursor(),
        ask_double=lambda title, prompt, value, low, high, decimals: QInputDialog.getDouble(
            v, title, prompt, value, low, high, decimals
        ),
        start_linear_caliper_for=lambda label: v.start_linear_caliper_for(label),
        start_linear_caliper_sequence=lambda labels: v.start_linear_caliper_sequence(labels),
        add_vertical_labels=lambda labels: v._vertical_caliper_labels.update(labels),
        remove_vertical_labels=lambda labels: v._vertical_caliper_labels.difference_update(labels),
    )
