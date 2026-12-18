"""PyQtGraph graphics builders and redraw routines for Doppler overlays (seam 134)."""

from __future__ import annotations

import logging
from typing import Any, cast

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QPen

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.calculations.bernoulli import pressure_gradient_mmhg
from echo_personal_tool.domain.calculations.doppler_metrics import heart_rate_from_interval_ms, interval_value_ms
from echo_personal_tool.domain.calculations.vessel_metrics import VesselMetrics
from echo_personal_tool.domain.doppler_catalog import (
    HEART_RATE_INTERVAL_LABEL,
    canonical_interval_label,
    canonical_peak_label,
    flow_site_from_peak_label,
    format_velocity_measurement,
)
from echo_personal_tool.domain.measurement_catalog import format_measurement
from echo_personal_tool.domain.models import (
    DopplerIntervalMarker,
    DopplerPeakMarker,
    DopplerTrace,
)
from echo_personal_tool.domain.models.doppler_axis import DopplerAxisMapping
from echo_personal_tool.domain.services.cardiac_cycle_service import CardiacCycle
from echo_personal_tool.domain.services.doppler_repeats import (
    keep_newest_per_label,
    new_measurement_id,
)
from echo_personal_tool.domain.services.nomenclature import flow_measurement_id, marker_label
from echo_personal_tool.presentation import dark_theme

logger = logging.getLogger("echo_personal_tool.presentation.doppler_overlay")

_PEAK_LABEL_MEASUREMENT_IDS: dict[str, str] = {
    "e": "mv.e",
    "a": "mv.a",
    "e_sept": "tdi.e_sept",
    "e_lat": "tdi.e_lat",
    "s_sept": "tdi.s_prime_sept",
    "s_lat": "tdi.s_prime_lat",
    "s_rv": "rv.s_prime",
}


def peak_measurement_id(label: str) -> str:
    direct = _PEAK_LABEL_MEASUREMENT_IDS.get(label.strip().lower())
    if direct is not None:
        return direct
    site = flow_site_from_peak_label(label)
    if site is not None:
        return flow_measurement_id(site, "Vmax")
    return "doppler.vmax"


def peak_marker_caption(marker: DopplerPeakMarker) -> str:
    """On-spectrum caption of one peak marker (Э2, issue 482)."""
    magnitude = abs(marker.velocity_cm_s)
    measurement_id = peak_measurement_id(marker.label)
    vel_text, unit = format_velocity_measurement(measurement_id, magnitude, marker.mode)
    # The marker keeps its storage label (``s_prime_rv``) in the document; the
    # caption reads the clinical name (2026-11-17 list, item 4).
    text = f"{marker_label(marker.label)} {vel_text} {unit}"
    if flow_site_from_peak_label(marker.label) is not None:
        pg_val = pressure_gradient_mmhg(magnitude)
        if pg_val is not None:
            pg_text = format_measurement("doppler.pg_peak", pg_val, "mmHg")
            text += f" · PGmax {pg_text} mmHg"
    return text


def peak_scatter_spot(marker: DopplerPeakMarker, mapping: DopplerAxisMapping, tokens: dict[str, str]) -> dict[str, Any]:
    if marker.accepted:
        pen = pg.mkPen(tokens["overlay.peak"], width=2)
        brush = pg.mkBrush(tokens["overlay.peak.fill"])
    else:
        pen = pg.mkPen(tokens["text.disabled"], width=1, style=Qt.PenStyle.DashLine)
        brush = pg.mkBrush(tokens["text.disabled"])
    return {
        "pos": (mapping.x_from_time_ms(marker.time_ms), mapping.y_from_velocity_cm_s(marker.velocity_cm_s)),
        "data": marker.label,
        "pen": pen,
        "brush": brush,
    }


def peak_caption_item(marker: DopplerPeakMarker, mapping: DopplerAxisMapping) -> pg.TextItem:
    caption = peak_marker_caption(marker)
    color = dark_theme.get_theme_tokens()["overlay.peak.caption"]
    if not marker.accepted:
        caption = tr("doppler_repeats.excluded_marker", caption=caption)
        color = dark_theme.get_theme_tokens()["text.disabled"]
    item = pg.TextItem(caption, color=color, fill=(0, 0, 0, 180), anchor=(0.0, 1.0))
    item.setZValue(21)
    item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
    item.setPos(mapping.x_from_time_ms(marker.time_ms), mapping.y_from_velocity_cm_s(marker.velocity_cm_s))
    return item


def trace_pen_brush(trace: DopplerTrace) -> tuple[QPen, QBrush | None]:
    if trace.accepted:
        return (
            cast(QPen, pg.mkPen(dark_theme.get_theme_tokens()["overlay.doppler.trace"], width=2)),
            cast(QBrush, pg.mkBrush(21, 101, 192, 70)),
        )
    return (
        cast(QPen, pg.mkPen(dark_theme.get_theme_tokens()["text.disabled"], width=1, style=Qt.PenStyle.DashLine)),
        None,
    )


def interval_pen(marker: DopplerIntervalMarker) -> QPen:
    if marker.accepted:
        return cast(QPen, pg.mkPen(dark_theme.get_theme_tokens()["overlay.doppler.interval"], width=3))
    return cast(QPen, pg.mkPen(dark_theme.get_theme_tokens()["text.disabled"], width=2, style=Qt.PenStyle.DashLine))


def build_vessel_text(psv_cm_s: float, edv_cm_s: float, metrics: VesselMetrics) -> pg.TextItem:
    lines = [
        f"PSV: {format_measurement('vessel.psv', psv_cm_s, 'cm/s')} cm/s",
        f"EDV: {format_measurement('vessel.edv', edv_cm_s, 'cm/s')} cm/s",
        f"RI: {format_measurement('vessel.ri', metrics.ri, '')}" if metrics.ri is not None else "RI: —",
        f"S/D: {format_measurement('vessel.sd', metrics.sd, '')}" if metrics.sd is not None else "S/D: —",
        f"MV≈: {format_measurement('vessel.mv', metrics.mv_approx, 'cm/s')} cm/s"
        if metrics.mv_approx is not None
        else "MV≈: —",
    ]
    if not metrics.valid:
        lines.append(tr("doppler.check_points"))
    text = "\n".join(lines)
    item = pg.TextItem(text, anchor=(1.0, 0.0), fill=(0, 0, 0, 200))
    item.setZValue(30)
    return item


def clear_vessel_cycle_graphics(t: Any) -> None:
    if t._vessel_cycle_band is not None:
        try:
            t._plot.removeItem(t._vessel_cycle_band)
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)
        t._vessel_cycle_band = None
    if t._vessel_cycle_text is not None:
        try:
            t._plot.removeItem(t._vessel_cycle_text)
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)
        t._vessel_cycle_text = None


def redraw_vessel_cycle_graphics(t: Any) -> None:
    t._clear_vessel_cycle_graphics()
    cycles: tuple[CardiacCycle, ...] = t._vessel_cycles
    if not t._vessel_cycle_selection or not cycles:
        return
    mapping: DopplerAxisMapping = t._axis_mapping
    index = min(max(int(t._vessel_cycle_index), 0), len(cycles) - 1)
    cycle = cycles[index]
    x_start = mapping.x_from_time_ms(cycle.start_ms)
    x_end = mapping.x_from_time_ms(cycle.end_ms)
    top = -1.0
    bottom = mapping.plot_height + 1.0
    band = pg.PlotDataItem(
        [x_start, x_end],
        [top, top],
        pen=pg.mkPen(255, 235, 59, 40),
        brush=pg.mkBrush(255, 235, 59, 40),
    )
    band.setZValue(23)
    band.setFillLevel(bottom)
    t._plot.addItem(band)
    t._vessel_cycle_band = band
    candidate = t.vessel_cycle_candidate()
    if candidate is not None:
        label = pg.TextItem(
            tr("doppler.psv_candidate", value=f"{candidate:.1f}"),
            anchor=(0.0, 0.0),
            fill=(0, 0, 0, 200),
        )
        label.setZValue(30)
        label.setPos(x_start, top + 2)
        t._plot.addItem(label)
        t._vessel_cycle_text = label


def redraw_vessel_graphics(t: Any) -> None:
    if t._vessel_points is not None:
        t._plot.removeItem(t._vessel_points)
        t._vessel_points = None
    if t._vessel_text_item is not None:
        t._plot.removeItem(t._vessel_text_item)
        t._vessel_text_item = None

    spots: list[dict[str, Any]] = []
    if t._vessel_psv_px is not None:
        spots.append({"pos": t._vessel_psv_px, "data": "PSV"})
    if t._vessel_edv_px is not None:
        spots.append({"pos": t._vessel_edv_px, "data": "EDV"})
    if spots:
        t._vessel_points = pg.ScatterPlotItem(
            size=10, pen=pg.mkPen(dark_theme.get_theme_tokens()["overlay.doppler.point"], width=1)
        )
        t._vessel_points.setZValue(25)
        t._vessel_points.setData(spots)
        t._plot.addItem(t._vessel_points)

    mapping: DopplerAxisMapping = t._axis_mapping
    values = t.get_vessel_values()
    metrics = t.get_vessel_metrics()
    if values is not None and metrics is not None:
        psv, edv = values
        t._vessel_text_item = build_vessel_text(psv, edv, metrics)
        roi = mapping.roi
        if roi is not None:
            t._vessel_text_item.setPos(roi.x1, roi.y0)
        else:
            t._vessel_text_item.setPos(mapping.plot_width, 0.0)
        t._plot.addItem(t._vessel_text_item)

    t._redraw_vessel_cycle_graphics()


def refresh_calibration_graphics(t: Any) -> None:
    mapping: DopplerAxisMapping = t._axis_mapping
    roi = mapping.roi
    if not t._show_calibration_roi:
        # Visualization disabled: hide both the ROI frame and the
        # baseline/calibration line so no technical graphics leak onto
        # files like i-54b4951f214f6290271e47756f164003.dcm.
        t._roi_item.setData([], [])
        t._baseline_item.setData([], [])
        return
    if roi is not None:
        xs = [roi.x0, roi.x1, roi.x1, roi.x0, roi.x0]
        ys = [roi.y0, roi.y0, roi.y1, roi.y1, roi.y0]
        t._roi_item.setData(xs, ys)
    else:
        t._roi_item.setData([], [])

    if not mapping.has_roi_calibration:
        t._baseline_item.setData([], [])
        return

    baseline_y = mapping.baseline_plot_y()
    if baseline_y is not None and roi is not None:
        t._baseline_item.setData([roi.x0, roi.x1], [baseline_y, baseline_y])
    else:
        t._baseline_item.setData([], [])


def refresh_peak_scatter(t: Any) -> None:
    mapping: DopplerAxisMapping = t._axis_mapping
    peaks: list[DopplerPeakMarker] = t._peak_markers
    tokens = dark_theme.get_theme_tokens()
    spots = [peak_scatter_spot(marker, mapping, tokens) for marker in peaks]
    t._peak_scatter.setData(spots)
    t._refresh_peak_captions()


def refresh_peak_captions(t: Any) -> None:
    """Rebuild the on-spectrum value caption of every peak marker."""
    for item in t._peak_label_items:
        t._plot.removeItem(item)
    t._peak_label_items = []
    mapping: DopplerAxisMapping = t._axis_mapping
    peaks: list[DopplerPeakMarker] = t._peak_markers
    for marker in peaks:
        item = peak_caption_item(marker, mapping)
        t._plot.addItem(item)
        t._peak_label_items.append(item)


def add_interval_item(t: Any, marker: DopplerIntervalMarker) -> None:
    mapping: DopplerAxisMapping = t._axis_mapping
    x_start = mapping.x_from_time_ms(marker.start_time_ms)
    x_end = mapping.x_from_time_ms(marker.end_time_ms)
    y_base = float(t._interval_guide.baseline_y())
    pen = interval_pen(marker)
    if marker.start_velocity_cm_s is not None and marker.end_velocity_cm_s is not None:
        y_start = mapping.y_from_velocity_cm_s(marker.start_velocity_cm_s)
        y_end = mapping.y_from_velocity_cm_s(marker.end_velocity_cm_s)
        slope = pg.PlotDataItem([x_start, x_end], [y_start, y_end], pen=pen)
        slope.setZValue(18)
        t._plot.addItem(slope)
        t._interval_items.append(slope)
        value = interval_value_ms(marker)
        if value is not None:
            caption = pg.TextItem(
                f"{marker.label} {format_measurement('doppler.pht', value, 'ms')} ms",
                color=dark_theme.get_theme_tokens()["overlay.doppler.interval.text"],
                anchor=(0.5, 1.0),
            )
            caption.setPos((x_start + x_end) / 2.0, (y_start + y_end) / 2.0)
            caption.setZValue(20)
            t._plot.addItem(caption)
            t._interval_items.append(caption)
        return
    interval_item = pg.PlotDataItem(
        [x_start, x_end],
        [y_base, y_base],
        pen=pen,
    )
    interval_item.setZValue(18)
    t._plot.addItem(interval_item)
    t._interval_items.append(interval_item)
    tick_half = 6.0
    for x_tick in (x_start, x_end):
        tick_item = pg.PlotDataItem(
            [x_tick, x_tick],
            [y_base - tick_half, y_base + tick_half],
            pen=pen,
        )
        tick_item.setZValue(19)
        t._plot.addItem(tick_item)
        t._interval_items.append(tick_item)
    if canonical_interval_label(marker.label) == HEART_RATE_INTERVAL_LABEL:
        duration_ms = abs(marker.end_time_ms - marker.start_time_ms)
        bpm = heart_rate_from_interval_ms(duration_ms)
        if bpm is not None:
            text = (
                f"{tr('mmode.label_hr')} {format_measurement('hr', bpm, 'bpm')} {tr('unit.bpm')}"
                f" · Δt {format_measurement('doppler.pht', duration_ms, 'ms')} ms"
            )
            caption = pg.TextItem(
                text, color=dark_theme.get_theme_tokens()["overlay.doppler.interval.text"], anchor=(0.5, 1.0)
            )
            caption.setPos((x_start + x_end) / 2.0, y_base - 8.0)
            caption.setZValue(20)
            t._plot.addItem(caption)
            t._interval_items.append(caption)


def redraw_intervals(t: Any) -> None:
    for item in t._interval_items:
        t._plot.removeItem(item)
    t._interval_items.clear()
    intervals: list[DopplerIntervalMarker] = t._interval_markers
    for marker in intervals:
        t._add_interval_item(marker)


def redraw_traces(t: Any) -> None:
    for item in t._trace_items:
        t._plot.removeItem(item)
    t._trace_items.clear()
    mapping: DopplerAxisMapping = t._axis_mapping
    traces: list[DopplerTrace] = t._traces
    for trace in traces:
        if len(trace.points) < 2:
            continue
        xs = [mapping.x_from_time_ms(point[0]) for point in trace.points]
        ys = [mapping.y_from_velocity_cm_s(point[1]) for point in trace.points]
        pen, brush = trace_pen_brush(trace)
        item = pg.PlotDataItem(pen=pen, brush=brush)
        item.setZValue(15)
        item.setFillLevel(t._baseline_plot_y_px())
        item.setData(xs, ys)
        t._plot.addItem(item)
        t._trace_items.append(item)


def add_peak_marker(t: Any, time_ms: float, velocity_cm_s: float) -> None:
    label = str(t._current_peak_label())
    marker = DopplerPeakMarker(
        label=label,
        time_ms=float(time_ms),
        velocity_cm_s=float(velocity_cm_s),
        measurement_id=new_measurement_id(),
        mode=str(t._doppler_mode),
    )
    # Measuring the same parameter again stores another measurement
    # (several beats, atrial fibrillation) instead of replacing the first.
    # The report then shows the mean of the last three; Delete removes the
    # measurement under the cursor when one was placed by mistake.
    peaks: list[DopplerPeakMarker] = t._peak_markers
    peaks.append(marker)
    t._peak_markers = list(keep_newest_per_label(peaks, label_of=lambda item: canonical_peak_label(item.label)))
    t._refresh_peak_scatter()
    t._advance_peak_label()
    t._emit_markers_changed()
    if t._workflow is not None:
        t._complete_workflow_step()
    elif t._single_shot_peak:
        t._tool_mode = "none"


def add_interval_marker(t: Any, end_time_ms: float, end_velocity_cm_s: float | None = None) -> None:
    start_time_ms = float(t._active_interval_start) if t._active_interval_start is not None else float(end_time_ms)
    label = str(t._current_interval_label())
    marker = DopplerIntervalMarker(
        label=label,
        start_time_ms=start_time_ms,
        end_time_ms=float(end_time_ms),
        start_velocity_cm_s=t._active_interval_velocity if end_velocity_cm_s is not None else None,
        end_velocity_cm_s=end_velocity_cm_s,
        measurement_id=new_measurement_id(),
    )
    intervals: list[DopplerIntervalMarker] = t._interval_markers
    intervals.append(marker)
    t._interval_markers = list(
        keep_newest_per_label(intervals, label_of=lambda item: canonical_interval_label(item.label))
    )
    t._redraw_intervals()
    t._active_interval_start = None
    t._active_interval_velocity = None
    t._interval_guide.clear_preview()
    t._advance_interval_label()
    t._interval_guide.refresh()
    t._emit_markers_changed()
    if t._workflow is not None:
        t._complete_workflow_step()
    elif t._single_shot_interval:
        t._tool_mode = "none"
