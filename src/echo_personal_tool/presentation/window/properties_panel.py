"""The properties panel refresh (extracted from MainWindow).

One pass pushes the current viewer state into the properties panel: the
system bar calibration status, the DICOM snapshot (cached per instance
path so rapid frame scrubbing never re-reads the file), the Doppler DICOM
acquisition mode, and the latest linear measurement.  Unreadable files
fall back to the plain instance fields; without an instance the panel is
cleared.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.domain.models.viewer_state import ViewerState


def update_properties_panel(w: Any, state: ViewerState) -> None:
    """Update the properties panel with current instance info.

    The DICOM header read inside ``extract_properties_snapshot`` is cached
    per instance path so that rapid state changes (frame scrubbing, mode
    switches 2D/doppler/M) do not re-read the file from disk on every tick
    — that was freezing the UI on Windows 10.
    """
    from dataclasses import replace as _replace

    panel = w._tool_panel.properties_panel
    w._system_bar.set_calibration_status(
        state.effective_calibration, state.calibration_reason, visible=state.instance is not None
    )
    if state.instance is None or state.instance.path is None:
        panel.clear_all()
        w._viewer.doppler.set_dicom_mode(None)
        w._sync_tool_panel_context()
        return

    if getattr(state.instance, "media_format", "dicom") != "dicom":
        panel.update_instance_info(
            modality=state.instance.modality,
            series_desc=state.instance.series_description,
            frame_time_ms=state.instance.frame_time_ms,
            number_of_frames=state.instance.number_of_frames,
            media_format=state.instance.media_format,
        )
        w._viewer.doppler.set_dicom_mode(None)
    else:
        from echo_personal_tool.application.dicom_io import (
            extract_properties_snapshot,
            spectral_doppler_mode,
        )

        mmode = w._viewer.mmode.calibration_state
        doppler = w._viewer.doppler.get_calibration_state()

        try:
            path = state.instance.path
            cached = w._properties_cache.get(path)
            if cached is None:
                snap = extract_properties_snapshot(
                    path,
                    depth_ok=state.effective_pixel_spacing is not None,
                    mmode_calibrated=mmode.is_complete() if mmode else False,
                    mmode_has_time_scale=mmode.has_time_scale() if mmode else False,
                    mmode_vertical_mm_per_pixel=mmode.vertical_mm_per_pixel if mmode else None,
                    mmode_horizontal_ms_per_pixel=mmode.horizontal_ms_per_pixel if mmode else None,
                    mmode_has_depth_from_dicom=mmode.has_depth_from_dicom() if mmode else False,
                    mmode_has_time_from_dicom=mmode.has_time_from_dicom() if mmode else False,
                    doppler_calibrated=doppler.is_complete() if doppler else False,
                    doppler_has_time_from_dicom=doppler.has_time_scale_from_dicom() if doppler else False,
                    doppler_has_velocity_from_dicom=doppler.has_velocity_scale_from_dicom() if doppler else False,
                    doppler_partial=doppler is not None and not doppler.is_complete(),
                )
                w._properties_cache[path] = snap
            else:
                snap = _replace(
                    cached,
                    depth_calibrated=state.effective_pixel_spacing is not None,
                    mmode_calibrated=mmode.is_complete() if mmode else False,
                    mmode_has_time_scale=mmode.has_time_scale() if mmode else False,
                    mmode_vertical_mm_per_pixel=mmode.vertical_mm_per_pixel if mmode else None,
                    mmode_horizontal_ms_per_pixel=mmode.horizontal_ms_per_pixel if mmode else None,
                    mmode_has_depth_from_dicom=mmode.has_depth_from_dicom() if mmode else False,
                    mmode_has_time_from_dicom=mmode.has_time_from_dicom() if mmode else False,
                    doppler_calibrated=doppler.is_complete() if doppler else False,
                    doppler_has_time_from_dicom=doppler.has_time_scale_from_dicom() if doppler else False,
                    doppler_has_velocity_from_dicom=doppler.has_velocity_scale_from_dicom() if doppler else False,
                    doppler_partial=doppler is not None and not doppler.is_complete(),
                )
            panel.update_from_snapshot(snap, state=state)
            # DICOM acquisition mode for Doppler display units (Э2); the
            # manual override in the Measures menu wins over it.
            w._viewer.doppler.set_dicom_mode(spectral_doppler_mode(snap))
        except (FileNotFoundError, PermissionError, OSError):
            panel.update_instance_info(
                modality=state.instance.modality,
                series_desc=state.instance.series_description,
                frame_time_ms=state.instance.frame_time_ms,
                number_of_frames=state.instance.number_of_frames,
                media_format=state.instance.media_format,
            )
            w._viewer.doppler.set_dicom_mode(None)

    # Latest measurement
    if state.linear_measurements:
        m = state.linear_measurements[-1]
        panel.update_measurement_info(
            label=m.label,
            value_mm=m.millimeter_length,
            start=m.start,
            end=m.end,
        )
    else:
        panel.update_measurement_info()
    w._sync_tool_panel_context()
