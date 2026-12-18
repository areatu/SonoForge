"""Unit tests for Doppler metric calculations."""

from __future__ import annotations

import numpy as np
import pytest

from echo_personal_tool.domain.calculations.doppler_metrics import compute
from echo_personal_tool.domain.models.doppler import (
    DopplerIntervalMarker,
    DopplerMeasurementDTO,
    DopplerPeakMarker,
    DopplerTrace,
)


def test_compute_full_diastolic_scenario() -> None:
    dto = DopplerMeasurementDTO(
        peaks=(
            DopplerPeakMarker(label="E", time_ms=100.0, velocity_cm_s=90.0),
            DopplerPeakMarker(label="A", time_ms=220.0, velocity_cm_s=45.0),
            DopplerPeakMarker(label="e_sept", time_ms=150.0, velocity_cm_s=10.0),
            DopplerPeakMarker(label="e_lat", time_ms=155.0, velocity_cm_s=14.0),
        ),
        intervals=(
            DopplerIntervalMarker(label="DT", start_time_ms=80.0, end_time_ms=180.0),
            DopplerIntervalMarker(label="IVRT", start_time_ms=40.0, end_time_ms=110.0),
        ),
        traces=(),
    )

    result = compute(dto)

    assert result.e_cm_s == 90.0
    assert result.a_cm_s == 45.0
    assert result.e_a_ratio == 2.0
    assert result.dt_ms == 100.0
    assert result.ivrt_ms == 70.0
    assert result.e_prime_sept_cm_s == 10.0
    assert result.e_prime_lat_cm_s == 14.0
    assert result.e_prime_avg_cm_s == 12.0
    assert result.e_over_e_prime == 7.5
    assert result.vti_cm is None
    assert result.vpeak_cm_s is None
    assert result.vmean_cm_s is None
    assert result.pgpeak_mmhg is None
    assert result.pgmean_mmhg is None


def test_compute_cw_scenario() -> None:
    dto = DopplerMeasurementDTO(
        peaks=(DopplerPeakMarker(label="vmax", time_ms=0.0, velocity_cm_s=300.0),),
        intervals=(
            DopplerIntervalMarker(label="AT", start_time_ms=200.0, end_time_ms=500.0),
            DopplerIntervalMarker(label="ET", start_time_ms=200.0, end_time_ms=500.0),
        ),
        traces=(
            DopplerTrace(
                label="vti",
                points=((0.0, 0.0), (100.0, 200.0), (200.0, 0.0)),
            ),
        ),
    )

    result = compute(dto)

    expected_vti = float(np.trapezoid([0.0, 200.0, 0.0], [0.0, 100.0, 200.0])) / 1000.0

    assert result.vpeak_cm_s == 300.0
    assert result.vti_cm == expected_vti
    assert result.pgpeak_mmhg == 36.0
    assert result.at_ms == 300.0
    assert result.et_ms == 300.0
    assert result.vmean_cm_s == expected_vti / 0.2
    assert result.pgmean_mmhg == pytest.approx(4.0 * (200.0 / 100.0) ** 2 / 3.0)


def test_compute_vti_averaged_across_multiple_traces() -> None:
    dto = DopplerMeasurementDTO(
        peaks=(),
        intervals=(),
        traces=(
            DopplerTrace(label="vti", points=((0.0, 0.0), (100.0, 200.0), (200.0, 0.0))),
            DopplerTrace(label="vti", points=((300.0, 0.0), (400.0, 100.0), (500.0, 0.0))),
        ),
    )

    result = compute(dto)

    vti1 = float(np.trapezoid([0.0, 200.0, 0.0], [0.0, 100.0, 200.0])) / 1000.0
    vti2 = float(np.trapezoid([0.0, 100.0, 0.0], [300.0, 400.0, 500.0])) / 1000.0
    assert result.vti_cm == pytest.approx((vti1 + vti2) / 2.0)


@pytest.mark.parametrize(
    ("trace_label",),
    [
        ("VTI MV",),
        ("VTI MR",),
        ("VTI AV",),
        ("VTI AR",),
        ("VTI TR",),
        ("VTI PR",),
    ],
)
def test_compute_vti_recognizes_valve_specific_labels(trace_label: str) -> None:
    """VTI must be computed for the valve-specific trace labels used by the UI."""
    dto = DopplerMeasurementDTO(
        peaks=(),
        intervals=(),
        traces=(DopplerTrace(label=trace_label, points=((0.0, 0.0), (100.0, 200.0), (200.0, 0.0))),),
    )

    result = compute(dto)

    expected_vti = float(np.trapezoid([0.0, 200.0, 0.0], [0.0, 100.0, 200.0])) / 1000.0
    assert result.vti_cm == pytest.approx(expected_vti)


def test_compute_vti_units_are_cm_for_ms_times() -> None:
    """VTI must be in cm even though trace timestamps are in ms.

    A triangular envelope with base 200 ms and peak 200 cm/s has a true
    VTI of 0.5 * 0.2 s * 200 cm/s = 20 cm. The raw trapezoidal integral
    over ms timestamps is 1000x larger, so the implementation must divide
    by 1000.
    """
    dto = DopplerMeasurementDTO(
        peaks=(),
        intervals=(),
        traces=(DopplerTrace(label="vti", points=((0.0, 0.0), (100.0, 200.0), (200.0, 0.0))),),
    )

    result = compute(dto)

    assert result.vti_cm == pytest.approx(20.0)


def test_compute_vti_ignores_non_vti_trace_labels() -> None:
    dto = DopplerMeasurementDTO(
        peaks=(),
        intervals=(),
        traces=(DopplerTrace(label="PeakEnvelope", points=((0.0, 0.0), (100.0, 200.0), (200.0, 0.0))),),
    )

    result = compute(dto)

    assert result.vti_cm is None


def test_compute_empty_dto_returns_all_none() -> None:
    result = compute(DopplerMeasurementDTO(peaks=(), intervals=(), traces=()))

    assert result.e_cm_s is None
    assert result.a_cm_s is None
    assert result.e_a_ratio is None
    assert result.dt_ms is None
    assert result.ivrt_ms is None
    assert result.at_ms is None
    assert result.e_prime_sept_cm_s is None
    assert result.e_prime_lat_cm_s is None
    assert result.e_prime_avg_cm_s is None
    assert result.e_over_e_prime is None
    assert result.vti_cm is None
    assert result.vpeak_cm_s is None
    assert result.vmean_cm_s is None
    assert result.pgpeak_mmhg is None
    assert result.pgmean_mmhg is None
    assert result.s_prime_sept_cm_s is None
    assert result.s_prime_lat_cm_s is None
    assert result.s_prime_rv_cm_s is None


def test_compute_s_prime_rv_from_peak_marker() -> None:
    """s' RV (ПЖ) is read from the s_prime_rv peak marker."""
    dto = DopplerMeasurementDTO(
        peaks=(DopplerPeakMarker(label="s_prime_rv", time_ms=50.0, velocity_cm_s=12.0),),
        intervals=(),
        traces=(),
    )

    result = compute(dto)

    assert result.s_prime_rv_cm_s == 12.0


def test_compute_s_prime_sept_and_lat_from_peak_markers() -> None:
    """s' septal and s' lateral are read from s_sept / s_lat peak markers."""
    dto = DopplerMeasurementDTO(
        peaks=(
            DopplerPeakMarker(label="s_sept", time_ms=40.0, velocity_cm_s=8.0),
            DopplerPeakMarker(label="s_lat", time_ms=45.0, velocity_cm_s=11.0),
        ),
        intervals=(),
        traces=(),
    )

    result = compute(dto)

    assert result.s_prime_sept_cm_s == 8.0
    assert result.s_prime_lat_cm_s == 11.0


def test_compute_vpeak_from_trace_when_no_marker() -> None:
    """Vpeak falls back to max(|v|) across VTI traces when no Vmax marker is placed."""
    trace = DopplerTrace(
        label="VTI AV",
        points=((0.0, 50.0), (100.0, 120.0), (200.0, 80.0), (300.0, 30.0)),
    )
    dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=(trace,))
    result = compute(dto)

    assert result.vpeak_cm_s == 120.0
    assert result.pgpeak_mmhg == pytest.approx(4.0 * (120.0 / 100.0) ** 2)


def test_compute_vpeak_uses_marker_over_trace() -> None:
    """Explicit Vmax marker takes priority over trace-derived Vpeak."""
    trace = DopplerTrace(
        label="VTI AV",
        points=((0.0, 50.0), (100.0, 120.0), (200.0, 80.0), (300.0, 30.0)),
    )
    peak = DopplerPeakMarker(label="Vmax", time_ms=100.0, velocity_cm_s=150.0)
    dto = DopplerMeasurementDTO(peaks=(peak,), intervals=(), traces=(trace,))
    result = compute(dto)

    assert result.vpeak_cm_s == 150.0
    assert result.pgpeak_mmhg == pytest.approx(4.0 * (150.0 / 100.0) ** 2)


def test_compute_vpeak_from_trace_negative_velocities() -> None:
    """For regurgitation traces Vpeak uses max(|v|) so negative flow is reported correctly."""
    trace = DopplerTrace(
        label="VTI AR",
        points=((0.0, -30.0), (100.0, -150.0), (200.0, -40.0)),
    )
    dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=(trace,))
    result = compute(dto)

    assert result.vpeak_cm_s == 150.0


def test_compute_vmean_from_trace_duration_when_no_et() -> None:
    """Vmean falls back to VTI / trace duration when no ET interval marker is present."""
    trace = DopplerTrace(
        label="vti",
        points=((0.0, 0.0), (100.0, 200.0), (200.0, 0.0)),
    )
    dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=(trace,))
    result = compute(dto)

    expected_vti = float(np.trapezoid([0.0, 200.0, 0.0], [0.0, 100.0, 200.0])) / 1000.0
    expected_vmean = expected_vti / 0.2
    assert result.vmean_cm_s == pytest.approx(expected_vmean)
    assert result.pgmean_mmhg == pytest.approx(4.0 * (200.0 / 100.0) ** 2 / 3.0)


def test_compute_vmean_uses_trace_duration_not_independent_et() -> None:
    """An independent ET is not evidence of the traced beat duration."""
    trace = DopplerTrace(
        label="vti",
        points=((0.0, 0.0), (100.0, 200.0), (200.0, 0.0)),
    )
    et = DopplerIntervalMarker(label="ET", start_time_ms=0.0, end_time_ms=300.0)
    dto = DopplerMeasurementDTO(peaks=(), intervals=(et,), traces=(trace,))
    result = compute(dto)

    expected_vti = float(np.trapezoid([0.0, 200.0, 0.0], [0.0, 100.0, 200.0])) / 1000.0
    expected_vmean = expected_vti / 0.2
    assert result.vmean_cm_s == pytest.approx(expected_vmean)


def test_compute_pgmean_integrates_instantaneous_gradient_not_vmean_sq() -> None:
    """PGmean is the time-average of 4·v(t)², not 4·Vmean² (Bernoulli is nonlinear).

    A symmetric triangular envelope with peak 200 cm/s has mean v² = peak²/3,
    so PGmean = 4 × (2 m/s)² / 3 = 16/3 mmHg, higher than 4·(VTI/ET)².
    """
    trace = DopplerTrace(label="vti", points=((0.0, 0.0), (100.0, 200.0), (200.0, 0.0)))
    dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=(trace,))
    result = compute(dto)

    assert result.pgmean_mmhg == pytest.approx(16.0 / 3.0)


def test_compute_pgmean_ignores_overlapping_et_from_another_clip() -> None:
    """Even ET bounds wholly inside a trace do not identify its beat."""
    trace = DopplerTrace(
        label="vti",
        sop_instance_uid="1.2.3",
        frame_index=1,
        points=((0.0, 0.0), (100.0, 0.0), (200.0, 200.0), (300.0, 0.0), (400.0, 0.0)),
    )
    et = DopplerIntervalMarker(
        label="ET", start_time_ms=100.0, end_time_ms=300.0, sop_instance_uid="1.2.4", frame_index=1
    )
    dto = DopplerMeasurementDTO(peaks=(), intervals=(et,), traces=(trace,))
    result = compute(dto)

    assert result.vmean_cm_s == pytest.approx(50.0)
    assert result.pgmean_mmhg == pytest.approx(8.0 / 3.0)


def test_compute_pgmean_falls_back_to_full_trace_when_et_not_covered() -> None:
    """ET that lies outside the trace span does not restrict the gradient average."""
    trace = DopplerTrace(label="vti", points=((0.0, 0.0), (100.0, 200.0), (200.0, 0.0)))
    et = DopplerIntervalMarker(label="ET", start_time_ms=400.0, end_time_ms=600.0)
    dto = DopplerMeasurementDTO(peaks=(), intervals=(et,), traces=(trace,))
    result = compute(dto)

    assert result.vmean_cm_s == pytest.approx(20.0 / 0.2)
    assert result.pgmean_mmhg == pytest.approx(16.0 / 3.0)


def test_compute_pgmean_from_negative_regurgitation_trace() -> None:
    """v² makes the instantaneous gradient positive for regurgitation traces."""
    trace = DopplerTrace(label="VTI TR", points=((0.0, 0.0), (100.0, -400.0), (200.0, 0.0)))
    dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=(trace,))
    result = compute(dto)

    expected_vti = float(np.trapezoid([0.0, -400.0, 0.0], [0.0, 100.0, 200.0])) / 1000.0
    assert result.vmean_cm_s == pytest.approx(abs(expected_vti) / 0.2)
    assert result.pgmean_mmhg == pytest.approx(4.0 * (400.0 / 100.0) ** 2 / 3.0)


def test_compute_vmean_none_when_trace_has_insufficient_points() -> None:
    """Vmean from trace requires at least 2 points to compute duration."""
    trace = DopplerTrace(label="vti", points=((0.0, 100.0),))
    dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=(trace,))
    result = compute(dto)

    assert result.vmean_cm_s is None
    assert result.pgmean_mmhg is None


def test_compute_vpeak_none_when_traces_are_empty() -> None:
    """Vpeak is None when there are no traces and no markers."""
    dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=())
    result = compute(dto)

    assert result.vpeak_cm_s is None
    assert result.pgpeak_mmhg is None


def test_compute_vmean_none_when_vti_is_zero() -> None:
    """Vmean is None when VTI is zero or negative."""
    trace = DopplerTrace(label="vti", points=((0.0, 0.0), (200.0, 0.0)))
    dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=(trace,))
    result = compute(dto)

    assert result.vmean_cm_s is None
    assert result.pgmean_mmhg is None


def test_compute_trace_label_case_insensitive_for_vpeak() -> None:
    """Vpeak from trace matches labels case-insensitively."""
    trace = DopplerTrace(label="vti mv", points=((0.0, 0.0), (100.0, 140.0), (200.0, 0.0)))
    dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=(trace,))
    result = compute(dto)

    assert result.vpeak_cm_s == 140.0


def test_compute_trace_label_valve_prefix_ignored_for_vpeak() -> None:
    """Vpeak from trace works with valve-specific VTI labels."""
    for label in ("VTI MV", "VTI MR", "VTI AV", "VTI AR", "VTI TR", "VTI PR"):
        trace = DopplerTrace(
            label=label,
            points=((0.0, 0.0), (100.0, 160.0), (200.0, 0.0)),
        )
        dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=(trace,))
        result = compute(dto)
        assert result.vpeak_cm_s == 160.0, f"Failed for {label}"


def test_compute_bernoulli_reference_values() -> None:
    """Reference pairs from the Э2 acceptance list: PGmax = 4·v² (v in m/s)."""
    for velocity_cm_s, expected_mmhg in ((280.0, 31.36), (400.0, 64.0)):
        dto = DopplerMeasurementDTO(
            peaks=(DopplerPeakMarker(label="AV Vmax", time_ms=10.0, velocity_cm_s=velocity_cm_s),),
            intervals=(),
            traces=(),
        )
        result = compute(dto)
        assert result.flow("AV").vmax_cm_s == velocity_cm_s
        assert result.flow("AV").pgmax_mmhg == pytest.approx(expected_mmhg)
        assert round(result.flow("AV").pgmax_mmhg) == (31 if velocity_cm_s == 280.0 else 64)


def test_compute_interval_repeats_average_last_three() -> None:
    """DT repeats (three cycles of atrial fibrillation) average like peaks."""
    intervals = tuple(
        DopplerIntervalMarker(label="DT", start_time_ms=0.0, end_time_ms=float(duration), measurement_id=f"i{index}")
        for index, duration in enumerate((200.0, 240.0, 280.0, 320.0))
    )
    dto = DopplerMeasurementDTO(peaks=(), intervals=intervals, traces=())

    result = compute(dto)

    assert result.dt_ms == pytest.approx((240.0 + 280.0 + 320.0) / 3.0)


def test_compute_peak_velocity_from_repeat_traces_averages_trace_peaks() -> None:
    traces = tuple(
        DopplerTrace(
            label="TR VTI",
            points=((offset, 0.0), (offset + 100.0, peak), (offset + 200.0, 0.0)),
            measurement_id=f"t{offset}",
        )
        for offset, peak in ((0.0, 200.0), (300.0, 260.0), (600.0, 300.0))
    )
    dto = DopplerMeasurementDTO(peaks=(), intervals=(), traces=traces)

    result = compute(dto)

    assert result.flow("TR").vmax_cm_s == pytest.approx((200.0 + 260.0 + 300.0) / 3.0)
    assert result.flow("TR").vmax_repeats == 0  # the value came from traces, not markers


@pytest.mark.parametrize(
    ("start_ms", "end_ms", "expected_bpm"),
    [(100.0, 900.0, 75.0), (900.0, 100.0, 75.0), (2300.0, 3300.0, 60.0), (0.0, 500.0, 120.0)],
)
def test_compute_manual_doppler_heart_rate(start_ms, end_ms, expected_bpm) -> None:
    dto = DopplerMeasurementDTO((), (DopplerIntervalMarker("RR", start_ms, end_ms),), ())

    result = compute(dto)

    assert result.heart_rate_bpm == pytest.approx(expected_bpm)
    assert result.dt_ms is None  # cardiac-cycle intervals are not deceleration time
    assert result.e_cm_s is None  # velocity markers/calibration are not needed


@pytest.mark.parametrize("duration_ms", [0.0, float("nan"), float("inf"), -float("inf"), 5e-324])
def test_compute_doppler_heart_rate_ignores_invalid_intervals(duration_ms) -> None:
    dto = DopplerMeasurementDTO((), (DopplerIntervalMarker("RR", 0.0, duration_ms),), ())

    assert compute(dto).heart_rate_bpm is None


def test_compute_doppler_heart_rate_requires_explicit_cycle_interval() -> None:
    dto = DopplerMeasurementDTO(
        (DopplerPeakMarker("E", 100.0, 80.0), DopplerPeakMarker("E", 900.0, 75.0)),
        (DopplerIntervalMarker("DT", 100.0, 900.0),),
        (),
    )

    assert compute(dto).heart_rate_bpm is None
    assert compute(DopplerMeasurementDTO((), (), ())).heart_rate_bpm is None


def test_compute_doppler_heart_rate_averages_latest_three_valid_rates() -> None:
    dto = DopplerMeasurementDTO(
        (),
        tuple(DopplerIntervalMarker("RR", 0.0, duration) for duration in (3000.0, 1000.0, 800.0, 600.0, 0.0)),
        (),
    )

    # Like other repeated parameters, average the measured rates (60, 75, 100),
    # not the reciprocal of the mean interval. Invalid repeats do not enter it.
    assert compute(dto).heart_rate_bpm == pytest.approx((60.0 + 75.0 + 100.0) / 3.0)


def test_single_annular_site_does_not_supply_average_e_over_e_prime():
    dto = DopplerMeasurementDTO((DopplerPeakMarker("E", 0, 100), DopplerPeakMarker("e_prime_sept", 0, 6)), (), ())
    result = compute(dto)
    assert result.e_over_e_prime_sept == pytest.approx(100 / 6)
    assert result.e_prime_avg_cm_s is None
    assert result.e_over_e_prime is None
    assert result.e_over_e_prime_lat is None


def test_av_windows_are_not_averaged_and_simplified_pgmax_is_withheld_at_high_proximal_speed():
    peaks = (
        DopplerPeakMarker("AV Vmax", 0, 420, sop_instance_uid="high"),
        DopplerPeakMarker("AV Vmax", 1, 400, sop_instance_uid="high"),
        DopplerPeakMarker("AV Vmax", 0, 330, sop_instance_uid="low"),
        DopplerPeakMarker("LVOT Vmax", 0, 180),
    )
    traces = (DopplerTrace("AV VTI", ((0, 0), (100, 330), (200, 0)), sop_instance_uid="low"),)
    result = compute(DopplerMeasurementDTO(peaks, (), traces))
    flow = result.flow("AV")
    assert flow.vmax_cm_s == 410
    assert flow.vmax_stats.n == 2
    assert flow.vti_cm is None  # A tracing from the other window must not supply the gradient or continuity AVA.
    assert flow.pgmax_mmhg is None
