"""Scene mouse-move routing (extracted from ViewerWidget).

One ``sigMouseMoved`` pass serves every pointer-following feature in strict
priority order: measurement crosshair, magnifier loupe and the Doppler
interval preview always run; the first active *mode* below consumes the
event — calibration preview (M-mode time with clamping, velocity/depth with
tick snapping), linear-caliper preview (with the comparison constraint),
caliper-node drag, freehand recording (spacing filter + decimation) — then
the contour routing: editing-blocked clears the hover, an active drag
session applies an RBF step while the left button is held, and otherwise the
pointer merely hovers.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from echo_personal_tool.presentation.calibration_snap import snap_y_to_nearest_tick

#: Minimum travel between two recorded freehand samples (view units).
FREEHAND_SAMPLE_SPACING_PX = 8.0
#: Freehand strokes longer than this are decimated by dropping every other sample.
FREEHAND_DECIMATE_THRESHOLD = 200


def handle_scene_mouse_moved(v: Any, scene_pos: Any) -> None:
    """Route a scene move through the active pointer-following features."""
    mapped = v._view.mapSceneToView(scene_pos)
    if mapped is not None:
        v._update_measurement_crosshair(float(mapped.x()), float(mapped.y()))
    v._update_magnifier_loupe(scene_pos)
    if mapped is not None:
        v.doppler.update_interval_preview(float(mapped.x()))
    if v._calibration_active:
        if mapped is not None and v._current_frame is not None:
            if v._calibration_kind == "mmode_time":
                width = v._current_frame.shape[1]
                current_x = max(0.0, min(float(mapped.x()), float(width - 1)))
                if v.mmode.time_start_x is None:
                    y = max(0.0, min(float(mapped.y()), float(v._current_frame.shape[0] - 1)))
                    v._update_mmode_time_preview(current_x, current_x, y)
                else:
                    start_x = float(v.mmode.time_start_x)
                    y = v._calibration_start_y if v._calibration_start_y is not None else float(mapped.y())
                    v._update_mmode_time_preview(start_x, current_x, y)
                return
            height = v._current_frame.shape[0]
            raw_y = max(0.0, min(float(mapped.y()), float(height - 1)))
            if v._calibration_kind == "doppler_velocity" and v.doppler.grid_line_positions:
                tick_positions = v.doppler.grid_line_positions
            else:
                tick_positions = v._depth_tick_y_positions
            snapped_y = snap_y_to_nearest_tick(raw_y, tick_positions, radius_px=v._calibration_tick_snap_radius_px)
            if v._calibration_start_y is not None:
                v._update_calibration_preview(v._calibration_start_y, snapped_y)
                v._update_calibration_horizontal_guides(snapped_y)
            else:
                v._update_calibration_preview(snapped_y, snapped_y)
                v._update_calibration_horizontal_guides(snapped_y)
        return
    if v._linear_caliper_active and v._linear_caliper_start is not None:
        if mapped is not None:
            end = (float(mapped.x()), float(mapped.y()))
            if v._linear_caliper_start is not None:
                if v._comparison_state.kind:
                    end = v._constrain_linear_endpoint(v._linear_caliper_start, end, label="Dx")
                else:
                    end = v._constrain_linear_endpoint(v._linear_caliper_start, end)
            v._update_linear_caliper_preview(v._linear_caliper_start, end)
            v._update_linear_caliper_label_preview(v._linear_caliper_start, end)
        return
    if v._caliper_drag_active and QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
        if mapped is not None:
            v._apply_caliper_node_drag(float(mapped.x()), float(mapped.y()))
        return
    if (
        v.contour_state.freehand_recording
        and v.contour_state.mode_active
        and QApplication.mouseButtons() & Qt.MouseButton.LeftButton
    ):
        if mapped is not None:
            pt = (float(mapped.x()), float(mapped.y()))
            if (
                not v.contour_state.freehand_points
                or v._distance(v.contour_state.freehand_points[-1], pt) > FREEHAND_SAMPLE_SPACING_PX
            ):
                v.contour_state.freehand_points.append(pt)
                if len(v.contour_state.freehand_points) > FREEHAND_DECIMATE_THRESHOLD:
                    v.contour_state.freehand_points = v.contour_state.freehand_points[::2]
                v._update_freehand_preview()
        return
    if v._contour_editing_blocked():
        v._clear_contour_hover()
        return
    if v._drag_session is not None:
        if QApplication.mouseButtons() & Qt.MouseButton.LeftButton:
            if mapped is not None:
                contour_index, _, _, grab_index, _ = v._drag_session
                v._apply_rbf_drag_step(
                    contour_index,
                    float(mapped.x()),
                    float(mapped.y()),
                    grab_index=grab_index,
                )
        return
    if mapped is None:
        return
    v._update_contour_hover((float(mapped.x()), float(mapped.y())))
