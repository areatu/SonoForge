"""Measurement DTO load/clear, peak drag, cursor-near deletion, and workflow step progression (seam 135)."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.domain.calculations.doppler_metrics import interval_value_ms
from echo_personal_tool.domain.doppler_catalog import (
    canonical_interval_label,
    canonical_peak_label,
    canonical_trace_label,
)
from echo_personal_tool.domain.models import (
    DopplerIntervalMarker,
    DopplerMeasurementDTO,
    DopplerPeakMarker,
    DopplerTrace,
)
from echo_personal_tool.domain.models.doppler_axis import DopplerAxisMapping
from echo_personal_tool.domain.services.doppler_repeats import keep_newest_per_label

DELETE_HIT_TOLERANCE_PX = 12.0


def near_point(px: float, py: float, target: tuple[float, float], tol: float = 15.0) -> bool:
    return abs(px - target[0]) <= tol and abs(py - target[1]) <= tol


def load_measurement_dto(t: Any, dto: DopplerMeasurementDTO) -> None:
    t.clear_measurements(keep_calibration_graphics=True)
    # Repeated measurements of one parameter stay a list; only the storage
    # bound trims the oldest entries per canonical label.
    t._peak_markers = list(keep_newest_per_label(dto.peaks, label_of=lambda marker: canonical_peak_label(marker.label)))
    t._interval_markers = list(
        keep_newest_per_label(
            tuple(marker for marker in dto.intervals if interval_value_ms(marker) is not None),
            label_of=lambda marker: canonical_interval_label(marker.label),
        )
    )
    t._traces = list(keep_newest_per_label(dto.traces, label_of=lambda trace: canonical_trace_label(trace.label)))
    t._refresh_peak_scatter()
    t._redraw_intervals()
    t._redraw_traces()


def clear_measurements(t: Any, *, keep_calibration_graphics: bool = False) -> None:
    t._peak_markers.clear()
    t._peak_drag_index = None
    t._interval_markers.clear()
    t._traces.clear()
    t._peak_scatter.setData([], [])
    for item in t._peak_label_items:
        t._plot.removeItem(item)
    t._peak_label_items.clear()

    for item in t._interval_items:
        t._plot.removeItem(item)
    t._interval_items.clear()
    t._interval_guide.clear_preview()

    for item in t._trace_items:
        t._plot.removeItem(item)
    t._trace_items.clear()

    t._clear_partial_state()
    t._tool_mode = "none"
    t._workflow = None
    t._workflow_index = 0
    t.clear_vessel()
    if not keep_calibration_graphics:
        t._roi_item.setData([], [])
        t._baseline_item.setData([], [])


def begin_peak_drag(t: Any, x_px: float, y_px: float) -> bool:
    """Start moving the nearest existing peak marker."""
    if t._tool_mode != "none":
        return False
    mapping: DopplerAxisMapping = t._axis_mapping
    peaks: list[DopplerPeakMarker] = t._peak_markers
    for index in reversed(range(len(peaks))):
        marker = peaks[index]
        marker_xy = (
            mapping.x_from_time_ms(marker.time_ms),
            mapping.y_from_velocity_cm_s(marker.velocity_cm_s),
        )
        if near_point(x_px, y_px, marker_xy):
            t._peak_drag_index = index
            return True
    return False


def move_peak_drag(t: Any, x_px: float, y_px: float) -> bool:
    """Move the active peak and emit updated physical measurements."""
    if t._peak_drag_index is None:
        return False
    mapping: DopplerAxisMapping = t._axis_mapping
    peaks: list[DopplerPeakMarker] = t._peak_markers
    index = int(t._peak_drag_index)
    dragged = peaks[index]
    peaks[index] = DopplerPeakMarker(
        label=dragged.label,
        time_ms=mapping.time_ms_from_x(float(x_px)),
        velocity_cm_s=mapping.velocity_cm_s_from_y(float(y_px)),
        measurement_id=dragged.measurement_id,
        mode=dragged.mode,
        accepted=dragged.accepted,
    )
    t._refresh_peak_scatter()
    t._emit_markers_changed()
    return True


def distance_to_trace(t: Any, x_px: float, y_px: float, trace: DopplerTrace) -> float:
    mapping: DopplerAxisMapping = t._axis_mapping
    best = float("inf")
    for time_ms, velocity_cm_s in trace.points:
        px = mapping.x_from_time_ms(time_ms)
        py = mapping.y_from_velocity_cm_s(velocity_cm_s)
        best = min(best, max(abs(x_px - px), abs(y_px - py)))
    return best


def remove_measurement_near(t: Any, x_px: float, y_px: float, *, tol_px: float = DELETE_HIT_TOLERANCE_PX) -> bool:
    """Delete the measurement under the cursor when correcting repeated beats.

    Repeated measurements accumulate across beats, so a misplaced click must be
    removable: the nearest peak marker, interval bar or trace within *tol_px*
    of the cursor is deleted and the change is emitted. Returns ``True`` when
    something was removed.
    """
    mapping: DopplerAxisMapping = t._axis_mapping
    peaks: list[DopplerPeakMarker] = t._peak_markers
    intervals: list[DopplerIntervalMarker] = t._interval_markers
    traces: list[DopplerTrace] = t._traces

    best: tuple[float, str, int] | None = None
    for index, peak_marker in enumerate(peaks):
        point = (
            mapping.x_from_time_ms(peak_marker.time_ms),
            mapping.y_from_velocity_cm_s(peak_marker.velocity_cm_s),
        )
        distance = max(abs(x_px - point[0]), abs(y_px - point[1]))
        if distance <= tol_px and (best is None or distance < best[0]):
            best = (distance, "peak", index)
    for index, interval_marker in enumerate(intervals):
        x_start = mapping.x_from_time_ms(interval_marker.start_time_ms)
        x_end = mapping.x_from_time_ms(interval_marker.end_time_ms)
        y_bar = float(t._interval_guide.baseline_y())
        if min(x_start, x_end) - tol_px <= x_px <= max(x_start, x_end) + tol_px:
            v1, v2 = interval_marker.start_velocity_cm_s, interval_marker.end_velocity_cm_s
            if v1 is not None and v2 is not None and x_end != x_start:
                fraction = min(1.0, max(0.0, (x_px - x_start) / (x_end - x_start)))
                y_bar = mapping.y_from_velocity_cm_s(v1 + fraction * (v2 - v1))
            distance = abs(y_px - y_bar)
            if distance <= tol_px and (best is None or distance < best[0]):
                best = (distance, "interval", index)
    for index, trace in enumerate(traces):
        distance = float(t._distance_to_trace(x_px, y_px, trace))
        if distance <= tol_px and (best is None or distance < best[0]):
            best = (distance, "trace", index)
    if best is None:
        return False
    _, kind, index = best
    if kind == "peak":
        del peaks[index]
        t._peak_drag_index = None
        t._refresh_peak_scatter()
    elif kind == "interval":
        del intervals[index]
        t._redraw_intervals()
    else:
        del traces[index]
        t._redraw_traces()
    t.markers_changed.emit(t._build_measurement_dto())
    return True


def activate_workflow_step(t: Any) -> None:
    workflow: tuple[tuple[str, str], ...] | None = t._workflow
    workflow_index = int(t._workflow_index)
    if workflow is None or workflow_index >= len(workflow):
        t._workflow = None
        t._tool_mode = "none"
        t.workflow_completed.emit()
        return
    mode, label = workflow[workflow_index]
    t._tool_mode = mode
    if mode == "peak":
        t.set_peak_label(label, single_shot=True)
    elif mode == "interval":
        t.set_interval_label(label, single_shot=True)
        t._active_interval_start = None
        if label == "DT":
            e_time = t._find_peak_time("E")
            if e_time is not None:
                t.prefill_interval_start(e_time)
    prompt = t.workflow_prompt()
    if prompt:
        t.workflow_step_changed.emit(prompt)
