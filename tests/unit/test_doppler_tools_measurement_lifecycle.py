"""Unit tests for Doppler DTO lifecycle, peak dragging, hit-test deletion, and workflow steps (seam 135)."""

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
from echo_personal_tool.presentation.doppler_tools.measurement_lifecycle import (
    activate_workflow_step,
    begin_peak_drag,
    clear_measurements,
    distance_to_trace,
    load_measurement_dto,
    move_peak_drag,
    near_point,
    remove_measurement_near,
)


class _LifecycleHost:
    def __init__(self) -> None:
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
        self._plot = MagicMock()
        self._peak_scatter = MagicMock()
        self._roi_item = MagicMock()
        self._baseline_item = MagicMock()
        self._interval_guide = MagicMock()
        self._interval_guide.baseline_y.return_value = 100.0
        self._peak_markers: list[DopplerPeakMarker] = []
        self._interval_markers: list[DopplerIntervalMarker] = []
        self._traces: list[DopplerTrace] = []
        self._peak_label_items: list[object] = ["cap"]
        self._interval_items: list[object] = ["bar"]
        self._trace_items: list[object] = ["tr"]
        self._peak_drag_index: int | None = None
        self._tool_mode = "none"
        self._workflow: tuple[tuple[str, str], ...] | None = None
        self._workflow_index = 0
        self._active_interval_start: float | None = None
        self.vessel_cleared = 0
        self.emitted_dtos: list[DopplerMeasurementDTO] = []
        self.markers_changed = MagicMock()
        self.markers_changed.emit = self.emitted_dtos.append
        self.workflow_completed = MagicMock()
        self.workflow_step_changed = MagicMock()
        self.peak_labels_set: list[str] = []
        self.interval_labels_set: list[str] = []
        self.prefilled_starts: list[float] = []

    def clear_measurements(self, *, keep_calibration_graphics: bool = False) -> None:
        clear_measurements(self, keep_calibration_graphics=keep_calibration_graphics)

    def _clear_partial_state(self) -> None:
        pass

    def clear_vessel(self) -> None:
        self.vessel_cleared += 1

    def _refresh_peak_scatter(self) -> None:
        pass

    def _redraw_intervals(self) -> None:
        pass

    def _redraw_traces(self) -> None:
        pass

    def _build_measurement_dto(self) -> DopplerMeasurementDTO:
        return DopplerMeasurementDTO(
            peaks=tuple(self._peak_markers),
            intervals=tuple(self._interval_markers),
            traces=tuple(self._traces),
        )

    def _emit_markers_changed(self) -> None:
        self.markers_changed.emit(self._build_measurement_dto())

    def _distance_to_trace(self, x_px: float, y_px: float, trace: DopplerTrace) -> float:
        return distance_to_trace(self, x_px, y_px, trace)

    def set_peak_label(self, label: str, *, single_shot: bool = True) -> None:
        assert single_shot is True
        self.peak_labels_set.append(label)

    def set_interval_label(self, label: str, *, single_shot: bool = True) -> None:
        assert single_shot is True
        self.interval_labels_set.append(label)

    def _find_peak_time(self, label: str) -> float | None:
        for marker in reversed(self._peak_markers):
            if marker.label == label:
                return marker.time_ms
        return None

    def prefill_interval_start(self, time_ms: float) -> None:
        self.prefilled_starts.append(time_ms)

    def workflow_prompt(self) -> str | None:
        if self._workflow is None or self._workflow_index >= len(self._workflow):
            return None
        mode, label = self._workflow[self._workflow_index]
        return f"{mode}:{label}"


def test_load_and_clear_measurements_respect_calibration_graphics_flag() -> None:
    host = _LifecycleHost()
    dto = DopplerMeasurementDTO(
        peaks=(DopplerPeakMarker(label="E", time_ms=100.0, velocity_cm_s=80.0, measurement_id="p1"),),
        intervals=(DopplerIntervalMarker(label="DT", start_time_ms=100.0, end_time_ms=280.0, measurement_id="i1"),),
        traces=(DopplerTrace(label="VTI", points=((0.0, 0.0), (50.0, 40.0), (100.0, 0.0)), measurement_id="t1"),),
    )
    load_measurement_dto(host, dto)
    assert len(host._peak_markers) == 1
    assert len(host._interval_markers) == 1
    assert len(host._traces) == 1
    host._roi_item.setData.assert_not_called()

    clear_measurements(host, keep_calibration_graphics=False)
    assert host._peak_markers == []
    assert host._roi_item.setData.called
    assert host._baseline_item.setData.called


def test_peak_drag_and_nearest_measurement_deletion() -> None:
    assert near_point(10.0, 20.0, (15.0, 25.0))
    assert not near_point(10.0, 20.0, (30.0, 20.0))

    host = _LifecycleHost()
    host._peak_markers = [DopplerPeakMarker(label="E", time_ms=200.0, velocity_cm_s=50.0, measurement_id="p1")]
    host._interval_markers = [
        DopplerIntervalMarker(label="DT", start_time_ms=400.0, end_time_ms=600.0, measurement_id="i1")
    ]
    host._traces = [DopplerTrace(label="VTI", points=((700.0, 0.0), (750.0, 80.0), (800.0, 0.0)), measurement_id="t1")]

    # Peak at (200 px, 50 px)
    assert begin_peak_drag(host, 202.0, 48.0)
    assert move_peak_drag(host, 250.0, 40.0)
    assert host._peak_markers[0].time_ms == pytest.approx(250.0)
    assert host._peak_markers[0].velocity_cm_s == pytest.approx(60.0)

    # Delete interval at (500 px, 100 px), trace at (750 px, 20 px), peak at (250 px, 40 px)
    assert not remove_measurement_near(host, 10.0, 10.0)
    assert remove_measurement_near(host, 500.0, 102.0)
    assert host._interval_markers == []
    assert remove_measurement_near(host, 750.0, 22.0)
    assert host._traces == []
    assert remove_measurement_near(host, 250.0, 40.0)
    assert host._peak_markers == []


def test_activate_workflow_step_prefills_dt_from_e_peak_and_completes() -> None:
    host = _LifecycleHost()
    host._workflow = (("peak", "E"), ("interval", "DT"))
    host._workflow_index = 0

    activate_workflow_step(host)
    assert host._tool_mode == "peak"
    assert host.peak_labels_set == ["E"]
    host.workflow_step_changed.emit.assert_called_with("peak:E")

    host._peak_markers.append(DopplerPeakMarker(label="E", time_ms=140.0, velocity_cm_s=90.0))
    host._workflow_index = 1
    activate_workflow_step(host)
    assert host._tool_mode == "interval"
    assert host.interval_labels_set == ["DT"]
    assert host.prefilled_starts == [140.0]

    host._workflow_index = 2
    activate_workflow_step(host)
    assert host._workflow is None
    assert host._tool_mode == "none"
    host.workflow_completed.emit.assert_called_once()
