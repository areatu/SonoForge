"""Manual trace stroke sampling, finalization, relabeling, and labeled marker recording (seam 133)."""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg

from echo_personal_tool.domain.calculations.doppler_metrics import interval_value_ms
from echo_personal_tool.domain.doppler_catalog import (
    canonical_interval_label,
    canonical_peak_label,
    canonical_trace_label,
)
from echo_personal_tool.domain.models import (
    DopplerIntervalMarker,
    DopplerPeakMarker,
    DopplerTrace,
)
from echo_personal_tool.domain.models.doppler_axis import DopplerAxisMapping
from echo_personal_tool.domain.services.doppler_repeats import (
    keep_newest_per_label,
    new_measurement_id,
)
from echo_personal_tool.domain.services.doppler_trace_points import finalize_vti_trace_points
from echo_personal_tool.presentation import dark_theme

TRACE_MIN_SAMPLE_PX = 4.0


def begin_trace_stroke(t: Any, x_px: float, y_px: float) -> bool:
    if t._tool_mode != "trace" or not t._active_partial_points:
        return False
    t._trace_stroke_active = True
    if not (bool(t._is_near_baseline(y_px)) and len(t._active_partial_points) >= 2):
        t._extend_trace_sample(x_px, y_px)
    t._emit_trace_prompt()
    return True


def extend_trace_stroke(t: Any, x_px: float, y_px: float) -> bool:
    if t._tool_mode != "trace" or not t._trace_stroke_active:
        return False
    t._extend_trace_sample(x_px, y_px)
    return True


def end_trace_stroke(t: Any, x_px: float, y_px: float) -> bool:
    if t._tool_mode != "trace" or not t._trace_stroke_active:
        return False
    mapping: DopplerAxisMapping = t._axis_mapping
    t._trace_stroke_active = False
    t._trace_suppress_click = True
    t._extend_trace_sample(x_px, y_px)
    if bool(t._is_near_baseline(y_px)) and len(t._active_partial_points) >= 2:
        t._close_trace_at(mapping.time_ms_from_x(x_px))
        finished = bool(t.finish_trace())
        t._emit_trace_prompt()
        return finished
    t._emit_trace_prompt()
    return True


def finish_trace(t: Any) -> bool:
    if len(t._active_partial_points) < 3:
        return False
    if not bool(t._trace_last_point_on_baseline()):
        return False

    finalized = finalize_vti_trace_points(t._active_partial_points)
    if len(finalized) < 3:
        return False

    t._append_trace(DopplerTrace(label=t._trace_label, points=finalized))
    committed = t._traces[-1] if t._traces else None
    t._clear_partial_state()
    t._tool_mode = "none"
    t.markers_changed.emit(t._build_measurement_dto())
    if committed is not None:
        t.trace_committed.emit(committed)
    return True


def relabel_last_trace(t: Any, label: str, *, measurement_id: str = "") -> bool:
    """Relabel the most recent (or specified) committed trace and emit updated DTO."""
    traces: list[DopplerTrace] = t._traces
    if not traces:
        return False
    target_index = len(traces) - 1
    if measurement_id:
        for idx in range(len(traces) - 1, -1, -1):
            if traces[idx].measurement_id == measurement_id:
                target_index = idx
                break
    existing = traces[target_index]
    canonical = canonical_trace_label(label)
    traces[target_index] = DopplerTrace(
        label=canonical,
        points=existing.points,
        measurement_id=existing.measurement_id or new_measurement_id(),
        mode=existing.mode or str(t._doppler_mode),
        accepted=existing.accepted,
    )
    t._traces = list(keep_newest_per_label(traces, label_of=lambda item: canonical_trace_label(item.label)))
    t._redraw_traces()
    t._emit_markers_changed()
    return True


def record_labeled_peak(
    t: Any,
    label: str,
    time_ms: float,
    velocity_cm_s: float,
    *,
    mode: str = "",
) -> None:
    """Record a labeled peak marker chosen after the measurement was placed."""
    marker = DopplerPeakMarker(
        label=canonical_peak_label(label),
        time_ms=float(time_ms),
        velocity_cm_s=float(velocity_cm_s),
        measurement_id=new_measurement_id(),
        mode=mode or str(t._doppler_mode),
    )
    peaks: list[DopplerPeakMarker] = t._peak_markers
    peaks.append(marker)
    t._peak_markers = list(keep_newest_per_label(peaks, label_of=lambda item: canonical_peak_label(item.label)))
    t._refresh_peak_scatter()
    t._emit_markers_changed()


def record_labeled_interval(
    t: Any,
    label: str,
    start_time_ms: float,
    end_time_ms: float,
) -> None:
    """Record a labeled interval marker chosen after the measurement was placed."""
    marker = DopplerIntervalMarker(
        label=canonical_interval_label(label),
        start_time_ms=float(start_time_ms),
        end_time_ms=float(end_time_ms),
        measurement_id=new_measurement_id(),
    )
    if interval_value_ms(marker) is None:
        return
    intervals: list[DopplerIntervalMarker] = t._interval_markers
    intervals.append(marker)
    t._interval_markers = list(
        keep_newest_per_label(intervals, label_of=lambda item: canonical_interval_label(item.label))
    )
    t._redraw_intervals()
    t._emit_markers_changed()


def append_trace(t: Any, trace: DopplerTrace) -> None:
    """Append a committed trace and draw its filled envelope."""
    if not trace.measurement_id:
        trace = DopplerTrace(
            label=trace.label,
            points=trace.points,
            measurement_id=new_measurement_id(),
            accepted=trace.accepted,
        )
    if not trace.mode:
        trace = DopplerTrace(
            label=trace.label,
            points=trace.points,
            measurement_id=trace.measurement_id,
            mode=str(t._doppler_mode),
            accepted=trace.accepted,
        )
    traces: list[DopplerTrace] = t._traces
    traces.append(trace)
    t._traces = list(keep_newest_per_label(traces, label_of=lambda item: canonical_trace_label(item.label)))

    mapping: DopplerAxisMapping = t._axis_mapping
    completed_item = pg.PlotDataItem(
        pen=pg.mkPen(dark_theme.get_theme_tokens()["overlay.doppler.trace"], width=2),
        brush=pg.mkBrush(21, 101, 192, 70),
    )
    completed_item.setZValue(15)
    xs = [mapping.x_from_time_ms(point[0]) for point in trace.points]
    ys = [mapping.y_from_velocity_cm_s(point[1]) for point in trace.points]
    completed_item.setFillLevel(t._baseline_plot_y_px())
    completed_item.setData(xs, ys)
    t._plot.addItem(completed_item)
    t._trace_items.append(completed_item)


def start_trace_from_plot_points(
    t: Any,
    plot_points: tuple[tuple[float, float], ...],
    *,
    label: str | None = None,
) -> None:
    """Load semi-auto envelope as editable trace (plot x/y pixels)."""
    if len(plot_points) < 2:
        return
    if label is not None:
        t._trace_label = label
    mapping: DopplerAxisMapping = t._axis_mapping
    mapped = [
        (
            mapping.time_ms_from_x(x_px),
            mapping.velocity_cm_s_from_y(y_px),
        )
        for x_px, y_px in plot_points
    ]
    t._active_partial_points = mapped
    x_values = [point[0] for point in plot_points]
    y_values = [point[1] for point in plot_points]
    t._trace_item.setData(x_values, y_values)
    t._tool_mode = "trace"


def extend_trace_sample(t: Any, x_px: float, y_px: float) -> None:
    if t._trace_last_plot_xy is not None:
        last_x, last_y = t._trace_last_plot_xy
        if ((x_px - last_x) ** 2 + (y_px - last_y) ** 2) ** 0.5 < TRACE_MIN_SAMPLE_PX:
            return
    mapping: DopplerAxisMapping = t._axis_mapping
    time_ms = mapping.time_ms_from_x(x_px)
    if t._active_partial_points and t._trace_stroke_active:
        last_time = float(t._active_partial_points[-1][0])
        if time_ms < last_time - 0.5:
            return
    velocity_cm_s = mapping.velocity_cm_s_from_y(y_px)
    t._add_trace_point(time_ms, velocity_cm_s)
    t._trace_last_plot_xy = (float(x_px), float(y_px))


def close_trace_at(t: Any, time_ms: float) -> None:
    baseline_velocity = float(t._baseline_velocity_cm_s())
    if t._active_partial_points:
        last_time, last_velocity = t._active_partial_points[-1]
        if abs(float(last_time) - time_ms) < 0.5 and abs(float(last_velocity) - baseline_velocity) < 1.0:
            return
    t._add_trace_point(time_ms, baseline_velocity)
