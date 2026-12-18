"""Compute Doppler indices from marker DTOs."""

from __future__ import annotations

from collections.abc import Iterable
from math import isfinite, sqrt

import numpy as np

from echo_personal_tool.domain.calculations.bernoulli import pressure_gradient_mmhg
from echo_personal_tool.domain.doppler_catalog import (
    FLOW_SITES,
    HEART_RATE_INTERVAL_LABEL,
    PRESSURE_HALF_TIME_LABELS,
    canonical_interval_label,
    flow_site_from_peak_label,
    flow_site_from_trace_label,
)
from echo_personal_tool.domain.models.doppler import (
    DopplerIntervalMarker,
    DopplerMeasurementDTO,
    DopplerPeakMarker,
    DopplerTrace,
)
from echo_personal_tool.domain.models.measurements import DopplerFlowResult, DopplerResults
from echo_personal_tool.domain.services.doppler_repeats import (
    REPORT_WINDOW,
    RepeatStatistics,
    mean_of_last,
    repeat_statistics,
    select_last_accepted,
)


def _normalize_label(label: str) -> str:
    return label.strip().lower().replace("'", "_prime").replace("′", "_prime").replace(" ", "_")


def _matching_peaks(dto: DopplerMeasurementDTO, labels: set[str]) -> list[float]:
    """Magnitudes of every measurement whose normalized label is in *labels*.

    Storage keeps the signed calibration truth (below-baseline jets are
    negative); every clinical read — ratios, criteria, norms — uses the
    magnitude, so the sign is normalized here, at the compute boundary (Э2).
    """
    return [abs(peak.velocity_cm_s) for peak in dto.peaks if peak.accepted and _normalize_label(peak.label) in labels]


def _find_peak_velocity(dto: DopplerMeasurementDTO, *labels: str) -> float | None:
    """Mean of the most recent measurements of one peak parameter (D-23).

    Repeated measurements (several beats, atrial fibrillation) are stored side
    by side and the protocol uses the mean of the last three.  With a single
    measurement the result is that measurement, so legacy data is unchanged.
    """
    wanted = {_normalize_label(label) for label in labels}
    return mean_of_last(_matching_peaks(dto, wanted))


def reversal_markers(peaks: Iterable[DopplerPeakMarker], label: str) -> tuple[DopplerPeakMarker, ...]:
    """Use only accepted, finite PW landmarks; an unknown mode is not verified PW."""
    return tuple(
        p
        for p in peaks
        if _normalize_label(p.label) == _normalize_label(label)
        and p.accepted
        and p.mode.upper() == "PW"
        and isfinite(p.velocity_cm_s)
        and p.velocity_cm_s != 0
    )[-REPORT_WINDOW:]


def pressure_half_time_ms(dt_ms: float, v1: float, v2: float) -> float | None:
    """Linear deceleration from peak v1 to v2; pressure is proportional to v²."""
    if not all(map(isfinite, (dt_ms, v1, v2))) or dt_ms <= 0.0:
        return None
    if abs(v2) >= abs(v1) or (v2 != 0.0 and (v1 < 0.0) != (v2 < 0.0)):
        return None
    value = dt_ms * (1.0 - 1.0 / sqrt(2.0)) / (1.0 - abs(v2) / abs(v1))
    return value if isfinite(value) and value > 0.0 else None


def interval_value_ms(marker: DopplerIntervalMarker) -> float | None:
    dt_ms = marker.end_time_ms - marker.start_time_ms
    v1, v2 = marker.start_velocity_cm_s, marker.end_velocity_cm_s
    if canonical_interval_label(marker.label) not in PRESSURE_HALF_TIME_LABELS:
        return abs(dt_ms)
    if v1 is None or v2 is None:
        # A legacy time-only marker cannot establish pressure half-time.
        return None
    return pressure_half_time_ms(dt_ms, v1, v2)


def _find_interval_duration_ms(dto: DopplerMeasurementDTO, label: str) -> float | None:
    wanted = _normalize_label(label)
    return mean_of_last(
        value
        for interval in dto.intervals
        if interval.accepted and _normalize_label(interval.label) == wanted
        if (value := interval_value_ms(interval)) is not None
    )


def peak_repeat_count(peaks: Iterable[DopplerPeakMarker], *labels: str) -> int:
    """How many accepted measurements of one parameter the markers hold.

    The repeat window (``doppler_repeats.REPORT_WINDOW``) is applied at
    :func:`_find_peak_velocity`; the count is the honest «n измерений» behind
    that mean (the diastology panel). Works on any marker iterable — the raw
    DTO and the aggregated ``DopplerResults.peaks`` alike.
    """
    wanted = {_normalize_label(label) for label in labels}
    return sum(1 for peak in peaks if peak.accepted and _normalize_label(peak.label) in wanted)


def interval_repeat_count(intervals: Iterable[DopplerIntervalMarker], label: str) -> int:
    """How many accepted interval markers of one label the markers hold."""
    wanted = _normalize_label(label)
    return sum(1 for interval in intervals if interval.accepted and _normalize_label(interval.label) == wanted)


def heart_rate_from_interval_ms(duration_ms: float) -> float | None:
    """Convert one positive, finite cardiac-cycle duration (ms) to bpm."""
    if not isfinite(duration_ms) or duration_ms <= 0.0:
        return None
    bpm = 60000.0 / duration_ms
    return bpm if isfinite(bpm) else None


def _find_heart_rate_bpm(dto: DopplerMeasurementDTO) -> float | None:
    """Mean of the last three valid beat-specific rates, like other repeats."""
    rates = (
        heart_rate_from_interval_ms(abs(marker.end_time_ms - marker.start_time_ms))
        for marker in dto.intervals
        if marker.accepted and _normalize_label(marker.label) == _normalize_label(HEART_RATE_INTERVAL_LABEL)
    )
    return mean_of_last(rate for rate in rates if rate is not None)


def _matching_traces(dto: DopplerMeasurementDTO, site: str | None) -> list[DopplerTrace]:
    """Every usable VTI trace of one site, accepted or not."""
    return [
        trace
        for trace in dto.traces
        if flow_site_from_trace_label(trace.label) is not None
        and (site is None or flow_site_from_trace_label(trace.label) == site)
        and len(trace.points) >= 2
    ]


def _site_traces(dto: DopplerMeasurementDTO, site: str | None, *, window: int = REPORT_WINDOW) -> list[DopplerTrace]:
    """The most recent *window* accepted VTI traces of one site (or every site)."""
    return list(
        select_last_accepted(_matching_traces(dto, site), accepted_of=lambda trace: trace.accepted, window=window)
    )


def trace_vti_cm(trace: DopplerTrace) -> float:
    times = [point[0] for point in trace.points]
    velocities = [point[1] for point in trace.points]
    return abs(float(np.trapezoid(velocities, times)) / 1000.0)


def _vti_statistics(dto: DopplerMeasurementDTO, site: str | None = None) -> RepeatStatistics:
    traces = _matching_traces(dto, site)
    return repeat_statistics(
        [trace_vti_cm(trace) for trace in traces],
        [trace.accepted for trace in traces],
    )


def _find_vti_cm(dto: DopplerMeasurementDTO, site: str | None = None) -> float | None:
    """Mean of the most recent VTI traces of a site.

    Matches any trace whose label resolves to a flow site (``VTI``, ``VTI MV``,
    ``VTI MR``, ``VTI AR``, ``VTI TR``, ``VTI PR``, …), so valve-specific
    traces committed by the UI are measured too.  Multi-beat traces produced by
    the auto-trace flow each cover one cardiac cycle; averaging them yields the
    beat-averaged VTI.  Under D-23 at most the last
    :data:`~echo_personal_tool.domain.services.doppler_repeats.REPORT_WINDOW`
    traces enter the mean.  A single manual trace (the common case) averages to
    itself.

    Trace timestamps are milliseconds, so the raw trapezoidal integral of
    (cm/s) over (ms) is 1000x too large; dividing by 1000 yields cm.
    """
    return _vti_statistics(dto, site).mean


def _find_vti_repeats(dto: DopplerMeasurementDTO, site: str | None = None) -> int:
    return len(_site_traces(dto, site))


def _find_peak_velocity_from_trace(dto: DopplerMeasurementDTO, site: str | None = None) -> float | None:
    """Vpeak fallback: mean of the per-trace peaks of the site.

    Used when no explicit Vmax peak marker is placed.  For regurgitation
    traces (negative velocities) the absolute value is taken so the peak
    magnitude is reported correctly, and repeated beat traces are averaged
    like every other repeated parameter (D-23).
    """
    candidates = [max(abs(point[1]) for point in trace.points) for trace in _site_traces(dto, site)]
    return mean_of_last(candidates) if candidates else None


def _find_mean_velocity_from_trace(dto: DopplerMeasurementDTO, site: str | None = None) -> float | None:
    """Vmean from the site traces: mean of per-trace |VTI| / duration.

    An independent ET marker is not tied to this beat. Traces with zero
    duration are skipped. Uses ``abs(VTI)`` so regurgitation traces (negative
    velocities) still yield a positive mean velocity.
    """
    values: list[float] = []
    for trace in _site_traces(dto, site):
        times = [point[0] for point in trace.points]
        velocities = [point[1] for point in trace.points]
        duration_s = (max(times) - min(times)) / 1000.0
        if duration_s <= 0:
            continue
        vti = abs(float(np.trapezoid(velocities, times)) / 1000.0)
        if vti <= 0:
            continue
        values.append(vti / duration_s)
    return mean_of_last(values) if values else None


def _integral_velocity_sq_ms(times: list[float], velocities: list[float], start_ms: float, end_ms: float) -> float:
    """Exact ∫v(t)²dt over [start_ms, end_ms] for a piecewise-linear envelope.

    Velocities are in cm/s and times in ms, so the result has units
    (cm/s)²·ms. Only the portion of each linear segment that falls inside
    the window contributes, so baseline samples outside the flow period are
    correctly excluded.
    """
    points = sorted(zip(times, velocities))
    total = 0.0
    for i in range(len(points) - 1):
        (ta, va), (tb, vb) = points[i], points[i + 1]
        if tb <= start_ms or ta >= end_ms or tb == ta:
            continue
        a = max(ta, start_ms)
        b = min(tb, end_ms)
        if a >= b:
            continue
        va_a = va + (vb - va) * (a - ta) / (tb - ta)
        va_b = va + (vb - va) * (b - ta) / (tb - ta)
        width = b - a
        total += width * (va_a * va_a + va_a * va_b + va_b * va_b) / 3.0
    return total


def _find_mean_pressure_gradient_from_trace(dto: DopplerMeasurementDTO, site: str | None = None) -> float | None:
    """ASE/EACVI PGmean = (1/T)·∫4·v(t)²dt, averaged over the VTI traces.

    The instantaneous Bernoulli gradient is 4·(v/100)² with v in cm/s; this
    is averaged (not derived from Vmean) because Bernoulli is nonlinear:
    4·Vmean² underestimates the true mean gradient.

    Each trace supplies its own integration window. Independently measured ET
    marks do not identify a trace or beat and must not clip its envelope.
    """
    values: list[float] = []
    for trace in _site_traces(dto, site):
        times = [point[0] for point in trace.points]
        velocities = [point[1] for point in trace.points]
        t_min = min(times)
        t_max = max(times)
        start_ms, end_ms = t_min, t_max
        duration_ms = end_ms - start_ms
        if duration_ms <= 0:
            continue
        area_sq_ms = _integral_velocity_sq_ms(times, velocities, start_ms, end_ms)
        pgmean = 4.0 * area_sq_ms / (100.0 * 100.0 * duration_ms)
        if pgmean <= 0:
            continue
        values.append(pgmean)
    if not values:
        return None
    return sum(values) / len(values)


def _site_mode(dto: DopplerMeasurementDTO, site: str) -> str:
    """Acquisition mode of the newest measurement of a site (display hint).

    Peaks win over traces because Vmax display follows the peak markers;
    the trace mode only matters for the trace-derived Vmax fallback.  Empty
    when no contributing measurement captured a mode (legacy records).
    """
    for peak in reversed(dto.peaks):
        if peak.accepted and flow_site_from_peak_label(peak.label) == site and peak.mode:
            return peak.mode
    for trace in reversed(dto.traces):
        if trace.accepted and len(trace.points) >= 2 and flow_site_from_trace_label(trace.label) == site and trace.mode:
            return trace.mode
    return ""


def av_peak_clip(peaks: Iterable[DopplerPeakMarker], traces: Iterable[DopplerTrace]) -> str | None:
    """Highest mean of up to three accepted beats per identifiable AV clip."""
    groups: dict[str, list[float]] = {}
    accepted_peaks = [p for p in peaks if p.accepted and flow_site_from_peak_label(p.label) == "AV"]
    if accepted_peaks:
        for peak in accepted_peaks:
            if peak.sop_instance_uid:
                groups.setdefault(peak.sop_instance_uid, []).append(abs(peak.velocity_cm_s))
    else:
        for trace in traces:
            if (
                trace.accepted
                and trace.sop_instance_uid
                and len(trace.points) >= 2
                and flow_site_from_trace_label(trace.label) == "AV"
            ):
                groups.setdefault(trace.sop_instance_uid, []).append(max(abs(v) for _, v in trace.points))
    return max(groups, key=lambda uid: mean_of_last(groups[uid]) or 0.0, default=None)


def _compute_flow_results(dto: DopplerMeasurementDTO) -> tuple[DopplerFlowResult, ...]:
    """Compute independent values for every measured valve/flow region."""

    measured_sites = {
        site for site in (flow_site_from_peak_label(peak.label) for peak in dto.peaks) if site is not None
    }
    measured_sites.update(
        site for site in (flow_site_from_trace_label(trace.label) for trace in dto.traces) if site is not None
    )

    results: list[DopplerFlowResult] = []
    for site in FLOW_SITES:
        if site not in measured_sites:
            continue
        site_peaks = [peak for peak in dto.peaks if flow_site_from_peak_label(peak.label) == site]
        av_clip = av_peak_clip(dto.peaks, dto.traces) if site == "AV" else None
        site_dto = dto
        if av_clip is not None:
            site_peaks = [peak for peak in site_peaks if peak.sop_instance_uid == av_clip]
            site_dto = DopplerMeasurementDTO(
                tuple(site_peaks), (), tuple(trace for trace in dto.traces if trace.sop_instance_uid == av_clip)
            )
        vmax_stats = repeat_statistics(
            [abs(float(peak.velocity_cm_s)) for peak in site_peaks],
            [peak.accepted for peak in site_peaks],
        )
        vmax_cm_s = vmax_stats.mean
        if vmax_cm_s is None:
            trace_peaks = [max(abs(point[1]) for point in trace.points) for trace in _matching_traces(site_dto, site)]
            trace_flags = [trace.accepted for trace in _matching_traces(site_dto, site)]
            vmax_stats = repeat_statistics(trace_peaks, trace_flags)
            vmax_cm_s = vmax_stats.mean
        vti_stats = _vti_statistics(site_dto, site)
        vti_cm = vti_stats.mean
        vmean_cm_s = _find_mean_velocity_from_trace(site_dto, site)
        pgmax = pressure_gradient_mmhg(vmax_cm_s) if vmax_cm_s is not None else None
        pgmean = _find_mean_pressure_gradient_from_trace(site_dto, site)
        if site == "AV":
            lvot_vmax = mean_of_last(
                abs(p.velocity_cm_s) for p in dto.peaks if p.accepted and flow_site_from_peak_label(p.label) == "LVOT"
            )
            if lvot_vmax is None:
                lvot_vmax = _find_peak_velocity_from_trace(dto, "LVOT")
            if lvot_vmax is not None and (lvot_vmax > 150.0 or (vmax_cm_s is not None and vmax_cm_s < 300.0)):
                # Independent spectral acquisitions do not establish paired velocities.
                pgmax = None
            if lvot_vmax is not None and lvot_vmax > 150.0:
                pgmean = None
        results.append(
            DopplerFlowResult(
                site=site,
                vmax_cm_s=vmax_cm_s,
                pgmax_mmhg=pgmax,
                vti_cm=vti_cm,
                vmean_cm_s=vmean_cm_s,
                pgmean_mmhg=pgmean,
                vmax_repeats=len(site_peaks),
                vti_repeats=_find_vti_repeats(site_dto, site),
                vmax_stats=vmax_stats,
                vti_stats=vti_stats,
                mode=_site_mode(site_dto, site),
            )
        )
    return tuple(results)


def _ratio(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator


def compute(dto: DopplerMeasurementDTO) -> DopplerResults:
    """Derive clinical Doppler metrics from raw markers."""

    e_cm_s = _find_peak_velocity(dto, "e")
    a_cm_s = _find_peak_velocity(dto, "a")
    e_prime_sept_cm_s = _find_peak_velocity(dto, "e_prime_sept", "e_sept", "esept")
    e_prime_lat_cm_s = _find_peak_velocity(dto, "e_prime_lat", "e_lat", "elat")
    a_prime_sept_cm_s = _find_peak_velocity(dto, "a_prime_sept", "a_prime", "a_sept", "aprime_sept", "a_prime_sept")
    a_prime_lat_cm_s = _find_peak_velocity(dto, "a_prime_lat", "a_lat", "aprime_lat", "a_prime_lat")
    a_prime_values = [v for v in (a_prime_sept_cm_s, a_prime_lat_cm_s) if v is not None]
    a_prime_avg = sum(a_prime_values) / len(a_prime_values) if len(a_prime_values) == 2 else None

    e_a_ratio = _ratio(e_cm_s, a_cm_s)

    e_prime_values = [value for value in (e_prime_sept_cm_s, e_prime_lat_cm_s) if value is not None]
    e_prime_avg_cm_s = sum(e_prime_values) / len(e_prime_values) if len(e_prime_values) == 2 else None
    e_over_e_prime = _ratio(e_cm_s, e_prime_avg_cm_s)
    e_over_e_prime_sept = _ratio(e_cm_s, e_prime_sept_cm_s)
    e_over_e_prime_lat = _ratio(e_cm_s, e_prime_lat_cm_s)

    e_prime_over_a_prime = _ratio(e_prime_avg_cm_s, a_prime_avg)

    s_prime_sept_cm_s = _find_peak_velocity(dto, "s_prime_sept", "s_sept", "ssept")
    s_prime_lat_cm_s = _find_peak_velocity(dto, "s_prime_lat", "s_lat", "slat")
    s_prime_rv_cm_s = _find_peak_velocity(dto, "s_prime_rv", "s_prime_rv", "rv_s_prime")

    dt_ms = _find_interval_duration_ms(dto, "dt")
    ivrt_ms = _find_interval_duration_ms(dto, "ivrt")
    at_ms = _find_interval_duration_ms(dto, "at")
    et_ms = _find_interval_duration_ms(dto, "et")
    mv_pht_ms = _find_interval_duration_ms(dto, "MV PHT")
    if mv_pht_ms is None:
        mv_pht_ms = _find_interval_duration_ms(dto, "PHT")
    tv_pht_ms = _find_interval_duration_ms(dto, "TV PHT")
    ar_pht_ms = _find_interval_duration_ms(dto, "AR PHT")
    pr_pht_ms = _find_interval_duration_ms(dto, "PR PHT")
    av_at_ms = _find_interval_duration_ms(dto, "AV AT")
    av_et_ms = _find_interval_duration_ms(dto, "AV ET")
    rvot_at_ms = _find_interval_duration_ms(dto, "RVOT AT")
    mr_dpdt_ms = _find_interval_duration_ms(dto, "MR dP/dt")
    tr_dpdt_ms = _find_interval_duration_ms(dto, "TR dP/dt")

    flow_results = _compute_flow_results(dto)
    vti_cm = _find_vti_cm(dto)
    vpeak_cm_s = _find_peak_velocity(dto, "vmax", "v_peak", "vmax")
    av_flow = next((flow for flow in flow_results if flow.site == "AV"), None)
    if vpeak_cm_s is None and av_flow is not None:
        vpeak_cm_s = av_flow.vmax_cm_s
    if vpeak_cm_s is None:
        vpeak_cm_s = _find_peak_velocity_from_trace(dto)
    tr_vmax_cm_s = _find_peak_velocity(dto, "tr_vmax", "trvmax", "tr")
    tr_flow = next((flow for flow in flow_results if flow.site == "TR"), None)
    if tr_vmax_cm_s is None and tr_flow is not None:
        tr_vmax_cm_s = tr_flow.vmax_cm_s

    vmean_cm_s = _find_mean_velocity_from_trace(dto)

    pgpeak_mmhg = pressure_gradient_mmhg(vpeak_cm_s) if vpeak_cm_s is not None else None
    if av_flow is not None:
        pgpeak_mmhg = av_flow.pgmax_mmhg
    pgmean_mmhg = _find_mean_pressure_gradient_from_trace(dto)

    return DopplerResults(
        ar_reversal_edv_cm_s=mean_of_last(abs(p.velocity_cm_s) for p in reversal_markers(dto.peaks, "AR Reversal EDV")),
        mr_pv_s_reversal_cm_s=mean_of_last(
            abs(p.velocity_cm_s) for p in reversal_markers(dto.peaks, "MR PV S Reversal")
        ),
        tr_hv_s_reversal_cm_s=mean_of_last(
            abs(p.velocity_cm_s) for p in reversal_markers(dto.peaks, "TR HV S Reversal")
        ),
        pr_pa_d_reversal_cm_s=mean_of_last(
            abs(p.velocity_cm_s) for p in reversal_markers(dto.peaks, "PR PA D Reversal")
        ),
        e_cm_s=e_cm_s,
        a_cm_s=a_cm_s,
        e_a_ratio=e_a_ratio,
        dt_ms=dt_ms,
        ivrt_ms=ivrt_ms,
        at_ms=at_ms,
        et_ms=et_ms,
        e_prime_sept_cm_s=e_prime_sept_cm_s,
        e_prime_lat_cm_s=e_prime_lat_cm_s,
        e_prime_avg_cm_s=e_prime_avg_cm_s,
        e_over_e_prime=e_over_e_prime,
        e_over_e_prime_sept=e_over_e_prime_sept,
        e_over_e_prime_lat=e_over_e_prime_lat,
        e_prime_over_a_prime=e_prime_over_a_prime,
        a_prime_sept_cm_s=a_prime_sept_cm_s,
        a_prime_lat_cm_s=a_prime_lat_cm_s,
        s_prime_sept_cm_s=s_prime_sept_cm_s,
        s_prime_lat_cm_s=s_prime_lat_cm_s,
        s_prime_rv_cm_s=s_prime_rv_cm_s,
        tr_vmax_cm_s=tr_vmax_cm_s,
        vti_cm=vti_cm,
        vpeak_cm_s=vpeak_cm_s,
        vmean_cm_s=vmean_cm_s,
        pgpeak_mmhg=pgpeak_mmhg,
        pgmean_mmhg=pgmean_mmhg,
        flow_results=flow_results,
        mv_pht_ms=mv_pht_ms,
        tv_pht_ms=tv_pht_ms,
        ar_pht_ms=ar_pht_ms,
        pr_pht_ms=pr_pht_ms,
        av_at_ms=av_at_ms,
        av_et_ms=av_et_ms,
        rvot_at_ms=rvot_at_ms,
        mr_dpdt_ms=mr_dpdt_ms,
        tr_dpdt_ms=tr_dpdt_ms,
        heart_rate_bpm=_find_heart_rate_bpm(dto),
        # Provenance only: the report names the individual measurements behind
        # each aggregate (issue 555).  Outside ``DopplerResults`` equality.
        peaks=dto.peaks,
        intervals=tuple(marker for marker in dto.intervals if interval_value_ms(marker) is not None),
        traces=dto.traces,
    )
