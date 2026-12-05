"""Completing an M-mode caliper line (extracted from MainWindow).

Given tuple start/end points on a live M-mode widget, the handler
recalculates from cached frames (masked), derives the depth axis from
the M-mode calibration when complete or from the frame's effective
pixel spacing (Euclidean distance along the scan line), applies the
time calibration from the clip's frame time and reports the placed
line.  Non-tuple endpoints leave the window untouched.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr


def on_mmode_line_completed(w: Any, start: object, end: object) -> None:

    if w._mmode_widget is not None and isinstance(start, tuple) and isinstance(end, tuple):
        cached_frames = w._controller.frame_access.frames()
        if cached_frames:
            w._mmode_widget.recalculate_from_frames(cached_frames, start, end, mask=w._viewer.mask_phi)
        # Apply calibration to M-mode depth axis
        # Priority: M-mode specific calibration > B-mode pixel spacing > fallback
        depth_mm = 0.0
        mmode_cal = w._viewer.mmode.calibration_state if hasattr(w._viewer, "mmode") else None
        if mmode_cal is not None and mmode_cal.is_complete():
            depth_mm = w._mmode_widget._num_samples * mmode_cal.vertical_mm_per_pixel
        else:
            state = w._controller.state_manager.snapshot
            spacing = state.effective_pixel_spacing
            if spacing is None:
                spacing = (0.1, 0.1)
            row_spacing_mm, col_spacing_mm = spacing[0], spacing[1]
            # Use Euclidean distance along scan line with proper pixel spacing
            dx = abs(float(end[0]) - float(start[0]))
            dy = abs(float(end[1]) - float(start[1]))
            depth_mm = ((dx * col_spacing_mm) ** 2 + (dy * row_spacing_mm) ** 2) ** 0.5
        if depth_mm > 0:
            w._mmode_widget.set_depth_range_mm(depth_mm)
        state = w._controller.state_manager.snapshot
        if state.instance is not None and state.instance.frame_time_ms is not None and state.instance.frame_time_ms > 0:
            w._mmode_widget.set_time_calibration_ms_per_pixel(state.instance.frame_time_ms)
        w._show_status(tr("status.mmode_line_placed"))
