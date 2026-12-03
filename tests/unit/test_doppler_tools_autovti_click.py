"""Unit tests for Doppler click routing and Auto VTI two-click region selection (seam 132)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from echo_personal_tool.domain.doppler_catalog import HEART_RATE_INTERVAL_LABEL
from echo_personal_tool.domain.models.doppler_axis import DopplerAxisMapping
from echo_personal_tool.presentation.doppler_tools.autovti_click import (
    clear_autovti_region,
    handle_autovti_click,
    handle_click,
    handle_mapped_click,
    handle_trace_click,
    show_autovti_region_band,
    show_autovti_region_start,
)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _setup_qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


class _ClickHost:
    def __init__(self, time_span_ms: float = 1000.0) -> None:
        self.added_items: list[object] = []
        self.removed_items: list[object] = []
        self._plot = MagicMock()
        self._plot.addItem = self.added_items.append
        self._plot.removeItem = self.removed_items.append
        self._axis_mapping = DopplerAxisMapping(
            time_origin_ms=0.0,
            time_span_ms=time_span_ms,
            velocity_min_cm_s=-100.0,
            velocity_max_cm_s=100.0,
            plot_width=1000.0,
            plot_height=200.0,
            velocity_span_cm_s=200.0,
            baseline_y_px=100.0,
        )
        self._tool_mode = "none"
        self._trace_suppress_click = False
        self._active_partial_points: list[tuple[float, float]] = []
        self._trace_last_plot_xy: tuple[float, float] | None = None
        self._autovti_start_ms: float | None = None
        self._autovti_direction: str | None = None
        self._autovti_region_item: object | None = None
        self._autovti_band_item: object | None = None
        self._active_interval_start: float | None = None
        self.interval_label = "DT"
        self.peaks_added: list[tuple[float, float]] = []
        self.intervals_added: list[float] = []
        self.selected_regions: list[tuple[float, float, str | None]] = []
        self.autovti_region_selected = MagicMock()
        self.autovti_region_selected.emit = lambda s, e, d: self.selected_regions.append((s, e, d))
        self._interval_guide = MagicMock()
        self.finish_result = True
        self.prompt_emits = 0

    def consume_trace_click_suppression(self) -> bool:
        if not self._trace_suppress_click:
            return False
        self._trace_suppress_click = False
        return True

    def _is_near_baseline(self, y_px: float) -> bool:
        return abs(y_px - 100.0) <= 8.0

    def _baseline_velocity_cm_s(self) -> float:
        return 0.0

    def _add_trace_point(self, time_ms: float, velocity_cm_s: float) -> None:
        self._active_partial_points.append((time_ms, velocity_cm_s))

    def _extend_trace_sample(self, x_px: float, y_px: float) -> None:
        self._active_partial_points.append(
            (
                self._axis_mapping.time_ms_from_x(x_px),
                self._axis_mapping.velocity_cm_s_from_y(y_px),
            )
        )

    def _close_trace_at(self, time_ms: float) -> None:
        self._active_partial_points.append((time_ms, 0.0))

    def finish_trace(self) -> bool:
        return self.finish_result

    def _emit_trace_prompt(self) -> None:
        self.prompt_emits += 1

    def _emit_autovti_prompt(self) -> None:
        self.prompt_emits += 1

    def _handle_trace_click(self, time_ms: float, velocity_cm_s: float, *, y_px: float) -> bool:
        return handle_trace_click(self, time_ms, velocity_cm_s, y_px=y_px)

    def _handle_autovti_click(self, x_px: float, y_px: float) -> bool:
        return handle_autovti_click(self, x_px, y_px)

    def _show_autovti_region_start(self, x_px: float) -> None:
        show_autovti_region_start(self, x_px)

    def _show_autovti_region_band(self, start_ms: float, end_ms: float) -> None:
        show_autovti_region_band(self, start_ms, end_ms)

    def _clear_autovti_region(self) -> None:
        clear_autovti_region(self)

    def _handle_mapped_click(
        self,
        time_ms: float,
        velocity_cm_s: float,
        *,
        x_px: float | None = None,
        y_px: float | None = None,
    ) -> bool:
        return handle_mapped_click(self, time_ms, velocity_cm_s, x_px=x_px, y_px=y_px)

    def _add_peak_marker(self, time_ms: float, velocity_cm_s: float) -> None:
        self.peaks_added.append((time_ms, velocity_cm_s))

    def _current_interval_label(self) -> str:
        return self.interval_label

    def _add_interval_marker(self, end_time_ms: float) -> None:
        self.intervals_added.append(end_time_ms)


def test_trace_click_requires_baseline_onset_and_closes_on_return() -> None:
    host = _ClickHost()
    host._tool_mode = "trace"

    assert not handle_click(host, 100.0, 40.0)
    assert handle_click(host, 100.0, 102.0)
    assert len(host._active_partial_points) == 1

    # Suppressed follow-up click from mouse release is consumed cleanly.
    assert handle_click(host, 100.0, 102.0)
    assert len(host._active_partial_points) == 1

    assert handle_click(host, 200.0, 40.0)
    assert handle_click(host, 300.0, 99.0)
    assert len(host._active_partial_points) == 3


def test_autovti_two_clicks_order_reversed_span_and_infer_direction() -> None:
    host = _ClickHost()
    host._tool_mode = "autovti_region"

    # First click below baseline -> negative velocity -> "down"
    assert handle_click(host, 600.0, 150.0)
    assert host._autovti_start_ms == pytest.approx(600.0)
    assert host._autovti_direction == "down"
    assert host._autovti_region_item is not None

    # Second click earlier in time -> sorted (200, 600)
    assert handle_click(host, 200.0, 150.0)
    assert host._tool_mode == "none"
    assert host.selected_regions == [(200.0, 600.0, "down")]
    assert host._autovti_band_item is not None

    clear_autovti_region(host)
    assert host._autovti_region_item is None
    assert host._autovti_band_item is None
    assert host._autovti_start_ms is None


def test_mapped_click_validates_heart_rate_span_and_zero_duration_retry() -> None:
    uncalibrated = _ClickHost(time_span_ms=0.0)
    uncalibrated._tool_mode = "interval"
    uncalibrated.interval_label = HEART_RATE_INTERVAL_LABEL
    assert not handle_click(uncalibrated, 100.0, 50.0)

    host = _ClickHost(time_span_ms=1000.0)
    host._tool_mode = "interval"
    host.interval_label = HEART_RATE_INTERVAL_LABEL
    assert handle_click(host, 200.0, 50.0)
    assert host._active_interval_start == pytest.approx(200.0)

    # Zero-duration second click keeps the start marker so user can click next R-R peak.
    assert handle_click(host, 200.0, 50.0)
    assert host.intervals_added == []
    assert host._active_interval_start == pytest.approx(200.0)

    assert handle_click(host, 950.0, 50.0)
    assert host.intervals_added == [pytest.approx(950.0)]
