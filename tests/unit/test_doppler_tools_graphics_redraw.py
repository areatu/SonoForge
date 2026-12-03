"""Unit tests for Doppler graphics builders and redraw helpers (seam 134)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from echo_personal_tool.domain.calculations.vessel_metrics import compute_vessel_metrics
from echo_personal_tool.domain.doppler_catalog import HEART_RATE_INTERVAL_LABEL
from echo_personal_tool.domain.models import (
    DopplerIntervalMarker,
    DopplerMeasurementDTO,
    DopplerPeakMarker,
    DopplerTrace,
)
from echo_personal_tool.domain.models.doppler_axis import DopplerAxisMapping
from echo_personal_tool.domain.models.doppler_roi import DopplerSpectrogramRoi
from echo_personal_tool.domain.services.cardiac_cycle_service import CardiacCycle
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    add_interval_marker,
    add_peak_marker,
    build_vessel_text,
    clear_vessel_cycle_graphics,
    peak_marker_caption,
    redraw_intervals,
    redraw_traces,
    redraw_vessel_cycle_graphics,
    redraw_vessel_graphics,
    refresh_calibration_graphics,
    refresh_peak_captions,
    refresh_peak_scatter,
)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _setup_qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


class _GraphicsHost:
    def __init__(self) -> None:
        self.added_items: list[object] = []
        self.removed_items: list[object] = []
        self._plot = MagicMock()
        self._plot.addItem = self.added_items.append
        self._plot.removeItem = self.removed_items.append
        self._axis_mapping = DopplerAxisMapping(
            time_origin_ms=0.0,
            time_span_ms=1000.0,
            velocity_min_cm_s=-100.0,
            velocity_max_cm_s=100.0,
            plot_width=1000.0,
            plot_height=200.0,
            velocity_span_cm_s=200.0,
            baseline_y_px=100.0,
            roi=DopplerSpectrogramRoi(x0=10, y0=20, width=980, height=160),
        )
        self._show_calibration_roi = False
        self._roi_item = MagicMock()
        self._baseline_item = MagicMock()
        self._peak_scatter = MagicMock()
        self._peak_label_items: list[object] = []
        self._interval_items: list[object] = []
        self._trace_items: list[object] = []
        self._peak_markers: list[DopplerPeakMarker] = []
        self._interval_markers: list[DopplerIntervalMarker] = []
        self._traces: list[DopplerTrace] = []
        self._interval_guide = MagicMock()
        self._interval_guide.baseline_y.return_value = 100.0
        self._doppler_mode = "PW"
        self._single_shot_peak = True
        self._single_shot_interval = True
        self._tool_mode = "peak"
        self._workflow = None
        self._active_interval_start: float | None = 200.0
        self.peak_label = "AV Vmax"
        self.interval_label = HEART_RATE_INTERVAL_LABEL
        self._vessel_points: object | None = None
        self._vessel_text_item: object | None = None
        self._vessel_psv_px: tuple[float, float] | None = (100.0, 20.0)
        self._vessel_edv_px: tuple[float, float] | None = (250.0, 80.0)
        self._vessel_cycle_band: object | None = None
        self._vessel_cycle_text: object | None = None
        self._vessel_cycles: tuple[CardiacCycle, ...] = (
            CardiacCycle(
                start_ms=0.0, end_ms=500.0, r_peak_ms=0.0, ed_ms=0.0, es_ms=180.0, confidence=1.0, source="ecg"
            ),
        )
        self._vessel_cycle_index = 0
        self._vessel_cycle_selection = True
        self.emitted_count = 0

    def _current_peak_label(self) -> str:
        return self.peak_label

    def _current_interval_label(self) -> str:
        return self.interval_label

    def _advance_peak_label(self) -> None:
        pass

    def _advance_interval_label(self) -> None:
        pass

    def _emit_markers_changed(self) -> None:
        self.emitted_count += 1

    def _complete_workflow_step(self) -> None:
        pass

    def _baseline_plot_y_px(self) -> float:
        return 100.0

    def _refresh_peak_scatter(self) -> None:
        refresh_peak_scatter(self)

    def _refresh_peak_captions(self) -> None:
        refresh_peak_captions(self)

    def _add_interval_item(self, marker: DopplerIntervalMarker) -> None:
        from echo_personal_tool.presentation.doppler_tools.graphics_redraw import add_interval_item

        add_interval_item(self, marker)

    def _redraw_intervals(self) -> None:
        redraw_intervals(self)

    def _clear_vessel_cycle_graphics(self) -> None:
        clear_vessel_cycle_graphics(self)

    def _redraw_vessel_cycle_graphics(self) -> None:
        redraw_vessel_cycle_graphics(self)

    def vessel_cycle_candidate(self) -> float | None:
        return 82.5

    def get_vessel_values(self) -> tuple[float, float] | None:
        return 80.0, 20.0

    def get_vessel_metrics(self):
        return compute_vessel_metrics(80.0, 20.0)


def test_peak_caption_and_calibration_graphics_visibility() -> None:
    caption = peak_marker_caption(DopplerPeakMarker(label="AV Vmax", time_ms=100.0, velocity_cm_s=200.0, mode="CW"))
    assert "PGmax" in caption

    host = _GraphicsHost()
    refresh_calibration_graphics(host)
    host._roi_item.setData.assert_called_with([], [])
    host._baseline_item.setData.assert_called_with([], [])

    host._show_calibration_roi = True
    refresh_calibration_graphics(host)
    assert len(host._roi_item.setData.call_args.args[0]) == 5
    assert host._baseline_item.setData.call_args.args == ([10, 990], [100.0, 100.0])


def test_add_peak_interval_and_redraw_traces() -> None:
    host = _GraphicsHost()
    add_peak_marker(host, 150.0, 120.0)
    assert len(host._peak_markers) == 1
    assert len(host._peak_label_items) == 1
    assert host._tool_mode == "none"

    host._tool_mode = "interval"
    add_interval_marker(host, 1000.0)
    # 1 bar + 2 ticks + 1 HR caption
    assert len(host._interval_items) == 4
    assert host._active_interval_start is None
    assert host._tool_mode == "none"

    host._traces = [
        DopplerTrace(label="VTI", points=((0.0, 0.0), (100.0, 50.0), (200.0, 0.0)), accepted=True),
        DopplerTrace(label="VTI", points=((300.0, 0.0), (400.0, 40.0), (500.0, 0.0)), accepted=False),
    ]
    redraw_traces(host)
    assert len(host._trace_items) == 2


def test_redraw_vessel_and_cycle_band_graphics() -> None:
    host = _GraphicsHost()
    redraw_vessel_graphics(host)
    assert host._vessel_points is not None
    assert host._vessel_text_item is not None
    assert host._vessel_cycle_band is not None
    assert host._vessel_cycle_text is not None

    invalid_metrics = compute_vessel_metrics(20.0, 80.0)
    invalid_text = build_vessel_text(20.0, 80.0, invalid_metrics)
    assert invalid_text.zValue() == 30
    assert isinstance(DopplerMeasurementDTO(peaks=(), intervals=(), traces=()), DopplerMeasurementDTO)
