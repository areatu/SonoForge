"""Doppler peak/interval/trace overlays on a 2D viewer plot (pixel coordinates)."""

from __future__ import annotations

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtWidgets import QWidget

from echo_personal_tool.domain.calculations.vessel_metrics import (
    VesselMetrics,
    compute_vessel_metrics,
)
from echo_personal_tool.domain.doppler_catalog import (
    INTERVAL_LABELS as _INTERVAL_LABELS,
)
from echo_personal_tool.domain.doppler_catalog import (
    PEAK_LABELS as _PEAK_LABELS,
)
from echo_personal_tool.domain.doppler_catalog import (
    TRACE_LABELS as _TRACE_LABELS,
)
from echo_personal_tool.domain.doppler_catalog import (
    canonical_interval_label,
    canonical_peak_label,
)
from echo_personal_tool.domain.models import (
    DopplerIntervalMarker,
    DopplerMeasurementDTO,
    DopplerPeakMarker,
    DopplerTrace,
)
from echo_personal_tool.domain.models.doppler_axis import DopplerAxisMapping
from echo_personal_tool.domain.models.doppler_roi import DopplerSpectrogramRoi
from echo_personal_tool.domain.models.vessel_measurement import VesselMeasurement
from echo_personal_tool.domain.services.cardiac_cycle_service import CardiacCycle
from echo_personal_tool.keyboard_shortcuts import shortcut_label
from echo_personal_tool.presentation import dark_theme
from echo_personal_tool.presentation.doppler_calibration_hint import (
    DopplerManualCalibrationHint,
    place_hint_in_rect,
)
from echo_personal_tool.presentation.doppler_tools.auto_apply import (
    apply_auto_trace as _apply_auto_trace,
)
from echo_personal_tool.presentation.doppler_tools.auto_apply import (
    apply_auto_vti_trace as _apply_auto_vti_trace,
)
from echo_personal_tool.presentation.doppler_tools.auto_apply import (
    apply_averaged_vessel as _apply_averaged_vessel,
)
from echo_personal_tool.presentation.doppler_tools.auto_apply import (
    clear_auto_envelope as _clear_auto_envelope_impl,
)
from echo_personal_tool.presentation.doppler_tools.auto_apply import (
    derive_psv_edv_indices as derive_psv_edv_indices,
)
from echo_personal_tool.presentation.doppler_tools.auto_apply import (
    show_auto_peak_guide as _show_auto_peak_guide_impl,
)
from echo_personal_tool.presentation.doppler_tools.autovti_click import (
    clear_autovti_region as _clear_autovti_region_impl,
)
from echo_personal_tool.presentation.doppler_tools.autovti_click import (
    handle_autovti_click as _handle_autovti_click_impl,
)
from echo_personal_tool.presentation.doppler_tools.autovti_click import (
    handle_click as _handle_click_impl,
)
from echo_personal_tool.presentation.doppler_tools.autovti_click import (
    handle_mapped_click as _handle_mapped_click_impl,
)
from echo_personal_tool.presentation.doppler_tools.autovti_click import (
    handle_trace_click as _handle_trace_click_impl,
)
from echo_personal_tool.presentation.doppler_tools.autovti_click import (
    show_autovti_region_band as _show_autovti_region_band_impl,
)
from echo_personal_tool.presentation.doppler_tools.autovti_click import (
    show_autovti_region_start as _show_autovti_region_start_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    add_interval_item as _add_interval_item_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    add_interval_marker as _add_interval_marker_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    add_peak_marker as _add_peak_marker_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    clear_vessel_cycle_graphics as _clear_vessel_cycle_graphics_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    peak_marker_caption as peak_marker_caption,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    redraw_intervals as _redraw_intervals_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    redraw_traces as _redraw_traces_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    redraw_vessel_cycle_graphics as _redraw_vessel_cycle_graphics_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    redraw_vessel_graphics as _redraw_vessel_graphics_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    refresh_calibration_graphics as _refresh_calibration_graphics_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    refresh_peak_captions as _refresh_peak_captions_impl,
)
from echo_personal_tool.presentation.doppler_tools.graphics_redraw import (
    refresh_peak_scatter as _refresh_peak_scatter_impl,
)
from echo_personal_tool.presentation.doppler_tools.measurement_lifecycle import (
    DELETE_HIT_TOLERANCE_PX as _DELETE_HIT_TOLERANCE_PX,
)
from echo_personal_tool.presentation.doppler_tools.measurement_lifecycle import (
    activate_workflow_step as _activate_workflow_step_impl,
)
from echo_personal_tool.presentation.doppler_tools.measurement_lifecycle import (
    begin_peak_drag as _begin_peak_drag_impl,
)
from echo_personal_tool.presentation.doppler_tools.measurement_lifecycle import (
    clear_measurements as _clear_measurements_impl,
)
from echo_personal_tool.presentation.doppler_tools.measurement_lifecycle import (
    distance_to_trace as _distance_to_trace_impl,
)
from echo_personal_tool.presentation.doppler_tools.measurement_lifecycle import (
    load_measurement_dto as _load_measurement_dto_impl,
)
from echo_personal_tool.presentation.doppler_tools.measurement_lifecycle import (
    move_peak_drag as _move_peak_drag_impl,
)
from echo_personal_tool.presentation.doppler_tools.measurement_lifecycle import (
    near_point as _near_point,
)
from echo_personal_tool.presentation.doppler_tools.measurement_lifecycle import (
    remove_measurement_near as _remove_measurement_near_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    TRACE_MIN_SAMPLE_PX as _TRACE_MIN_SAMPLE_PX,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    append_trace as _append_trace_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    begin_trace_stroke as _begin_trace_stroke_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    close_trace_at as _close_trace_at_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    end_trace_stroke as _end_trace_stroke_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    extend_trace_sample as _extend_trace_sample_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    extend_trace_stroke as _extend_trace_stroke_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    finish_trace as _finish_trace_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    record_labeled_interval as _record_labeled_interval_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    record_labeled_peak as _record_labeled_peak_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    relabel_last_trace as _relabel_last_trace_impl,
)
from echo_personal_tool.presentation.doppler_tools.trace_recording import (
    start_trace_from_plot_points as _start_trace_from_plot_points_impl,
)
from echo_personal_tool.presentation.viewer.doppler_interval_guide import (
    DopplerIntervalGuide,
    guide_target_velocity,
)

__all__ = [
    "DopplerOverlayTools",
    "derive_psv_edv_indices",
    "peak_marker_caption",
]

_BASELINE_CLICK_TOLERANCE_PX = 8.0
_ = _TRACE_MIN_SAMPLE_PX


class _PeakScatterItem(pg.ScatterPlotItem):
    """Scatter item that owns Vmax drag events instead of the ViewBox."""

    def __init__(self, owner) -> None:
        tokens = dark_theme.get_theme_tokens()
        super().__init__(
            size=10,
            pen=pg.mkPen(tokens["overlay.peak"], width=2),
            brush=pg.mkBrush(tokens["overlay.peak.fill"]),
            symbol="o",
        )
        self._owner = owner
        # Let the ViewBox own the press/drag sequence. ScatterPlotItem can
        # consume the initial press without forwarding a drag event.
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        self.setAcceptHoverEvents(True)

    def mousePressEvent(self, ev) -> None:
        if ev.button() != Qt.MouseButton.LeftButton:
            ev.ignore()
            return
        view = self.getViewBox()
        point = view.mapSceneToView(ev.scenePos()) if view is not None else None
        if point is None or not self._owner.begin_peak_drag(float(point.x()), float(point.y())):
            ev.ignore()
            return
        ev.accept()

    def mouseDragEvent(self, ev) -> None:
        if ev.button() != Qt.MouseButton.LeftButton:
            ev.ignore()
            return
        view = self.getViewBox()
        point = view.mapSceneToView(ev.scenePos()) if view is not None else None
        if point is None or not self._owner.move_peak_drag(float(point.x()), float(point.y())):
            ev.ignore()
            return
        ev.accept()

    def mouseReleaseEvent(self, ev) -> None:
        if ev.button() == Qt.MouseButton.LeftButton and self._owner.finish_peak_drag():
            ev.accept()
            return
        ev.ignore()


_MITRAL_INFLOW_WORKFLOW: tuple[tuple[str, str], ...] = (
    ("peak", "E"),
    ("interval", "DT"),
    ("peak", "A"),
)


class DopplerOverlayTools(QWidget):
    """Place Doppler markers on the same PyQtGraph view as the 2D frame."""

    markers_changed = Signal(object)
    workflow_step_changed = Signal(str)
    workflow_completed = Signal()
    trace_prompt_changed = Signal(str)
    trace_committed = Signal(object)
    vessel_changed = Signal(object)
    autovti_region_selected = Signal(float, float, str)

    def __init__(self, plot: pg.PlotWidget, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._plot = plot
        self._axis_mapping = DopplerAxisMapping.poc_default()

        self._show_calibration_roi = False
        tokens = dark_theme.get_theme_tokens()
        self._roi_item = pg.PlotDataItem(pen=pg.mkPen(tokens["overlay.doppler.roi"], width=1))
        self._roi_item.setZValue(5)
        self._plot.addItem(self._roi_item)

        self._baseline_item = pg.PlotDataItem(
            pen=pg.mkPen(tokens["overlay.doppler.baseline"], width=1, style=Qt.PenStyle.DashLine)
        )
        self._baseline_item.setZValue(6)
        self._plot.addItem(self._baseline_item)

        self._peak_scatter = _PeakScatterItem(self)
        self._peak_scatter.setZValue(20)
        self._plot.addItem(self._peak_scatter)
        # On-spectrum value captions, one per peak marker (Э2), rebuilt with
        # the scatter points.
        self._peak_label_items: list[pg.TextItem] = []

        self._interval_items: list[pg.PlotDataItem | pg.TextItem] = []
        #: Preview bar of the pending interval *and* the fixed velocity the next
        #: dP/dt click is bound to (100 cm/s, then 300 / 200 cm/s).  Both read
        #: the interval state through callables, so no state moves out here.
        self._interval_guide = DopplerIntervalGuide(
            plot,
            mapping=lambda: self._axis_mapping,
            target=lambda: guide_target_velocity(
                self._current_interval_label(),
                second_click=self._active_interval_start is not None,
                active=self._tool_mode == "interval",
            ),
            pending_start=lambda: self._active_interval_start,
        )

        self._trace_item = pg.PlotDataItem(
            pen=pg.mkPen(tokens["overlay.doppler.trace"], width=2),
            brush=pg.mkBrush(21, 101, 192, 70),
        )
        self._trace_item.setZValue(15)
        self._plot.addItem(self._trace_item)
        self._trace_items: list[pg.PlotDataItem] = []

        self._tool_mode = "none"
        self._active_partial_points: list[tuple[float, float]] = []
        self._active_interval_start: float | None = None
        self._active_interval_velocity: float | None = None
        self._peak_label_index = 0
        self._interval_label_index = 0
        self._trace_label = "VTI"
        self._peak_markers: list[DopplerPeakMarker] = []
        self._peak_drag_index: int | None = None
        self._interval_markers: list[DopplerIntervalMarker] = []
        self._traces: list[DopplerTrace] = []
        self._single_shot_peak = True
        self._single_shot_interval = True
        self._workflow: tuple[tuple[str, str], ...] | None = None
        self._workflow_index = 0
        self._trace_stroke_active = False
        self._trace_suppress_click = False
        self._trace_last_plot_xy: tuple[float, float] | None = None

        self._vessel_mode: str = "none"  # "none" | "psv" | "edv" | "done"
        self._vessel_psv_px: tuple[float, float] | None = None
        self._vessel_edv_px: tuple[float, float] | None = None
        self._vessel_drag_target: str | None = None
        self._vessel_cycle_source: str | None = None
        self._vessel_averaged_cycles: int = 1
        self._vessel_cycles: tuple[CardiacCycle, ...] = ()
        self._vessel_cycle_psv_candidates: tuple[tuple[float, float], ...] = ()
        self._vessel_cycle_index: int = 0
        self._vessel_cycle_selection: bool = False
        self._vessel_points: pg.ScatterPlotItem | None = None
        self._vessel_text_item: pg.TextItem | None = None
        self._auto_envelope_item: pg.PlotDataItem | None = None
        self._auto_peak_guide_item: pg.PlotDataItem | None = None
        self._vessel_cycle_band: pg.PlotDataItem | None = None
        self._vessel_cycle_text: pg.TextItem | None = None

        self._autovti_start_ms: float | None = None
        self._autovti_direction: str | None = None
        self._autovti_region_item: pg.PlotCurveItem | None = None
        self._autovti_band_item: pg.PlotDataItem | None = None

        # Acquisition mode new markers are stamped with (Э2): "CW" | "PW" |
        # "TDI" resolved by the viewer (DICOM RegionDataType, explicit manual
        # override wins), "" when unknown. Fixed at measurement time.
        self._doppler_mode: str = ""

        # Manual-calibration hint. Created lazily so unit tests that pass a
        # mock plot never construct a QLabel against a non-widget parent.
        self._hint_requested = False
        self._calibration_active = False
        self._hint_roi: DopplerSpectrogramRoi | None = None
        self._manual_calibration_hint: DopplerManualCalibrationHint | None = None

        range_changed = getattr(self._plot, "sigRangeChanged", None)
        connect = getattr(range_changed, "connect", None)
        if callable(connect):
            try:
                connect(self._position_manual_calibration_hint)
            except TypeError:
                pass

    @property
    def show_calibration_roi(self) -> bool:
        """Whether the calibration ROI is drawn (issue 327 public seam)."""
        return self._show_calibration_roi

    @property
    def auto_envelope_item(self):
        """Auto-traced envelope item, or ``None`` (issue 327 public seam)."""
        return self._auto_envelope_item

    @property
    def manual_calibration_hint(self):
        """Lazily created manual-calibration hint label (issue 327 public seam)."""
        return self._manual_calibration_hint

    def set_doppler_mode(self, mode: str) -> None:
        """Set the acquisition mode stamped on newly committed markers.

        Only affects markers placed after the call; already committed and
        restored markers keep the mode they captured (Э2).
        """
        from echo_personal_tool.domain.doppler_catalog import normalize_doppler_mode

        self._doppler_mode = normalize_doppler_mode(mode)

    def doppler_mode(self) -> str:
        return self._doppler_mode

    def set_axis_mapping(self, mapping: DopplerAxisMapping) -> None:
        self._axis_mapping = mapping
        self._refresh_calibration_graphics()
        self._refresh_peak_scatter()
        self._redraw_intervals()
        self._redraw_traces()
        self._redraw_vessel_graphics()
        self._position_manual_calibration_hint()

    def set_manual_calibration_hint_visible(self, visible: bool) -> None:
        """Viewer asks to show the hint (Doppler strip open, no velocity scale)."""
        self._hint_requested = bool(visible)
        self._sync_manual_calibration_hint()

    def set_calibration_active(self, active: bool) -> None:
        """Hide the hint while the user is placing calibration points (Q8)."""
        self._calibration_active = bool(active)
        self._sync_manual_calibration_hint()

    def set_hint_roi(self, roi: DopplerSpectrogramRoi | None) -> None:
        """Pixel ROI the hint is centered on. ``None`` hides positioning until one exists."""
        self._hint_roi = roi
        self._position_manual_calibration_hint()

    def manual_calibration_hint_visible(self) -> bool:
        hint = self._manual_calibration_hint
        return hint is not None and hint.isVisible()

    def reposition_manual_calibration_hint(self) -> None:
        self._position_manual_calibration_hint()

    def reload_manual_calibration_hint_text(self) -> None:
        if self._manual_calibration_hint is not None:
            self._manual_calibration_hint.reload_text()
            self._position_manual_calibration_hint()

    def _sync_manual_calibration_hint(self) -> None:
        show = self._hint_requested and not self._calibration_active
        if not show:
            if self._manual_calibration_hint is not None:
                self._manual_calibration_hint.hide()
            return
        hint = self._ensure_manual_calibration_hint()
        if hint is None:
            return
        hint.reload_text()
        hint.show()
        self._position_manual_calibration_hint()

    def _ensure_manual_calibration_hint(self) -> DopplerManualCalibrationHint | None:
        if self._manual_calibration_hint is not None:
            return self._manual_calibration_hint
        parent = self._hint_parent()
        if parent is None:
            return None
        self._manual_calibration_hint = DopplerManualCalibrationHint(parent)
        return self._manual_calibration_hint

    def _hint_parent(self):
        graphics = self._graphics_view()
        if graphics is None:
            return None
        viewport = getattr(graphics, "viewport", None)
        if not callable(viewport):
            return None
        try:
            return graphics.viewport()
        except (AttributeError, RuntimeError, TypeError):
            return None

    def _graphics_view(self):
        scene_fn = getattr(self._plot, "scene", None)
        if not callable(scene_fn):
            return None
        try:
            scene = self._plot.scene()
        except (AttributeError, RuntimeError, TypeError):
            return None
        if scene is None or not hasattr(scene, "views"):
            return None
        try:
            views = scene.views()
        except (AttributeError, RuntimeError, TypeError):
            return None
        if not views:
            return None
        return views[0]

    def _position_manual_calibration_hint(self, *_args) -> None:
        hint = self._manual_calibration_hint
        if hint is None or not hint.isVisible():
            return
        graphics = self._graphics_view()
        if graphics is None:
            return
        try:
            viewport = graphics.viewport()
        except (AttributeError, RuntimeError, TypeError):
            return
        if hint.parent() is not viewport:
            hint.setParent(viewport)
        bounds = viewport.rect()
        center = self._hint_center_in_viewport(graphics, viewport)
        place_hint_in_rect(hint, bounds, center)

    def _hint_center_in_viewport(self, graphics, viewport):
        roi = self._hint_roi if self._hint_roi is not None else self._axis_mapping.roi
        if roi is None or not hasattr(self._plot, "mapViewToScene"):
            return None
        cx = float(roi.x0) + float(roi.width) / 2.0
        cy = float(roi.y0) + float(roi.height) / 2.0
        try:
            scene_point = self._plot.mapViewToScene(QPointF(cx, cy))
            view_point = graphics.mapFromScene(scene_point)
            return viewport.mapFrom(graphics, view_point)
        except (AttributeError, RuntimeError, TypeError, ValueError):
            return None

    def set_show_calibration_roi(self, visible: bool) -> None:
        self._show_calibration_roi = bool(visible)
        self._refresh_calibration_graphics()

    def axis_mapping(self) -> DopplerAxisMapping:
        return self._axis_mapping

    def set_tool_mode(self, mode: str) -> None:
        mode_name = mode.strip().lower()
        if mode_name not in {"none", "peak", "interval", "trace", "autovti_region"}:
            raise ValueError(f"Unsupported Doppler tool mode: {mode}")
        if mode_name != self._tool_mode:
            self._clear_partial_state()
        self._tool_mode = mode_name
        self._interval_guide.refresh()
        if mode_name == "trace":
            self._emit_trace_prompt()
        elif mode_name == "autovti_region":
            self._emit_autovti_prompt()

    def has_trace_onset(self) -> bool:
        return bool(self._active_partial_points)

    def trace_prompt(self) -> str | None:
        if self._tool_mode != "trace":
            return None
        from echo_personal_tool.application.localization import tr

        if not self._active_partial_points:
            return f"{self._trace_label}: {tr('doppler.trace_click_baseline')}"
        if self._trace_stroke_active:
            return f"{self._trace_label}: {tr('doppler.trace_draw_envelope')}"
        if len(self._active_partial_points) < 3:
            return f"{self._trace_label}: {tr('doppler.trace_trace_spectrum')}"
        return f"{self._trace_label}: {tr('doppler.trace_click_end', finish_key=shortcut_label('finish_tool'))}"

    def consume_trace_click_suppression(self) -> bool:
        if not self._trace_suppress_click:
            return False
        self._trace_suppress_click = False
        return True

    def begin_trace_stroke(self, x_px: float, y_px: float) -> bool:
        return _begin_trace_stroke_impl(self, x_px, y_px)

    def extend_trace_stroke(self, x_px: float, y_px: float) -> bool:
        return _extend_trace_stroke_impl(self, x_px, y_px)

    def end_trace_stroke(self, x_px: float, y_px: float) -> bool:
        return _end_trace_stroke_impl(self, x_px, y_px)

    def get_tool_mode(self) -> str:
        return self._tool_mode

    def set_trace_label(self, label: str) -> None:
        normalized = label.strip() or "VTI"
        if normalized not in _TRACE_LABELS:
            self._trace_label = normalized
            return
        self._trace_label = normalized

    def last_committed_trace_label(self) -> str:
        if not self._traces:
            return self._trace_label
        return self._traces[-1].label

    def trace_label(self) -> str:
        return self._trace_label

    def cancel_active_tool(self) -> bool:
        had_active_state = (
            self._tool_mode != "none"
            or bool(self._active_partial_points)
            or self._active_interval_start is not None
            or self._autovti_start_ms is not None
            or self._autovti_band_item is not None
        )
        self._tool_mode = "none"
        self._workflow = None
        self._workflow_index = 0
        self._clear_partial_state()
        return had_active_state

    def set_peak_label(self, label: str, *, single_shot: bool = True) -> None:
        self._peak_label_index = self._resolve_label_index(canonical_peak_label(label), _PEAK_LABELS)
        self._single_shot_peak = single_shot

    def set_interval_label(self, label: str, *, single_shot: bool = True) -> None:
        label_index = self._resolve_label_index(canonical_interval_label(label), _INTERVAL_LABELS)
        if label_index != self._interval_label_index and self._active_interval_start is not None:
            self._active_interval_start = None
            self._active_interval_velocity = None
            self._interval_guide.clear_preview()
        self._interval_label_index = label_index
        self._single_shot_interval = single_shot
        self._interval_guide.refresh()

    def prefill_interval_start(self, time_ms: float) -> None:
        self._active_interval_velocity = None
        self._active_interval_start = float(time_ms)
        self._interval_guide.refresh_preview()

    def start_mitral_inflow_workflow(self) -> None:
        self._workflow = _MITRAL_INFLOW_WORKFLOW
        self._workflow_index = 0
        self._activate_workflow_step()

    def workflow_prompt(self) -> str | None:
        if self._workflow is None:
            return None
        if self._workflow_index >= len(self._workflow):
            return None
        from echo_personal_tool.application.localization import tr

        mode, label = self._workflow[self._workflow_index]
        if mode == "peak":
            return f"Mitral inflow: {tr('doppler.peak', label=label)}"
        if mode == "interval":
            if self._active_interval_start is not None:
                return f"Mitral inflow: {label} — {tr('doppler.interval_click_end')}"
            return f"Mitral inflow: {label} — {tr('doppler.interval_click_start')}"
        return None

    def finish_trace(self) -> bool:
        return _finish_trace_impl(self)

    def relabel_last_trace(self, label: str, *, measurement_id: str = "") -> bool:
        return _relabel_last_trace_impl(self, label, measurement_id=measurement_id)

    def record_labeled_peak(
        self,
        label: str,
        time_ms: float,
        velocity_cm_s: float,
        *,
        mode: str = "",
    ) -> None:
        _record_labeled_peak_impl(self, label, time_ms, velocity_cm_s, mode=mode)

    def record_labeled_interval(
        self,
        label: str,
        start_time_ms: float,
        end_time_ms: float,
    ) -> None:
        _record_labeled_interval_impl(self, label, start_time_ms, end_time_ms)

    def _append_trace(self, trace: DopplerTrace) -> None:
        _append_trace_impl(self, trace)

    def start_trace_from_plot_points(
        self,
        plot_points: tuple[tuple[float, float], ...],
        *,
        label: str | None = None,
    ) -> None:
        _start_trace_from_plot_points_impl(self, plot_points, label=label)

    def get_measurement_dto(self) -> DopplerMeasurementDTO:
        return self._build_measurement_dto()

    def load_measurement_dto(self, dto: DopplerMeasurementDTO) -> None:
        _load_measurement_dto_impl(self, dto)

    def clear_measurements(self, *, keep_calibration_graphics: bool = False) -> None:
        _clear_measurements_impl(self, keep_calibration_graphics=keep_calibration_graphics)

    def handle_click(self, x_px: float, y_px: float, *, double: bool = False) -> bool:
        return _handle_click_impl(self, x_px, y_px, double=double)

    def begin_peak_drag(self, x_px: float, y_px: float) -> bool:
        return _begin_peak_drag_impl(self, x_px, y_px)

    def move_peak_drag(self, x_px: float, y_px: float) -> bool:
        return _move_peak_drag_impl(self, x_px, y_px)

    def finish_peak_drag(self) -> bool:
        if self._peak_drag_index is None:
            return False
        self._peak_drag_index = None
        return True

    def remove_measurement_near(self, x_px: float, y_px: float, *, tol_px: float = _DELETE_HIT_TOLERANCE_PX) -> bool:
        return _remove_measurement_near_impl(self, x_px, y_px, tol_px=tol_px)

    def _distance_to_trace(self, x_px: float, y_px: float, trace: DopplerTrace) -> float:
        return _distance_to_trace_impl(self, x_px, y_px, trace)

    def has_peak_drag(self) -> bool:
        return self._peak_drag_index is not None

    def set_vessel_mode(self) -> None:
        self.set_tool_mode("none")
        self._vessel_mode = "psv"

    def vessel_status(self) -> str:
        return self._vessel_mode

    def get_vessel_values(self) -> tuple[float, float] | None:
        if self._vessel_psv_px is None or self._vessel_edv_px is None:
            return None
        psv = self._axis_mapping.velocity_cm_s_from_y(self._vessel_psv_px[1])
        edv = self._axis_mapping.velocity_cm_s_from_y(self._vessel_edv_px[1])
        return psv, edv

    def get_vessel_metrics(self) -> VesselMetrics | None:
        values = self.get_vessel_values()
        if values is None:
            return None
        psv, edv = values
        return compute_vessel_metrics(psv, edv)

    def handle_vessel_click(self, x_px: float, y_px: float) -> bool:
        if self._vessel_mode not in {"psv", "edv"}:
            return False
        if self._vessel_mode == "psv":
            self._vessel_psv_px = (float(x_px), float(y_px))
            self._vessel_mode = "edv"
        else:
            self._vessel_edv_px = (float(x_px), float(y_px))
            self._vessel_mode = "done"
        self._redraw_vessel_graphics()
        self._emit_vessel_changed()
        return True

    def move_vessel_caliper(self, x_px: float, y_px: float) -> None:
        if self._vessel_drag_target is None:
            return
        if self._vessel_drag_target == "psv" and self._vessel_psv_px is not None:
            self._vessel_psv_px = (float(x_px), float(y_px))
        elif self._vessel_drag_target == "edv" and self._vessel_edv_px is not None:
            self._vessel_edv_px = (float(x_px), float(y_px))
        self._redraw_vessel_graphics()
        self._emit_vessel_changed()

    def finish_vessel_drag(self) -> None:
        self._vessel_drag_target = None

    def begin_vessel_drag(self, x_px: float, y_px: float) -> bool:
        if self._vessel_mode != "done":
            return False
        if self._vessel_psv_px is not None and _near_point(x_px, y_px, self._vessel_psv_px):
            self._vessel_drag_target = "psv"
            return True
        if self._vessel_edv_px is not None and _near_point(x_px, y_px, self._vessel_edv_px):
            self._vessel_drag_target = "edv"
            return True
        return False

    def clear_vessel(self) -> None:
        self._reset_vessel_cycle_selection()
        self._vessel_mode = "none"
        self._vessel_psv_px = None
        self._vessel_edv_px = None
        self._vessel_drag_target = None
        self._vessel_cycle_source = None
        self._vessel_averaged_cycles = 1
        self._clear_auto_envelope()
        self._redraw_vessel_graphics()

    def _clear_auto_envelope(self) -> None:
        _clear_auto_envelope_impl(self)

    def _show_auto_peak_guide(self, envelope: tuple[tuple[float, float], ...]) -> None:
        _show_auto_peak_guide_impl(self, envelope)

    def apply_auto_trace(
        self,
        envelope: tuple[tuple[float, float], ...],
        *,
        cycles: tuple[CardiacCycle, ...] = (),
    ) -> tuple[float, float] | None:
        return _apply_auto_trace(self, envelope, cycles=cycles)

    def apply_auto_vti_trace(
        self,
        envelope: tuple[tuple[float, float], ...],
        *,
        cycles: tuple[CardiacCycle, ...] = (),
        trace_label: str = "VTI",
        time_range_ms: tuple[float, float] | None = None,
    ) -> bool:
        return _apply_auto_vti_trace(
            self,
            envelope,
            cycles=cycles,
            trace_label=trace_label,
            time_range_ms=time_range_ms,
        )

    def apply_averaged_vessel(
        self,
        envelope: tuple[tuple[float, float], ...],
        *,
        cycles: tuple[CardiacCycle, ...] = (),
        max_beats: int = 3,
    ) -> tuple[float, float] | None:
        return _apply_averaged_vessel(self, envelope, cycles=cycles, max_beats=max_beats)

    def vessel_cycle_source(self) -> str | None:
        return self._vessel_cycle_source

    def vessel_averaged_cycles(self) -> int:
        return self._vessel_averaged_cycles

    def vessel_cycle_selection_active(self) -> bool:
        return self._vessel_cycle_selection and bool(self._vessel_cycle_psv_candidates)

    def vessel_cycle_count(self) -> int:
        return len(self._vessel_cycles)

    def vessel_cycle_index(self) -> int:
        return self._vessel_cycle_index

    def vessel_cycle_candidate(self) -> float | None:
        if not self._vessel_cycle_psv_candidates:
            return None
        if self._vessel_cycle_index < 0 or self._vessel_cycle_index >= len(self._vessel_cycle_psv_candidates):
            return None
        return self._vessel_cycle_psv_candidates[self._vessel_cycle_index][1]

    def move_vessel_cycle(self, delta: int) -> bool:
        if not self._vessel_cycle_selection or not self._vessel_cycles:
            return False
        count = len(self._vessel_cycles)
        self._vessel_cycle_index = (self._vessel_cycle_index + delta) % count
        self._redraw_vessel_cycle_graphics()
        self._emit_vessel_changed()
        return True

    def assign_vessel_cycle_psv(self) -> bool:
        if not self._vessel_cycle_selection or not self._vessel_cycle_psv_candidates:
            return False
        if self._vessel_cycle_index < 0 or self._vessel_cycle_index >= len(self._vessel_cycle_psv_candidates):
            return False
        time_ms, velocity_cm_s = self._vessel_cycle_psv_candidates[self._vessel_cycle_index]
        self._vessel_psv_px = (
            self._axis_mapping.x_from_time_ms(time_ms),
            self._axis_mapping.y_from_velocity_cm_s(velocity_cm_s),
        )
        self._vessel_cycle_selection = False
        self._redraw_vessel_graphics()
        self._emit_vessel_changed()
        return True

    def cancel_vessel_cycle_selection(self) -> bool:
        if not self._vessel_cycle_selection:
            return False
        self._vessel_cycle_selection = False
        self._redraw_vessel_graphics()
        return True

    def _clear_vessel_cycle_graphics(self) -> None:
        _clear_vessel_cycle_graphics_impl(self)

    def _reset_vessel_cycle_selection(self) -> None:
        self._clear_vessel_cycle_graphics()
        self._vessel_cycle_selection = False
        self._vessel_cycles = ()
        self._vessel_cycle_psv_candidates = ()
        self._vessel_cycle_index = 0

    def _redraw_vessel_cycle_graphics(self) -> None:
        _redraw_vessel_cycle_graphics_impl(self)

    def show_vessel_measurement(self, measurement: VesselMeasurement) -> None:
        self._vessel_mode = "done"
        self._vessel_cycle_source = getattr(measurement, "cycle_source", "manual")
        self._vessel_averaged_cycles = getattr(measurement, "averaged_cycles", 1)
        psv_y = self._axis_mapping.y_from_velocity_cm_s(measurement.psv_cm_s)
        edv_y = self._axis_mapping.y_from_velocity_cm_s(measurement.edv_cm_s)
        self._vessel_psv_px = (0.0, psv_y)
        self._vessel_edv_px = (0.0, edv_y)
        self._redraw_vessel_graphics()

    def _redraw_vessel_graphics(self) -> None:
        _redraw_vessel_graphics_impl(self)

    def _emit_vessel_changed(self) -> None:
        self.vessel_changed.emit(self.get_vessel_metrics())

    def _build_measurement_dto(self) -> DopplerMeasurementDTO:
        return DopplerMeasurementDTO(
            peaks=tuple(self._peak_markers),
            intervals=tuple(self._interval_markers),
            traces=tuple(self._traces),
        )

    def _clear_partial_state(self) -> None:
        self._active_partial_points = []
        self._active_interval_start = None
        self._active_interval_velocity = None
        self._trace_stroke_active = False
        self._trace_suppress_click = False
        self._trace_last_plot_xy = None
        self._peak_drag_index = None
        self._trace_item.setData([], [])
        self._interval_guide.clear_preview()
        self._interval_guide.refresh()
        self._clear_autovti_region()

    def _resolve_label_index(self, label: str, labels: tuple[str, ...]) -> int:
        normalized = label.strip()
        if normalized not in labels:
            raise ValueError(f"Unsupported label: {label}")
        return labels.index(normalized)

    def _current_peak_label(self) -> str:
        return _PEAK_LABELS[self._peak_label_index]

    def _current_interval_label(self) -> str:
        return _INTERVAL_LABELS[self._interval_label_index]

    def _advance_peak_label(self) -> None:
        if self._single_shot_peak:
            return
        self._peak_label_index = (self._peak_label_index + 1) % len(_PEAK_LABELS)

    def _advance_interval_label(self) -> None:
        if self._single_shot_interval:
            return
        self._interval_label_index = (self._interval_label_index + 1) % len(_INTERVAL_LABELS)

    def _find_peak_time(self, label: str) -> float | None:
        for marker in reversed(self._peak_markers):
            if marker.label == label:
                return marker.time_ms
        return None

    def _activate_workflow_step(self) -> None:
        _activate_workflow_step_impl(self)

    def _complete_workflow_step(self) -> None:
        if self._workflow is None:
            return
        self._workflow_index += 1
        self._activate_workflow_step()

    def _emit_markers_changed(self) -> None:
        self.markers_changed.emit(self._build_measurement_dto())

    def _refresh_calibration_graphics(self) -> None:
        _refresh_calibration_graphics_impl(self)

    def _refresh_peak_scatter(self) -> None:
        _refresh_peak_scatter_impl(self)

    def _refresh_peak_captions(self) -> None:
        _refresh_peak_captions_impl(self)

    @property
    def interval_guide(self) -> DopplerIntervalGuide:
        """Preview bar and dP/dt click guide of the interval tool.

        Exposed as the collaborator itself so callers read what they need —
        :meth:`DopplerIntervalGuide.velocity_cm_s` for the click prompt,
        :meth:`DopplerIntervalGuide.plot_y` for the crosshair — and the overlay
        class grows no accessor per consumer.
        """
        return self._interval_guide

    def _add_interval_item(self, marker: DopplerIntervalMarker) -> None:
        _add_interval_item_impl(self, marker)

    def _redraw_intervals(self) -> None:
        _redraw_intervals_impl(self)

    def _redraw_traces(self) -> None:
        _redraw_traces_impl(self)

    def _add_peak_marker(self, time_ms: float, velocity_cm_s: float) -> None:
        _add_peak_marker_impl(self, time_ms, velocity_cm_s)

    def _add_interval_marker(self, end_time_ms: float, end_velocity_cm_s: float | None = None) -> None:
        _add_interval_marker_impl(self, end_time_ms, end_velocity_cm_s)

    def _add_trace_point(self, time_ms: float, velocity_cm_s: float) -> None:
        self._active_partial_points.append((float(time_ms), float(velocity_cm_s)))
        self._refresh_active_trace_graphics()

    def _refresh_active_trace_graphics(self) -> None:
        x_values = [self._axis_mapping.x_from_time_ms(point[0]) for point in self._active_partial_points]
        y_values = [self._axis_mapping.y_from_velocity_cm_s(point[1]) for point in self._active_partial_points]
        self._trace_item.setFillLevel(self._baseline_plot_y_px())
        self._trace_item.setData(x_values, y_values)

    def _extend_trace_sample(self, x_px: float, y_px: float) -> None:
        _extend_trace_sample_impl(self, x_px, y_px)

    def _close_trace_at(self, time_ms: float) -> None:
        _close_trace_at_impl(self, time_ms)

    def _emit_trace_prompt(self) -> None:
        prompt = self.trace_prompt()
        if prompt:
            self.trace_prompt_changed.emit(prompt)

    def autovti_region_prompt(self) -> str | None:
        if self._tool_mode != "autovti_region":
            return None
        from echo_personal_tool.application.localization import tr

        label = self._trace_label
        if self._autovti_start_ms is None:
            return f"{label}: {tr('doppler.autovti_click_start')}"
        return f"{label}: {tr('doppler.autovti_click_end')}"

    def _emit_autovti_prompt(self) -> None:
        prompt = self.autovti_region_prompt()
        if prompt:
            self.trace_prompt_changed.emit(prompt)

    def _baseline_plot_y_px(self) -> float:
        baseline = self._axis_mapping.baseline_plot_y()
        if baseline is not None:
            return float(baseline)
        return self._axis_mapping.plot_height * 0.5

    def _envelope_below_baseline(self, envelope: tuple[tuple[float, float], ...]) -> bool:
        """True when the auto-traced envelope sits below the baseline."""
        if not envelope:
            return False
        median_y = float(np.median([point[1] for point in envelope]))
        return median_y > self._baseline_plot_y_px()

    def _baseline_velocity_cm_s(self) -> float:
        return self._axis_mapping.velocity_cm_s_from_y(self._baseline_plot_y_px())

    def _is_near_baseline(self, y_px: float) -> bool:
        return abs(y_px - self._baseline_plot_y_px()) <= _BASELINE_CLICK_TOLERANCE_PX

    def _trace_last_point_on_baseline(self) -> bool:
        if not self._active_partial_points:
            return False
        span = self._axis_mapping.velocity_span_cm_s
        tolerance = max(1.0, span * 0.025)
        return abs(self._active_partial_points[-1][1]) < tolerance

    def _handle_trace_click(self, time_ms: float, velocity_cm_s: float, *, y_px: float) -> bool:
        return _handle_trace_click_impl(self, time_ms, velocity_cm_s, y_px=y_px)

    def _handle_autovti_click(self, x_px: float, y_px: float) -> bool:
        return _handle_autovti_click_impl(self, x_px, y_px)

    def _show_autovti_region_start(self, x_px: float) -> None:
        _show_autovti_region_start_impl(self, x_px)

    def _show_autovti_region_band(self, start_ms: float, end_ms: float) -> None:
        _show_autovti_region_band_impl(self, start_ms, end_ms)

    def _clear_autovti_region(self) -> None:
        _clear_autovti_region_impl(self)

    def _handle_mapped_click(
        self,
        time_ms: float,
        velocity_cm_s: float,
        *,
        x_px: float | None = None,
        y_px: float | None = None,
    ) -> bool:
        return _handle_mapped_click_impl(self, time_ms, velocity_cm_s, x_px=x_px, y_px=y_px)
