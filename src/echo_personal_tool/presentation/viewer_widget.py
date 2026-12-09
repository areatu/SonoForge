"""2D image viewer using PyQtGraph."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Literal

import pyqtgraph as pg
from PySide6.QtCore import QEvent, QObject, QTimer, Signal
from PySide6.QtGui import QPen

# Kept importable for the save-image test surface (patch.object(QMessageBox, ...)).
from PySide6.QtWidgets import (
    QInputDialog,  # noqa: F401  # ISSSONO-keep: historical patch point of the dialog characterization tests
    QLabel,
    QMessageBox,  # noqa: F401  # ISSSONO-keep
    QSizePolicy,
    QWidget,
)

from echo_personal_tool.application.contour_calibration import spacing_for_points as spacing_for_points
from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.application.measurement_undo_redo import UndoRedoManager
from echo_personal_tool.domain.models.frame_panels import FramePanelLayout
from echo_personal_tool.domain.models.linear_measurement import (
    LinearMeasurement,
)
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.domain.services.mbs_lite_service import (  # noqa: F401  # ISSSONO-keep: historical patch point of the landmark characterization tests
    fit_contour_from_landmarks,
)
from echo_personal_tool.presentation.anonymization_filter import AnonymizationFilter
from echo_personal_tool.presentation.ecg_strip_widget import EcgStripWidget
from echo_personal_tool.presentation.viewer.armed_next import ArmedNextChain
from echo_personal_tool.presentation.viewer.calibration_press import CalibrationPressController
from echo_personal_tool.presentation.viewer.compare_press import (
    ComparisonPressController,
)
from echo_personal_tool.presentation.viewer.context import (
    ViewerContext,
)
from echo_personal_tool.presentation.viewer.contours import ContourStateAttribute, ViewerContours
from echo_personal_tool.presentation.viewer.debug_overlay import DebugOverlayController
from echo_personal_tool.presentation.viewer.display import ViewerDisplay
from echo_personal_tool.presentation.viewer.doppler_controller import (
    DopplerController,
)
from echo_personal_tool.presentation.viewer.event_dispatch import dispatch_graphics_event

# The calibration overlay keys are defined next to the overlay model; they are
# re-exported here for the historical test import.
from echo_personal_tool.presentation.viewer.frame_overlay import (
    CALIBRATION_PROMPT_OVERLAY_KEY as CALIBRATION_PROMPT_OVERLAY_KEY,
)
from echo_personal_tool.presentation.viewer.frame_overlay import (
    CALIBRATION_SUCCESS_OVERLAY_KEY as CALIBRATION_SUCCESS_OVERLAY_KEY,
)
from echo_personal_tool.presentation.viewer.frame_overlay import FrameOverlayModel
from echo_personal_tool.presentation.viewer.graphics_items import (
    ContourViewBox,
    ResultsOverlayLabel,
    _ComparisonState,
    _ContourNodeItem,
    _LoupeKeyRelay,
)
from echo_personal_tool.presentation.viewer.image_export import ExportController
from echo_personal_tool.presentation.viewer.init_contours_calipers import build_viewer_contours_calipers
from echo_personal_tool.presentation.viewer.init_overlays_transport import build_viewer_overlays_transport
from echo_personal_tool.presentation.viewer.init_scene import build_viewer_scene
from echo_personal_tool.presentation.viewer.keyboard_dispatch import KeyboardDispatcher
from echo_personal_tool.presentation.viewer.label_picker_owner import ViewerLabelPicker
from echo_personal_tool.presentation.viewer.loupe_key_relay import (
    install_loupe_key_relay,
)
from echo_personal_tool.presentation.viewer.magnifier_controller import MagnifierController
from echo_personal_tool.presentation.viewer.mmode_controller import (
    MModeController,
)
from echo_personal_tool.presentation.viewer.overlay_controller import (
    ResultsOverlayController,
    TagsOverlayController,
)
from echo_personal_tool.presentation.viewer.overlay_labels import (
    position_view_badge,
)
from echo_personal_tool.presentation.viewer.phase_annotation import PhaseAnnotationController
from echo_personal_tool.presentation.viewer.pixel_pool import PixelPool
from echo_personal_tool.presentation.viewer.ste_overlay import SteOverlayController
from echo_personal_tool.presentation.viewer.transport import ViewerTransport
from echo_personal_tool.presentation.viewer.user_preferences import (
    _results_overlay_style as _results_overlay_style,
)
from echo_personal_tool.presentation.viewer.vessel_tools import VesselToolsController
from echo_personal_tool.presentation.viewer.zoom import ViewerZoom

if TYPE_CHECKING:
    from echo_personal_tool.presentation.speckle_overlay import SpeckleOverlay
    from echo_personal_tool.presentation.ste_sensitivity_overlay import SteSensitivityOverlay
    from echo_personal_tool.presentation.vessel_sensitivity_overlay import VesselSensitivityOverlay

from echo_personal_tool.presentation.viewer.mixins.contour_editing import ViewerContourEditingMixin
from echo_personal_tool.presentation.viewer.mixins.contours import ViewerContoursMixin
from echo_personal_tool.presentation.viewer.mixins.display import ViewerDisplayMixin
from echo_personal_tool.presentation.viewer.mixins.drag import ViewerDragMixin
from echo_personal_tool.presentation.viewer.mixins.input import ViewerInputMixin
from echo_personal_tool.presentation.viewer.mixins.interaction import ViewerInteractionMixin
from echo_personal_tool.presentation.viewer.mixins.measurement import ViewerMeasurementMixin
from echo_personal_tool.presentation.viewer.mixins.tools import ViewerToolsMixin

logger = logging.getLogger(__name__)


class ViewerWidget(
    ViewerInteractionMixin,
    ViewerDisplayMixin,
    ViewerToolsMixin,
    ViewerContoursMixin,
    ViewerContourEditingMixin,
    ViewerDragMixin,
    ViewerMeasurementMixin,
    ViewerInputMixin,
    QWidget,
):
    """Display a frame with playback controls and window/level sliders."""

    play_pause_requested = Signal()
    frame_selected = Signal(int)
    scroll_frame_selected = Signal(int)
    contour_completed = Signal(object)
    contour_landmark_rejected = Signal(str)
    contours_changed = Signal(object)
    linear_measurements_changed = Signal(object)
    linear_caliper_sequence_completed = Signal()
    calibration_completed = Signal(object)
    doppler_markers_changed = Signal(object)
    spectral_calibration_completed = Signal(object)
    doppler_calibration_changed = Signal(object)
    doppler_frame_changing = Signal(int, object)
    doppler_frame_changed = Signal(int)
    vessel_accept_requested = Signal(object)
    mmode_calibration_changed = Signal(object)
    mmode_time_calibration_completed = Signal(object)
    results_overlay_position_changed = Signal(float, float)
    results_overlay_parameter_clicked = Signal(str)
    gold_export_requested = Signal(str, int, str)  # phase, frame_index, chamber
    mmode_column_ready = Signal(object, object)  # (column: np.ndarray, frame_index: int)
    mmode_line_completed = Signal(object, object)  # (start: tuple, end: tuple)

    context_calibration_bmode_requested = Signal()
    context_doppler_calibration_requested = Signal()
    context_properties_requested = Signal()
    context_reset_requested = Signal()
    #: Double-click on the transport's «FPS: …» — retime the current clip.
    fps_override_requested = Signal()
    loop_in_requested = Signal()
    loop_out_requested = Signal()
    loop_toggle_requested = Signal()
    loop_bound_changed, loop_clear_requested = Signal(str, int), Signal()

    # A5: contour drawing/storage state lives in ``contour_state``.  These
    # descriptors keep the reviewed private names readable for ViewerContract
    # and tests without storing a second copy on the widget.
    _stored_contours = ContourStateAttribute("stored")
    _contours = ContourStateAttribute("visible")
    _active_arc_points = ContourStateAttribute("active_arc_points")
    _freehand_recording = ContourStateAttribute("freehand_recording")
    _freehand_points = ContourStateAttribute("freehand_points")
    _freehand_open_arc = ContourStateAttribute("freehand_open_arc")
    _contour_mode_active = ContourStateAttribute("mode_active")
    _contour_mode_kind = ContourStateAttribute("mode_kind")
    _contour_stage = ContourStateAttribute("stage")
    _active_contour_phase = ContourStateAttribute("active_phase")
    _active_contour_view = ContourStateAttribute("active_view")
    _active_contour_chamber = ContourStateAttribute("active_chamber")
    _active_mitral_septal = ContourStateAttribute("active_mitral_septal")
    _active_mitral_annulus = ContourStateAttribute("active_mitral_annulus")
    _active_apex_landmark = ContourStateAttribute("active_apex_landmark")
    _last_contour_click_ms = ContourStateAttribute("last_click_ms")
    _last_contour_click_screen = ContourStateAttribute("last_click_screen")
    _last_contour_point_screen = ContourStateAttribute("last_point_screen")
    _first_contour_point_screen = ContourStateAttribute("first_point_screen")
    _area_tool_mode = ContourStateAttribute("area_tool_mode")
    _lv_contour_input = ContourStateAttribute("lv_input")
    _atrial_contour_input = ContourStateAttribute("atrial_input")

    #: Transport/phase-annotation owners are constructed in
    #: ``viewer.transport.build_cine_transport``; declared here so the rest of
    #: the class still type-checks against their concrete types.
    transport: ViewerTransport
    _phase_annotation: PhaseAnnotationController

    #: Controller slots initialised in
    #: ``viewer.controller_providers.init_controller_providers``.
    _keyboard_dispatcher: KeyboardDispatcher
    _compare_press_controller: ComparisonPressController
    _calibration_press_controller: CalibrationPressController
    _vessel_tools_controller: VesselToolsController
    _export_controller: ExportController

    #: Measurement/undo slots initialised in
    #: ``viewer.measurement_state.initialize_measurement_state``.
    _stored_linear_measurements: dict[tuple[str, int], LinearMeasurement]
    _persistent_linear_graphics: list[tuple[pg.PlotDataItem, pg.ScatterPlotItem]]
    _active_caliper_label_item: pg.TextItem | None
    _persistent_caliper_label_items: list[pg.TextItem]
    _caliper_sequence: list[str]
    _caliper_sequence_size: int
    _caliper_unchained_sequence: bool
    _last_caliper_sequence_labels: tuple[str, ...]
    _undo_redo: UndoRedoManager
    _caliper_drag_active: bool
    _caliper_drag_key: tuple[str, int] | None
    _caliper_drag_node: int | None
    _caliper_drag_original: LinearMeasurement | None
    _caliper_drag_persistent_items: list | None
    _selected_caliper_key: tuple[str, int] | None

    #: Scene slots assembled in ``viewer.init_scene.build_viewer_scene``.
    _graphics: pg.GraphicsLayoutWidget
    _view: ContourViewBox
    _image_item: pg.ImageItem
    doppler: DopplerController
    mmode: MModeController
    _speckle_overlay: SpeckleOverlay
    _ste_overlay_controller: SteOverlayController
    _ste_sensitivity: SteSensitivityOverlay
    _vessel_sensitivity: VesselSensitivityOverlay
    _vessel_direction: str | None
    _vessel_site_label: str
    _vessel_current_preset: str
    _crosshair_h_item: pg.PlotDataItem | None
    _crosshair_v_item: pg.PlotDataItem | None
    _last_view_cursor_xy: tuple[float, float] | None
    _vertical_caliper_labels: set[str]
    _horizontal_time_caliper_labels: frozenset[str]
    _pixel_pool: PixelPool
    _current_state: ViewerState | None
    _linear_caliper_line_item: pg.PlotDataItem | None
    _linear_caliper_marker_item: pg.ScatterPlotItem | None
    _calibration_line_item: pg.PlotDataItem | None
    _calibration_marker_item: pg.ScatterPlotItem | None
    _calibration_h_guide_start_item: pg.PlotDataItem | None
    _calibration_h_guide_end_item: pg.PlotDataItem | None
    _depth_tick_y_positions: list[float]
    _calibration_tick_snap_enabled: bool
    _calibration_tick_snap_radius_px: float

    #: Contour/caliper slots assembled in
    #: ``viewer.init_contours_calipers.build_viewer_contours_calipers``.
    contour_state: ViewerContours
    _contour_items: list[pg.PlotDataItem]
    _contour_nodes: list[list[_ContourNodeItem]]
    radial_controller: Any
    _contour_pen_manual: QPen
    _contour_pen_ai: QPen
    _contour_pen_ai_pending: QPen
    _contour_pen_model: QPen
    _contour_pen_ma: QPen
    _contour_pen_ghost_center: QPen
    _contour_pen_ghost_neighbor: QPen
    _contour_pen_simpson: QPen
    _ghost_neighbor_index: int
    _ghost_items: list[pg.PlotDataItem]
    _contour_ma_items: list[pg.PlotDataItem | None]
    _contour_simpson_items: list[pg.PlotDataItem]
    _frame_overlay_model: FrameOverlayModel
    _pending_viewer_state: ViewerState | None
    label_picker_owner: ViewerLabelPicker
    _armed_next_chain: ArmedNextChain
    _syncing_state: bool
    zoom: ViewerZoom
    _is_color_frame: bool
    _window_level_enabled: bool
    _drag_session: tuple[int, float, float, int, int] | None
    _zone_drag_active: bool
    _drag_overlay_contour_index: int | None
    _last_drag_apply_pos: tuple[float, float] | None
    _caliper_line_width: float
    _magnetic_snap_weight_threshold: float
    _magnetic_snap_release_strength: float
    _magnetic_snap_release_max_radial_px: float
    _show_crosshair: bool
    _loupe_key_relay: _LoupeKeyRelay | None
    _show_panel_frames: bool
    _panel_frame_items: list[pg.PlotDataItem]

    #: Overlay/transport slots assembled in
    #: ``viewer.init_overlays_transport.build_viewer_overlays_transport``.
    _phi_filter: AnonymizationFilter
    _overlay_label: QLabel
    _results_overlay_label: ResultsOverlayLabel
    _view_badge: QWidget | None
    _positioning_view_badge: bool
    _viewer_context: ViewerContext
    _generation: int
    _viewer_context_generation: int
    _results_overlay_controller: ResultsOverlayController
    tags_overlay: TagsOverlayController
    _magnifier_controller: MagnifierController
    debug_overlay: DebugOverlayController
    _all_qh3_controllers: list[QObject]
    _measurement_label: QLabel
    display: ViewerDisplay
    _ecg_strip: EcgStripWidget
    _hint_bar: QLabel

    def __init__(self, parent: QWidget | None = None, *, loop_controls: bool = True) -> None:
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        # The widget's own mutable tool state: flags the facade methods below
        # reassign.  Widgets, controllers and graphics slots are assembled by
        # the phase builders and declared as slot annotations on the class.
        self._image_smooth = True
        self._speckle_result = None
        self._calibration_kind: Literal["depth", "spectral", "doppler_velocity", "mmode_time", "mmode_depth"] | None = (
            None
        )
        self._frame_panel_layout: FramePanelLayout | None = None
        self._frame_panels_from_dicom = False
        self._linear_caliper_active = False
        self._linear_caliper_start: tuple[float, float] | None = None
        # Generic caliper stays armed after each measurement (scanner-like UX):
        # click-click → result, next click-click → new DistN measurement.
        self._caliper_repeat_mode = False
        self._comparison_state = _ComparisonState()
        self._calibration_active = False
        self._calibration_x = 0.0
        self._calibration_start_y: float | None = None
        self._auto_calibration_succeeded: bool = False
        self._calibration_ok_timer: QTimer | None = None
        self._dist_serial = 1
        self._active_contour_item: pg.PlotDataItem | None = None
        self._active_ma_chord_item: pg.PlotDataItem | None = None
        self._ghost_mode: str = "off"  # off | center | neighbor
        self._protocol_active: bool = False
        self._protocol_active_provider: Callable[[], bool] | None = None
        self._hover_contour_index: int | None = None
        self._hover_tier: int | None = None
        self._hover_grab_index: int | None = None
        self._magnetic_snap_enabled = True
        self._despeckle_enabled = False
        self._show_caliper_labels_on_frame = True
        self._show_caliper_inline_labels = False
        self._length_display_unit = "mm"
        self._tenth_mm_precision = True
        self._vessel_measurement_mode = False
        build_viewer_scene(self)
        build_viewer_contours_calipers(self)
        build_viewer_overlays_transport(self, loop_controls=loop_controls)

    def showEvent(self, event) -> None:
        # Z must reach the loupe even when focus sits on the gallery or the tool panel.
        install_loupe_key_relay(self)
        # Item 6 of the 2026-11-17 list: the very first Z press froze the app on
        # Windows 10 for seconds, because that keystroke paid for imports, the
        # SVG cursor and the first translucent widget of the process.  The
        # controller now builds them in an idle slice instead; it owns the
        # one-shot flag, so the widget grows no new state.
        self._magnifier_controller.schedule_warmup()
        super().showEvent(event)
        self._position_overlay_labels(reposition_results=True)

    def hideEvent(self, event) -> None:
        self._remove_loupe_key_relay()
        super().hideEvent(event)

    def eventFilter(self, watched, event) -> bool:
        badge = getattr(self, "_view_badge", None)
        if badge is not None and watched is badge and event.type() in (QEvent.Type.Show, QEvent.Type.Resize):
            position_view_badge(self)
            return False
        if not hasattr(self, "_graphics") or self._graphics is None:
            return super().eventFilter(watched, event)
        graphics_target = watched is self._graphics or watched is self._graphics.viewport()
        if graphics_target and dispatch_graphics_event(self, watched, event):
            return True
        return super().eventFilter(watched, event)

    # -- Magnifier loupe (variant B: offset, hold-Z) -------------------------

    @_prof
    def wheelEvent(self, event) -> None:
        if self._handle_wheel(event):
            event.accept()
        else:
            super().wheelEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_overlay_labels(reposition_results=True)
        self.doppler.reposition_manual_calibration_hint()

    overlay_view = property(lambda self: self._view)

    # ── Vessel stenosis tools ───────────────────────────────────────

    # NOTE: Do NOT emit mmode_line_completed here — it triggers expensive
    # recalculate_from_frames on every mouse-move. Only emit on drag end.

    # ── Undo/redo (S2-04) ───────────────────────────────────────────

    # ── «лупа»: click-to-zoom tool of the tool row ───────────────────────

    # ── Ghost overlays (temporal fusion) ──────────────────────────────────

    # ── Contour click tracking / finish gesture ────────────────────

    # ── Label picker after free measurement (TP-4, spec §4.4) ──────

    # ── Caliper node drag (endpoint correction) ────────────────────

    @_prof
    def keyPressEvent(self, event) -> None:
        if self._keyboard_dispatcher.press(event):
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if self._keyboard_dispatcher.release(event):
            return
        super().keyReleaseEvent(event)
