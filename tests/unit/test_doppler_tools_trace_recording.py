"""Unit tests for manual trace strokes, relabeling, and post-measurement marker recording (seam 133)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from echo_personal_tool.domain.models import (
    DopplerIntervalMarker,
    DopplerMeasurementDTO,
    DopplerPeakMarker,
    DopplerTrace,
)
from echo_personal_tool.domain.models.doppler_axis import DopplerAxisMapping
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    append_trace,
    begin_trace_stroke,
    close_trace_at,
    end_trace_stroke,
    extend_trace_sample,
    extend_trace_stroke,
    finish_trace,
    record_labeled_interval,
    record_labeled_peak,
    relabel_last_trace,
    start_trace_from_plot_points,
)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _setup_qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


class _TraceHost:
    def __init__(self) -> None:
        self.added_items: list[object] = []
        self._plot = MagicMock()
        self._plot.addItem = self.added_items.append
        self._axis_mapping = DopplerAxisMapping(
            time_origin_ms=0.0,
            time_span_ms=1000.0,
            velocity_min_cm_s=-100.0,
            velocity_max_cm_s=100.0,
            plot_width=1000.0,
            plot_height=200.0,
            velocity_span_cm_s=200.0,
            baseline_y_px=100.0,
        )
        self._tool_mode = "trace"
        self._doppler_mode = "CW"
        self._trace_label = "VTI"
        self._active_partial_points: list[tuple[float, float]] = []
        self._trace_stroke_active = False
        self._trace_suppress_click = False
        self._trace_last_plot_xy: tuple[float, float] | None = None
        self._traces: list[DopplerTrace] = []
        self._trace_items: list[object] = []
        self._trace_item = MagicMock()
        self._peak_markers: list[DopplerPeakMarker] = []
        self._interval_markers: list[DopplerIntervalMarker] = []
        self.committed_traces: list[DopplerTrace] = []
        self.emitted_dtos: list[DopplerMeasurementDTO] = []
        self.markers_changed = MagicMock()
        self.markers_changed.emit = self.emitted_dtos.append
        self.trace_committed = MagicMock()
        self.trace_committed.emit = self.committed_traces.append
        self.redraw_traces_calls = 0
        self.refresh_peaks_calls = 0
        self.redraw_intervals_calls = 0

    def _is_near_baseline(self, y_px: float) -> bool:
        return abs(y_px - 100.0) <= 8.0

    def _baseline_plot_y_px(self) -> float:
        return 100.0

    def _baseline_velocity_cm_s(self) -> float:
        return 0.0

    def _trace_last_point_on_baseline(self) -> bool:
        return bool(self._active_partial_points) and abs(self._active_partial_points[-1][1]) < 5.0

    def _add_trace_point(self, time_ms: float, velocity_cm_s: float) -> None:
        self._active_partial_points.append((time_ms, velocity_cm_s))

    def _extend_trace_sample(self, x_px: float, y_px: float) -> None:
        extend_trace_sample(self, x_px, y_px)

    def _close_trace_at(self, time_ms: float) -> None:
        close_trace_at(self, time_ms)

    def _append_trace(self, trace: DopplerTrace) -> None:
        append_trace(self, trace)

    def finish_trace(self) -> bool:
        return finish_trace(self)

    def _clear_partial_state(self) -> None:
        self._active_partial_points = []
        self._trace_stroke_active = False

    def _emit_trace_prompt(self) -> None:
        pass

    def _redraw_traces(self) -> None:
        self.redraw_traces_calls += 1

    def _refresh_peak_scatter(self) -> None:
        self.refresh_peaks_calls += 1

    def _redraw_intervals(self) -> None:
        self.redraw_intervals_calls += 1

    def _build_measurement_dto(self) -> DopplerMeasurementDTO:
        return DopplerMeasurementDTO(
            peaks=tuple(self._peak_markers),
            intervals=tuple(self._interval_markers),
            traces=tuple(self._traces),
        )

    def _emit_markers_changed(self) -> None:
        self.markers_changed.emit(self._build_measurement_dto())


def test_stroke_filters_tiny_and_backward_steps_then_finishes_on_baseline() -> None:
    host = _TraceHost()
    assert not begin_trace_stroke(host, 100.0, 80.0)

    host._active_partial_points = [(100.0, 0.0)]
    host._trace_last_plot_xy = (100.0, 100.0)
    assert begin_trace_stroke(host, 150.0, 40.0)
    assert len(host._active_partial_points) == 2

    # Sub-4px jitter and backward-in-time movement are ignored during stroke.
    assert extend_trace_stroke(host, 151.0, 41.0)
    assert len(host._active_partial_points) == 2
    assert extend_trace_stroke(host, 120.0, 50.0)
    assert len(host._active_partial_points) == 2

    assert extend_trace_stroke(host, 250.0, 50.0)
    assert end_trace_stroke(host, 350.0, 100.0)
    assert host._tool_mode == "none"
    assert len(host._traces) == 1
    assert host._traces[0].mode == "CW"
    assert len(host.committed_traces) == 1


def test_relabel_last_trace_targets_specific_id_and_preserves_mode() -> None:
    host = _TraceHost()
    append_trace(host, DopplerTrace(label="VTI", points=((0.0, 0.0), (50.0, 80.0), (100.0, 0.0)), measurement_id="t1"))
    append_trace(
        host, DopplerTrace(label="VTI", points=((200.0, 0.0), (250.0, 90.0), (300.0, 0.0)), measurement_id="t2")
    )

    assert relabel_last_trace(host, "VTI LVOT", measurement_id="t1")
    by_id = {item.measurement_id: item for item in host._traces}
    assert by_id["t1"].label == "LVOT VTI"
    assert by_id["t1"].mode == "CW"
    assert by_id["t2"].label == "VTI"
    assert host.redraw_traces_calls == 1


def test_record_labeled_peak_interval_and_editable_plot_points() -> None:
    host = _TraceHost()
    record_labeled_peak(host, "E", 120.0, 85.0)
    record_labeled_interval(host, "DT", 120.0, 300.0)
    assert len(host._peak_markers) == 1
    assert host._peak_markers[0].mode == "CW"
    assert len(host._interval_markers) == 1
    assert host.refresh_peaks_calls == 1
    assert host.redraw_intervals_calls == 1

    start_trace_from_plot_points(host, ((100.0, 100.0), (200.0, 40.0)), label="VTI AV")
    assert host._trace_label == "VTI AV"
    assert host._tool_mode == "trace"
    assert len(host._active_partial_points) == 2
