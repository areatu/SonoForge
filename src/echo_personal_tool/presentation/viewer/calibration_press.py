"""Calibration-caliper press workflows for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: the vertical calibration
caliper (depth, spectral velocity, M-mode depth and M-mode time
variants) runs as a two-click interaction along a fixed x column —
arm, first click sets the start y (tick-snapped), second click prompts
for the known distance and emits ``calibration_completed``.  The press
handling, the preview/guide graphics and the clear paths live here
(:class:`CalibrationPressController`); the calibration state and the
pyqtgraph items stay on the widget (tests and the contract adapter
write them directly), every step calls back into the viewer.
"""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QInputDialog

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.services.depth_scale_detector import find_scale_ticks
from echo_personal_tool.domain.services.pixel_spacing_resolver import spacing_from_known_distance
from echo_personal_tool.presentation import dark_theme
from echo_personal_tool.presentation.calibration_snap import snap_y_to_nearest_tick


class CalibrationPressController:
    """Drives the calibration-caliper interaction against the viewer."""

    def toggle_caliper(self, v: Any) -> None:
        if v._calibration_active:
            self.clear_caliper(v)
            return
        self.start_caliper(v)

    def start_caliper(self, v: Any) -> bool:
        v._clear_linear_caliper()
        self.clear_caliper(v)
        if v._current_frame is None:
            return False

        height, width = v._current_frame.shape[:2]
        v._calibration_kind = "depth"
        v._calibration_active = True
        v._calibration_x = min(float(width) * 0.96, float(width - 5))
        v._calibration_start_y = None
        if v._calibration_tick_snap_enabled:
            v._depth_tick_y_positions = self.detect_ticks(v)
        else:
            v._depth_tick_y_positions = []
        v._measurement_label.setText(tr("viewer.calibration_click_start"))
        return True

    def detect_ticks(self, v: Any) -> list[float]:
        if v._current_frame is None:
            return []
        return find_scale_ticks(v._current_frame)

    def clear_caliper(self, v: Any) -> None:
        v._calibration_active = False
        v._calibration_start_y = None
        v.mmode.on_calibration_caliper_cleared()
        v._calibration_kind = None
        self.clear_graphics(v)
        if not v._linear_caliper_active:
            v._measurement_label.setText(f"{v._current_caliper_label()}: —")
        v.doppler.on_calibration_caliper_cleared()

    def clear_graphics(self, v: Any) -> None:
        if v._calibration_line_item is not None:
            v._view.removeItem(v._calibration_line_item)
            v._calibration_line_item = None
        if v._calibration_marker_item is not None:
            v._view.removeItem(v._calibration_marker_item)
            v._calibration_marker_item = None
        if v._calibration_h_guide_start_item is not None:
            v._view.removeItem(v._calibration_h_guide_start_item)
            v._calibration_h_guide_start_item = None
        if v._calibration_h_guide_end_item is not None:
            v._view.removeItem(v._calibration_h_guide_end_item)
            v._calibration_h_guide_end_item = None

    def ensure_horizontal_guides(self, v: Any) -> None:
        pen = pg.mkPen(dark_theme.get_theme_tokens()["overlay.label"], width=1, style=Qt.PenStyle.DashLine)
        if v._calibration_h_guide_start_item is None:
            v._calibration_h_guide_start_item = pg.PlotDataItem(pen=pen)
            v._calibration_h_guide_start_item.setZValue(24)
            v._calibration_h_guide_start_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            v._calibration_h_guide_start_item.setAcceptHoverEvents(False)
            v._view.addItem(v._calibration_h_guide_start_item)
        if v._calibration_h_guide_end_item is None:
            v._calibration_h_guide_end_item = pg.PlotDataItem(pen=pen)
            v._calibration_h_guide_end_item.setZValue(24)
            v._calibration_h_guide_end_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            v._calibration_h_guide_end_item.setAcceptHoverEvents(False)
            v._view.addItem(v._calibration_h_guide_end_item)

    def update_horizontal_guides(self, v: Any, end_y: float) -> None:
        if not v._calibration_active or v._calibration_start_y is None:
            return
        if v._calibration_kind == "mmode_time":
            return
        self.ensure_horizontal_guides(v)
        assert v._calibration_h_guide_start_item is not None
        assert v._calibration_h_guide_end_item is not None
        start_y = float(v._calibration_start_y)
        end_y = float(end_y)
        x_start = float(v._calibration_x)
        if v._current_frame is None:
            return
        x_end = float(v._current_frame.shape[1] - 1)
        if x_start >= x_end:
            v._calibration_h_guide_start_item.setData([], [])
            v._calibration_h_guide_end_item.setData([], [])
            return
        v._calibration_h_guide_start_item.setData(
            [x_start, x_end],
            [start_y, start_y],
        )
        v._calibration_h_guide_end_item.setData(
            [x_start, x_end],
            [end_y, end_y],
        )

    def handle_mouse_press(self, v: Any, ev: Any) -> bool:
        if not v._calibration_active or v._current_frame is None:
            return False
        if ev.button() != Qt.MouseButton.LeftButton:
            return False

        click = v._map_view_event(ev)
        if click is None:
            return False

        height = v._current_frame.shape[0]
        width = v._current_frame.shape[1]
        x = max(0.0, min(float(click[0]), float(width - 1)))
        y = max(0.0, min(float(click[1]), float(height - 1)))

        if v._calibration_kind == "mmode_time":
            if v.mmode.time_start_x is None:
                v.mmode.mark_time_start(x)
                v._calibration_start_y = y
                self.update_mmode_time_preview(v, x, x, y)
                return True
            length_px = abs(x - float(v.mmode.time_start_x))
            if length_px >= 1.0:
                v.mmode.prompt_time_span(length_px)
            return True

        y = max(0.0, min(float(click[1]), float(height - 1)))
        if v._calibration_kind == "doppler_velocity" and v.doppler.grid_line_positions:
            y = snap_y_to_nearest_tick(y, v.doppler.grid_line_positions, radius_px=v._calibration_tick_snap_radius_px)
        else:
            y = snap_y_to_nearest_tick(y, v._depth_tick_y_positions, radius_px=v._calibration_tick_snap_radius_px)
        if v._calibration_start_y is None:
            v._calibration_start_y = y
            self.update_preview(v, y, y)
            self.update_horizontal_guides(v, y)
            if v._calibration_kind in {"spectral", "doppler_velocity"}:
                v._measurement_label.setText(tr("viewer.spectral_click_end"))
            else:
                v._measurement_label.setText(tr("viewer.calibration_click_end"))
            return True

        length_px = abs(y - v._calibration_start_y)
        if length_px >= 1.0:
            if v._calibration_kind == "mmode_depth":
                v.mmode.prompt_depth_calibration(length_px)
            elif v._calibration_kind in {"spectral", "doppler_velocity"}:
                v.doppler.prompt_spectral_velocity_span(length_px)
            else:
                self.prompt_distance(v, length_px)
        return True

    def ensure_graphics(self, v: Any) -> None:
        if v._calibration_line_item is None:
            pen = v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper.doppler"])
            v._calibration_line_item = pg.PlotDataItem(pen=pen)
            v._calibration_line_item.setZValue(25)
            v._calibration_line_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            v._calibration_line_item.setAcceptHoverEvents(False)
            v._view.addItem(v._calibration_line_item)
        if v._calibration_marker_item is None:
            marker_pen = v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper.doppler"])
            v._calibration_marker_item = pg.ScatterPlotItem(
                symbol="+",
                size=14,
                pen=marker_pen,
                brush=pg.mkBrush(0, 0, 0, 0),
            )
            v._calibration_marker_item.setZValue(26)
            v._calibration_marker_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            v._calibration_marker_item.setAcceptHoverEvents(False)
            v._view.addItem(v._calibration_marker_item)

    def update_preview(self, v: Any, start_y: float, end_y: float) -> None:
        self.ensure_graphics(v)
        assert v._calibration_line_item is not None
        assert v._calibration_marker_item is not None
        x = v._calibration_x
        v._calibration_line_item.setData([x, x], [start_y, end_y])
        v._calibration_marker_item.setData([x, x], [start_y, end_y])

    def update_mmode_time_preview(self, v: Any, x_start: float, x_end: float, y: float) -> None:
        self.ensure_graphics(v)
        assert v._calibration_line_item is not None
        assert v._calibration_marker_item is not None
        v._calibration_line_item.setData([x_start, x_end], [y, y])
        v._calibration_marker_item.setData([x_start, x_end], [y, y])

    def prompt_distance(self, v: Any, length_px: float) -> None:
        known_cm, accepted = QInputDialog.getDouble(
            v,
            tr("viewer.calibration_depth_title"),
            tr("viewer.calibration_distance_prompt"),
            5.0,
            0.01,
            1000.0,
            2,
        )
        self.clear_caliper(v)
        if not accepted:
            if v._needs_calibration_prompt():
                self.start_caliper(v)
            return
        known_mm = known_cm * 10.0
        spacing = spacing_from_known_distance(length_px, known_mm)
        if not v._syncing_state:
            v.calibration_completed.emit(spacing)
            v._refresh_frame_overlays()
