"""Auto-traced envelope application, Auto VTI trace commit, and multi-beat vessel averaging (seam 131)."""

from __future__ import annotations

import logging
import statistics
from typing import Any

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.domain.models import DopplerTrace
from echo_personal_tool.domain.models.doppler_axis import DopplerAxisMapping
from echo_personal_tool.domain.services.cardiac_cycle_service import (
    CardiacCycle,
    derive_psv_edv_indices_per_cycle,
    derive_psv_edv_indices_with_cycles,
)
from echo_personal_tool.domain.services.doppler_trace_points import (
    filter_velocity_spikes,
    finalize_vti_trace_points,
)
from echo_personal_tool.presentation import dark_theme

logger = logging.getLogger("echo_personal_tool.presentation.doppler_overlay")

_AUTO_VTI_PEAK_GUIDE_LABELS = frozenset(
    {
        "VTI MV",
        "VTI MR",
        "VTI AV",
        "VTI AR",
        "VTI TV",
        "VTI PV",
        "VTI TR",
        "VTI PR",
    }
)


def derive_psv_edv_indices(
    envelope: tuple[tuple[float, float], ...],
    *,
    below_baseline: bool = False,
) -> tuple[int, int]:
    """Return indices of the PSV and EDV points of an auto-traced envelope.

    Envelope points are plot coordinates ``(x_px, y_px)`` with velocity
    increasing upward, so PSV (max velocity) is the minimum y and EDV
    (diastolic minimum velocity) is the maximum y inside the search window.
    EDV falls back to the last envelope point when the post-PSV segment is
    too short or the found minimum is too close to the cycle end (unreliable).
    When *below_baseline* is set the y axis is reflected first so a negative
    (below-baseline) envelope is handled symmetrically.
    """
    ys = np.asarray([point[1] for point in envelope])
    if below_baseline:
        ys = -ys
    if len(ys) < 5:
        return int(np.argmin(ys)), len(ys) - 1

    psv_idx = int(np.argmin(ys))
    diastolic = ys[psv_idx:]
    if len(diastolic) < 3:
        return psv_idx, len(ys) - 1

    search_start = int(len(diastolic) * 0.6)
    local_idx = int(np.argmax(diastolic[search_start:])) + search_start
    edv_idx = psv_idx + local_idx

    psv_y = float(ys[psv_idx])
    last_y = float(ys[-1])
    edv_y = float(ys[edv_idx])
    fall_px = last_y - psv_y
    if fall_px > 0 and (edv_y - last_y) < 0.05 * fall_px:
        edv_idx = len(ys) - 1

    return psv_idx, edv_idx


def clear_auto_envelope(t: Any) -> None:
    if t._auto_envelope_item is not None:
        try:
            t._plot.removeItem(t._auto_envelope_item)
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)
        t._auto_envelope_item = None
    if t._auto_peak_guide_item is not None:
        try:
            t._plot.removeItem(t._auto_peak_guide_item)
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)
        t._auto_peak_guide_item = None


def show_auto_peak_guide(t: Any, envelope: tuple[tuple[float, float], ...]) -> None:
    if not envelope:
        return
    baseline_y = float(t._baseline_plot_y_px())
    if bool(t._envelope_below_baseline(envelope)):
        peak_index = max(range(len(envelope)), key=lambda index: envelope[index][1])
    else:
        peak_index = min(range(len(envelope)), key=lambda index: envelope[index][1])
    peak_x, peak_y = envelope[peak_index]
    item = pg.PlotDataItem(
        [peak_x, peak_x],
        [baseline_y, peak_y],
        pen=pg.mkPen(dark_theme.get_theme_tokens()["overlay.peak.guide"], width=2, style=Qt.PenStyle.DashLine),
    )
    item.setZValue(26)
    t._plot.addItem(item)
    t._auto_peak_guide_item = item


def apply_auto_trace(
    t: Any,
    envelope: tuple[tuple[float, float], ...],
    *,
    cycles: tuple[CardiacCycle, ...] = (),
) -> tuple[float, float] | None:
    """Render an auto-traced envelope and derive PSV/EDV markers.

    PSV is taken at the highest-velocity envelope point (minimum plot y),
    EDV at the diastolic minimum after the peak. When *cycles* (from the
    ECG cardiac-cycle service) are given, PSV/EDV are snapped inside the
    ECG cycle containing the systolic peak; otherwise the whole-envelope
    heuristic is used. Returns (psv, edv) in cm/s or None.
    """
    t._reset_vessel_cycle_selection()
    t._clear_auto_envelope()
    if not envelope or len(envelope) < 2:
        return None
    xs = [p[0] for p in envelope]
    ys = [p[1] for p in envelope]
    item = pg.PlotDataItem(xs, ys, pen=pg.mkPen(dark_theme.get_theme_tokens()["overlay.doppler.envelope"], width=2))
    item.setZValue(24)
    t._plot.addItem(item)
    t._auto_envelope_item = item

    mapping: DopplerAxisMapping = t._axis_mapping
    cycle_snapped = None
    below_baseline = bool(t._envelope_below_baseline(envelope))
    if cycles:
        cycle_snapped = derive_psv_edv_indices_with_cycles(
            envelope,
            cycles,
            mapping,
            below_baseline=below_baseline,
        )
    if cycle_snapped is not None:
        psv_idx, edv_idx, edv_value = cycle_snapped
        t._vessel_cycle_source = cycles[0].source
    else:
        psv_idx, edv_idx = derive_psv_edv_indices(
            envelope,
            below_baseline=below_baseline,
        )
        t._vessel_cycle_source = "image"
        edv_value = envelope[edv_idx][1]
    psv_x, psv_y = envelope[psv_idx]
    edv_x = envelope[edv_idx][0]
    psv = mapping.velocity_cm_s_from_y(psv_y)
    edv = mapping.velocity_cm_s_from_y(edv_value)

    t._vessel_mode = "done"
    t._vessel_psv_px = (psv_x, psv_y)
    t._vessel_edv_px = (edv_x, edv_value)
    t._redraw_vessel_graphics()
    return psv, edv


def apply_auto_vti_trace(
    t: Any,
    envelope: tuple[tuple[float, float], ...],
    *,
    cycles: tuple[CardiacCycle, ...] = (),
    trace_label: str = "VTI",
    time_range_ms: tuple[float, float] | None = None,
) -> bool:
    """Commit a clipped auto-envelope as an editable VTI trace.

    When *time_range_ms* is given, the envelope is clipped to the user-
    selected time span. When ECG *cycles* are given (and no time range),
    the envelope is clipped to the cycle containing the highest-velocity
    sample. Otherwise the whole envelope is used. Returns ``True`` when a
    trace was committed.
    """
    t._clear_auto_envelope()
    if not envelope or len(envelope) < 2:
        return False
    mapping: DopplerAxisMapping = t._axis_mapping
    ys = [p[1] for p in envelope]
    clipped = envelope
    if time_range_ms is not None:
        t_start, t_end = time_range_ms
        clipped = tuple(p for p in envelope if t_start <= mapping.time_ms_from_x(p[0]) <= t_end)
        if len(clipped) < 3:
            return False
    elif cycles:
        peak_time = mapping.time_ms_from_x(envelope[int(np.argmin(ys))][0])
        cycle = next((c for c in cycles if c.start_ms <= peak_time <= c.end_ms), None)
        if cycle is not None:
            clipped = tuple(p for p in envelope if cycle.start_ms <= mapping.time_ms_from_x(p[0]) <= cycle.end_ms)
            if len(clipped) < 3:
                return False

    xs = [p[0] for p in clipped]
    ys = [p[1] for p in clipped]
    item = pg.PlotDataItem(xs, ys, pen=pg.mkPen(dark_theme.get_theme_tokens()["overlay.doppler.envelope"], width=2))
    item.setZValue(24)
    t._plot.addItem(item)
    t._auto_envelope_item = item

    mapped = [
        (
            mapping.time_ms_from_x(point[0]),
            mapping.velocity_cm_s_from_y(point[1]),
        )
        for point in clipped
    ]
    roi = mapping.roi
    max_velocity = mapping.velocity_span_cm_s
    if roi is not None:
        max_velocity = max(
            max_velocity,
            abs(mapping.velocity_cm_s_from_y(roi.y0)),
            abs(mapping.velocity_cm_s_from_y(roi.y1)),
        )
    filtered = filter_velocity_spikes(mapped, max_velocity_cm_s=max_velocity)
    finalized = finalize_vti_trace_points(filtered)
    if len(finalized) < 3:
        return False
    t._append_trace(DopplerTrace(label=trace_label, points=finalized))
    if trace_label.strip().upper() in _AUTO_VTI_PEAK_GUIDE_LABELS:
        guide_points = tuple(
            (
                mapping.x_from_time_ms(time_ms),
                mapping.y_from_velocity_cm_s(velocity_cm_s),
            )
            for time_ms, velocity_cm_s in finalized
        )
        t._show_auto_peak_guide(guide_points)
    t._tool_mode = "none"
    t.markers_changed.emit(t._build_measurement_dto())
    return True


def apply_averaged_vessel(
    t: Any,
    envelope: tuple[tuple[float, float], ...],
    *,
    cycles: tuple[CardiacCycle, ...] = (),
    max_beats: int = 3,
) -> tuple[float, float] | None:
    """Average PSV/EDV across up to *max_beats* cardiac cycles.

    Per-cycle PSV/EDV are derived inside each cycle's own diastolic window;
    the PSV and EDV are the MEDIANS across the contributing cycles, which
    makes the result robust to one corrupted (artifact) beat. Markers are
    placed at the median velocities on the first beat's times. Stores the
    contributing cycles and per-cycle PSV candidates and activates the
    manual cycle-selection correction mode. Returns ``(psv, edv)`` in cm/s
    or ``None`` when no cycle yields a valid snapshot.
    """
    t._reset_vessel_cycle_selection()
    t._clear_auto_envelope()
    if not envelope or len(envelope) < 2 or not cycles:
        return None
    xs = [p[0] for p in envelope]
    ys = [p[1] for p in envelope]
    item = pg.PlotDataItem(xs, ys, pen=pg.mkPen(dark_theme.get_theme_tokens()["overlay.doppler.envelope"], width=2))
    item.setZValue(24)
    t._plot.addItem(item)
    t._auto_envelope_item = item

    mapping: DopplerAxisMapping = t._axis_mapping
    per_cycle = derive_psv_edv_indices_per_cycle(
        envelope,
        cycles,
        mapping,
        below_baseline=bool(t._envelope_below_baseline(envelope)),
        max_cycles=max_beats,
    )
    if not per_cycle:
        return None
    psv_entries = [
        (
            mapping.time_ms_from_x(envelope[psv_idx][0]),
            mapping.velocity_cm_s_from_y(envelope[psv_idx][1]),
        )
        for psv_idx, _, _, _ in per_cycle
    ]
    edv_values = [mapping.velocity_cm_s_from_y(edv_value) for _, _, edv_value, _ in per_cycle]
    psv_median = statistics.median(entry[1] for entry in psv_entries)
    edv_median = statistics.median(edv_values)
    psv_time = envelope[per_cycle[0][0]][0]
    edv_time = envelope[per_cycle[0][1]][0]

    t._vessel_mode = "done"
    t._vessel_psv_px = (psv_time, mapping.y_from_velocity_cm_s(psv_median))
    t._vessel_edv_px = (edv_time, mapping.y_from_velocity_cm_s(edv_median))
    t._vessel_cycle_source = cycles[0].source
    t._vessel_averaged_cycles = len(per_cycle)
    t._vessel_cycles = tuple(cycles[idx] for _, _, _, idx in per_cycle)
    t._vessel_cycle_psv_candidates = tuple(psv_entries)
    t._vessel_cycle_index = 0
    t._vessel_cycle_selection = True
    t._redraw_vessel_graphics()
    t._redraw_vessel_cycle_graphics()
    return psv_median, edv_median
