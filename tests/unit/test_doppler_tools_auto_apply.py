"""Unit tests for auto-envelope, Auto VTI trace, and multi-beat vessel averaging (seam 131)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from echo_personal_tool.domain.models import DopplerMeasurementDTO, DopplerTrace
from echo_personal_tool.domain.models.doppler_axis import DopplerAxisMapping
from echo_personal_tool.domain.models.doppler_roi import DopplerSpectrogramRoi
from echo_personal_tool.domain.services.cardiac_cycle_service import CardiacCycle
from echo_personal_tool.presentation.doppler_tools.auto_apply import (
    apply_auto_trace,
    apply_auto_vti_trace,
    apply_averaged_vessel,
    clear_auto_envelope,
    derive_psv_edv_indices,
    show_auto_peak_guide,
)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _setup_qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


class _AutoApplyHost:
    def __init__(self, mapping: DopplerAxisMapping | None = None) -> None:
        self.added_items: list[object] = []
        self.removed_items: list[object] = []
        self._plot = MagicMock()
        self._plot.addItem = self.added_items.append
        self._plot.removeItem = self.removed_items.append
        self._axis_mapping = mapping or DopplerAxisMapping(
            time_origin_ms=0.0,
            time_span_ms=1000.0,
            velocity_min_cm_s=-100.0,
            velocity_max_cm_s=100.0,
            plot_width=1000.0,
            plot_height=200.0,
            velocity_span_cm_s=200.0,
            baseline_y_px=100.0,
            roi=DopplerSpectrogramRoi(x0=0, y0=0, width=1000, height=200),
        )
        self._auto_envelope_item: object | None = None
        self._auto_peak_guide_item: object | None = None
        self._vessel_mode = "none"
        self._vessel_psv_px: tuple[float, float] | None = None
        self._vessel_edv_px: tuple[float, float] | None = None
        self._vessel_cycle_source: str | None = None
        self._vessel_averaged_cycles = 1
        self._vessel_cycles: tuple[CardiacCycle, ...] = ()
        self._vessel_cycle_psv_candidates: tuple[tuple[float, float], ...] = ()
        self._vessel_cycle_index = 0
        self._vessel_cycle_selection = False
        self._tool_mode = "autovti_region"
        self.below_baseline = False
        self.reset_calls = 0
        self.redraw_vessel_calls = 0
        self.redraw_cycle_calls = 0
        self.appended_traces: list[DopplerTrace] = []
        self.emitted_dtos: list[DopplerMeasurementDTO] = []
        self.markers_changed = MagicMock()
        self.markers_changed.emit = self.emitted_dtos.append

    def _reset_vessel_cycle_selection(self) -> None:
        self.reset_calls += 1

    def _clear_auto_envelope(self) -> None:
        clear_auto_envelope(self)

    def _baseline_plot_y_px(self) -> float:
        return 100.0

    def _envelope_below_baseline(self, _envelope: tuple[tuple[float, float], ...]) -> bool:
        return self.below_baseline

    def _redraw_vessel_graphics(self) -> None:
        self.redraw_vessel_calls += 1

    def _redraw_vessel_cycle_graphics(self) -> None:
        self.redraw_cycle_calls += 1

    def _append_trace(self, trace: DopplerTrace) -> None:
        self.appended_traces.append(trace)

    def _show_auto_peak_guide(self, envelope: tuple[tuple[float, float], ...]) -> None:
        show_auto_peak_guide(self, envelope)

    def _build_measurement_dto(self) -> DopplerMeasurementDTO:
        return DopplerMeasurementDTO(peaks=(), intervals=(), traces=tuple(self.appended_traces))


def test_derive_psv_edv_indices_handles_above_and_below_baseline() -> None:
    above = ((0.0, 95.0), (100.0, 20.0), (200.0, 40.0), (300.0, 60.0), (400.0, 80.0), (500.0, 75.0))
    psv_idx, edv_idx = derive_psv_edv_indices(above, below_baseline=False)
    assert psv_idx == 1
    assert edv_idx == 4

    below = ((0.0, 105.0), (100.0, 180.0), (200.0, 160.0), (300.0, 140.0), (400.0, 120.0), (500.0, 125.0))
    psv_neg, edv_neg = derive_psv_edv_indices(below, below_baseline=True)
    assert psv_neg == 1
    assert edv_neg == 4


def test_apply_auto_trace_sets_image_source_and_cleans_broken_prior_items() -> None:
    host = _AutoApplyHost()
    host._auto_envelope_item = "stale_env"
    host._auto_peak_guide_item = "stale_guide"
    host._plot.removeItem = MagicMock(side_effect=RuntimeError("scene gone"))

    assert apply_auto_trace(host, ((10.0, 50.0),)) is None
    assert host._auto_envelope_item is None
    assert host._auto_peak_guide_item is None

    host._plot.removeItem = host.removed_items.append
    envelope = ((0.0, 90.0), (100.0, 20.0), (200.0, 45.0), (300.0, 70.0), (400.0, 80.0), (500.0, 72.0))
    result = apply_auto_trace(host, envelope)
    assert result == pytest.approx((80.0, 20.0))
    assert host._vessel_cycle_source == "image"
    assert host._vessel_mode == "done"
    assert host.redraw_vessel_calls == 1


def test_apply_auto_vti_trace_clips_to_time_range_and_draws_valve_peak_guide() -> None:
    host = _AutoApplyHost()
    envelope = (
        (50.0, 100.0),
        (150.0, 95.0),
        (250.0, 40.0),
        (350.0, 60.0),
        (450.0, 98.0),
        (700.0, 30.0),
    )
    assert not apply_auto_vti_trace(host, envelope, time_range_ms=(800.0, 900.0))

    committed = apply_auto_vti_trace(
        host,
        envelope,
        trace_label="VTI AV",
        time_range_ms=(100.0, 500.0),
    )
    assert committed is True
    assert len(host.appended_traces) == 1
    assert host.appended_traces[0].label == "VTI AV"
    assert host._auto_peak_guide_item is not None
    assert host._tool_mode == "none"
    assert len(host.emitted_dtos) == 1


def test_apply_averaged_vessel_computes_median_and_activates_cycle_selection() -> None:
    host = _AutoApplyHost()
    envelope = (
        (50.0, 90.0),
        (100.0, 20.0),  # beat 1 PSV = 80 cm/s
        (200.0, 60.0),
        (280.0, 80.0),  # beat 1 EDV = 20 cm/s
        (350.0, 90.0),
        (400.0, 10.0),  # beat 2 PSV = 90 cm/s (outlier)
        (500.0, 55.0),
        (580.0, 70.0),  # beat 2 EDV = 30 cm/s
        (650.0, 90.0),
        (700.0, 30.0),  # beat 3 PSV = 70 cm/s
        (800.0, 65.0),
        (880.0, 85.0),  # beat 3 EDV = 15 cm/s
    )
    cycles = (
        CardiacCycle(start_ms=0.0, end_ms=300.0, r_peak_ms=0.0, ed_ms=0.0, es_ms=120.0, confidence=1.0, source="ecg"),
        CardiacCycle(
            start_ms=300.0, end_ms=600.0, r_peak_ms=300.0, ed_ms=300.0, es_ms=420.0, confidence=1.0, source="ecg"
        ),
        CardiacCycle(
            start_ms=600.0, end_ms=900.0, r_peak_ms=600.0, ed_ms=600.0, es_ms=720.0, confidence=1.0, source="ecg"
        ),
    )
    averaged = apply_averaged_vessel(host, envelope, cycles=cycles, max_beats=3)
    assert averaged is not None
    psv_med, edv_med = averaged
    assert psv_med == pytest.approx(80.0)
    assert edv_med == pytest.approx(20.0)
    assert host._vessel_averaged_cycles == 3
    assert host._vessel_cycle_selection is True
    assert host._vessel_cycle_source == "ecg"
    assert host.redraw_vessel_calls == 1
    assert host.redraw_cycle_calls == 1
