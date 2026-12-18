"""Click dispatch, trace click handling, and two-click Auto VTI region selection (seam 132)."""

from __future__ import annotations

import logging
from math import isfinite
from typing import Any

import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPen

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.domain.calculations.doppler_metrics import heart_rate_from_interval_ms, pressure_half_time_ms
from echo_personal_tool.domain.doppler_catalog import HEART_RATE_INTERVAL_LABEL, PRESSURE_HALF_TIME_LABELS
from echo_personal_tool.domain.models.doppler_axis import DopplerAxisMapping
from echo_personal_tool.presentation import dark_theme

logger = logging.getLogger("echo_personal_tool.presentation.doppler_overlay")


def handle_click(t: Any, x_px: float, y_px: float, *, double: bool = False) -> bool:
    if t._tool_mode == "none":
        return False
    mapping: DopplerAxisMapping = t._axis_mapping
    if t._tool_mode == "trace":
        if bool(t.consume_trace_click_suppression()):
            return True
        if double and bool(t._is_near_baseline(y_px)):
            time_ms = mapping.time_ms_from_x(x_px)
            return bool(t._handle_trace_click(time_ms, 0.0, y_px=y_px))
        if double:
            return bool(t.finish_trace())
        time_ms = mapping.time_ms_from_x(x_px)
        velocity_cm_s = mapping.velocity_cm_s_from_y(y_px)
        return bool(t._handle_trace_click(time_ms, velocity_cm_s, y_px=y_px))
    if t._tool_mode == "autovti_region":
        return bool(t._handle_autovti_click(x_px, y_px))

    time_ms = mapping.time_ms_from_x(x_px)
    velocity_cm_s = mapping.velocity_cm_s_from_y(y_px)
    return bool(t._handle_mapped_click(time_ms, velocity_cm_s, x_px=x_px, y_px=y_px))


def handle_trace_click(t: Any, time_ms: float, velocity_cm_s: float, *, y_px: float) -> bool:
    mapping: DopplerAxisMapping = t._axis_mapping
    if not t._active_partial_points:
        if not bool(t._is_near_baseline(y_px)):
            return False
        t._add_trace_point(time_ms, t._baseline_velocity_cm_s())
        t._trace_last_plot_xy = (float(mapping.x_from_time_ms(time_ms)), y_px)
        t._trace_suppress_click = True
        t._emit_trace_prompt()
        return True
    if bool(t._is_near_baseline(y_px)) and len(t._active_partial_points) >= 2:
        t._close_trace_at(time_ms)
        finished = bool(t.finish_trace())
        t._emit_trace_prompt()
        return finished
    t._extend_trace_sample(
        mapping.x_from_time_ms(time_ms),
        mapping.y_from_velocity_cm_s(velocity_cm_s),
    )
    t._emit_trace_prompt()
    return True


def handle_autovti_click(t: Any, x_px: float, y_px: float) -> bool:
    """Two-click region selection for Auto VTI: start/end time + direction.

    The lateralization of the clicks (above/below baseline) determines the
    auto-tracing direction. Direction is derived from
    ``velocity_cm_s_from_y`` so it is consistent with the axis mapping's
    coordinate convention (the same conversion used by trace and peak
    modes), rather than a raw Y comparison that may be in a different
    coordinate space.
    """
    mapping: DopplerAxisMapping = t._axis_mapping
    if t._autovti_start_ms is None:
        start_ms = mapping.time_ms_from_x(x_px)
        t._autovti_start_ms = start_ms
        velocity = mapping.velocity_cm_s_from_y(y_px)
        t._autovti_direction = "up" if velocity >= 0 else "down"
        t._show_autovti_region_start(x_px)
        t._emit_autovti_prompt()
        return True
    start_ms = float(t._autovti_start_ms)
    end_ms = mapping.time_ms_from_x(x_px)
    if end_ms < start_ms:
        start_ms, end_ms = end_ms, start_ms
    direction = t._autovti_direction

    t._show_autovti_region_band(start_ms, end_ms)

    QTimer.singleShot(0, t._clear_autovti_region)
    t._tool_mode = "none"
    t.autovti_region_selected.emit(start_ms, end_ms, direction)
    return True


def show_autovti_region_start(t: Any, x_px: float) -> None:
    if t._autovti_region_item is not None:
        try:
            t._plot.removeItem(t._autovti_region_item)
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)
    mapping: DopplerAxisMapping = t._axis_mapping
    x_plot = float(x_px)
    y_min = mapping.plot_origin_y
    y_max = y_min + mapping.plot_height
    item = pg.PlotCurveItem(
        [x_plot, x_plot],
        [y_min, y_max],
        pen=pg.mkPen(dark_theme.get_theme_tokens()["overlay.doppler.region"], width=1, style=Qt.PenStyle.DotLine),
    )
    item.setZValue(22)
    t._plot.addItem(item)
    t._autovti_region_item = item


def show_autovti_region_band(t: Any, start_ms: float, end_ms: float) -> None:
    if t._autovti_band_item is not None:
        try:
            t._plot.removeItem(t._autovti_band_item)
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)
    mapping: DopplerAxisMapping = t._axis_mapping
    x_start = mapping.x_from_time_ms(start_ms)
    x_end = mapping.x_from_time_ms(end_ms)
    y_min = mapping.plot_origin_y
    y_max = y_min + mapping.plot_height
    item = pg.PlotDataItem(
        [x_start, x_end, x_end, x_start, x_start],
        [y_min, y_min, y_max, y_max, y_min],
        pen=QPen(Qt.PenStyle.NoPen),
        brush=pg.mkBrush(255, 170, 0, 40),
    )
    item.setZValue(21)
    t._plot.addItem(item)
    t._autovti_band_item = item


def clear_autovti_region(t: Any) -> None:
    if t._autovti_region_item is not None:
        try:
            t._plot.removeItem(t._autovti_region_item)
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)
        t._autovti_region_item = None
    if t._autovti_band_item is not None:
        try:
            t._plot.removeItem(t._autovti_band_item)
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)
        t._autovti_band_item = None
    t._autovti_start_ms = None
    t._autovti_direction = None


def handle_mapped_click(
    t: Any,
    time_ms: float,
    velocity_cm_s: float,
    *,
    x_px: float | None = None,
    y_px: float | None = None,
) -> bool:
    del x_px, y_px
    if t._tool_mode == "peak":
        t._add_peak_marker(time_ms, velocity_cm_s)
        return True
    if t._tool_mode == "interval":
        mapping: DopplerAxisMapping = t._axis_mapping
        if t._current_interval_label() in PRESSURE_HALF_TIME_LABELS:
            baseline = mapping.baseline_y_px
            if (
                baseline is None
                or not isfinite(baseline)
                or not isfinite(mapping.time_span_ms)
                or mapping.time_span_ms <= 0.0
                or not isfinite(mapping.velocity_span_cm_s)
                or mapping.velocity_span_cm_s <= 0.0
                or not isfinite(time_ms)
                or not isfinite(velocity_cm_s)
            ):
                return False
            if t._active_interval_start is None or t._active_interval_velocity is None:
                if velocity_cm_s == 0.0:
                    return True
                t._active_interval_start = float(time_ms)
                t._active_interval_velocity = float(velocity_cm_s)
                t._interval_guide.refresh_preview()
                t._interval_guide.refresh()
            elif (
                pressure_half_time_ms(time_ms - t._active_interval_start, t._active_interval_velocity, velocity_cm_s)
                is not None
            ):
                t._add_interval_marker(time_ms, velocity_cm_s)
            return True
        if t._current_interval_label() == HEART_RATE_INTERVAL_LABEL:
            span_ms = mapping.time_span_ms
            if not isfinite(span_ms) or span_ms <= 0.0 or not isfinite(time_ms):
                return False
            if t._active_interval_start is not None:
                duration_ms = abs(time_ms - float(t._active_interval_start))
                if heart_rate_from_interval_ms(duration_ms) is None:
                    # Keep the first peak so a same-x click can be corrected.
                    return True
        if t._active_interval_start is None:
            t._active_interval_start = float(time_ms)
            t._interval_guide.refresh_preview()
            t._interval_guide.refresh()
            return True
        t._add_interval_marker(time_ms)
        return True
    return False
