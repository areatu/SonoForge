"""Assembling the overlays and the transport (extracted from ViewerWidget.__init__).

The last construction phase of ``ViewerWidget``: the PHI filter, the Qt
overlay labels over the image (notice, results box, view badge slot), the
owner-scoped overlay / magnifier / debug controllers sharing the generation-scoped context, the
loop controls, the window/level display owner and the cine transport, and
finally the widget layout (graphics, ECG strip, transport bar), the hint
strip in the viewport letterbox and the graphics event filters.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QGraphicsView, QLabel, QVBoxLayout

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.anonymization_filter import AnonymizationFilter
from echo_personal_tool.presentation.ecg_strip_widget import EcgStripWidget
from echo_personal_tool.presentation.loop_controls import attach_loop_controls
from echo_personal_tool.presentation.viewer.context import ViewerContext
from echo_personal_tool.presentation.viewer.debug_overlay import DebugOverlayController
from echo_personal_tool.presentation.viewer.display import ViewerDisplay
from echo_personal_tool.presentation.viewer.graphics_items import ResultsOverlayLabel
from echo_personal_tool.presentation.viewer.magnifier_controller import MagnifierController
from echo_personal_tool.presentation.viewer.overlay_controller import (
    ResultsOverlayController,
    TagsOverlayController,
)
from echo_personal_tool.presentation.viewer.overlay_styles import DEFAULT_OVERLAY_STYLE, hint_bar_style
from echo_personal_tool.presentation.viewer.transport import build_cine_transport
from echo_personal_tool.presentation.viewer.user_preferences import _results_overlay_style

#: Height (px) of the tool-hint strip drawn in the viewport letterbox.
HINT_BAR_HEIGHT = 30


def build_viewer_overlays_transport(v: Any, *, loop_controls: bool) -> None:
    """Overlay labels and controllers, display, transport, layout and filters."""
    # Burned-in PHI (name/ID/date) is masked before anything else sees the
    # frame, so calibration, M-mode and export all work on masked pixels.
    v._phi_filter = AnonymizationFilter(enabled=True)
    _build_overlay_labels(v)
    _build_owner_controllers(v)
    attach_loop_controls(v, enabled=loop_controls)
    v._measurement_label = QLabel(f"{v._current_caliper_label()}: —", v)
    v._measurement_label.hide()
    v.display = ViewerDisplay(
        parent=v,
        frame_provider=lambda: v._current_frame,
        enabled_provider=lambda: v._window_level_enabled,
        color_source_provider=lambda: v._color_source_rgb,
        color_active_provider=lambda: v._color_display_active,
        image_item=v._image_item,
        invalidate_edge_map=v._invalidate_edge_map_cache,
        display_provider=lambda: getattr(v._current_instance_metadata(), "display", None),
    )
    # The whole transport lives in one widget so the focus view (UI-6) can
    # hide it and show its floating cine plate instead — without touching
    # the timeline, the frame cache or any playback state.
    build_cine_transport(v)
    _assemble_layout(v)
    _install_graphics_filters(v)


def _build_overlay_labels(v: Any) -> None:
    v._overlay_label = QLabel(v)
    v._overlay_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    v._overlay_label.setStyleSheet(DEFAULT_OVERLAY_STYLE)
    v._overlay_label.hide()

    label = ResultsOverlayLabel(v)
    v._results_overlay_label = label
    label.setAccessibleName(tr("a11y.results_overlay"))
    label.setAccessibleDescription(tr("a11y.results_overlay_desc"))
    label.setStyleSheet(_results_overlay_style(20, 0.70))
    label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    label.position_changed.connect(v.results_overlay_position_changed.emit)
    label.clear_requested.connect(v._on_results_overlay_clear)
    label.hide_requested.connect(v._on_results_overlay_hide)
    label.reset_position_requested.connect(v._on_results_overlay_reset_position)
    label.pin_toggled.connect(v._on_results_overlay_pin_toggled)
    label.parameter_clicked.connect(v.results_overlay_parameter_clicked.emit)
    label.hide()

    # View-recognition badge lives over the image, not in the system bar:
    # the label is feedback about the clip on screen, so it belongs to it.
    v._view_badge = None
    v._positioning_view_badge = False


def _build_owner_controllers(v: Any) -> None:
    # ── QH-3 composition pilot (overlay / magnifier / context) ──────────
    # ViewerWidget stays the Qt facade; logic lives in small owner-scoped
    # controllers. Overlay widgets remain children of the viewer for Qt
    # lifetime and geometry, while each controller owns its workflow.
    def graphics_geometry() -> Any:
        return v._graphics.geometry() if hasattr(v, "_graphics") else None

    v._viewer_context = ViewerContext()
    v._generation = 0
    v._viewer_context_generation = 0
    v._results_overlay_controller = ResultsOverlayController(v._results_overlay_label, graphics_geometry, parent=v)
    v.tags_overlay = TagsOverlayController(
        v,
        graphics_geometry,
        lambda: getattr(v._current_instance_metadata(), "path", None),
    )
    v._magnifier_controller = MagnifierController(
        parent=v,
        lens_factory=v._create_magnifier_lens,
        geometry_provider=graphics_geometry,
        cursor_provider=lambda: v._scene_pos_under_cursor() if hasattr(v, "_scene_pos_under_cursor") else None,
    )
    v.debug_overlay = DebugOverlayController(
        parent=v,
        view=v._view,
        frame_provider=lambda: v._current_frame,
        state_provider=lambda: v._current_state,
        graphics_provider=lambda: v._graphics,
        roi_provider=v._get_last_segment_roi,
    )
    # Live owner-scoped controllers share the generation-scoped context (S-02, S-05).
    v._all_qh3_controllers = [
        v._results_overlay_controller,
        v.tags_overlay,
        v._magnifier_controller,
        v.debug_overlay,
    ]


def _assemble_layout(v: Any) -> None:
    layout = QVBoxLayout(v)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(v._graphics, stretch=1)
    # ECG strip (shown when Doppler is active)
    v._ecg_strip = EcgStripWidget()
    v._ecg_strip.hide()
    layout.addWidget(v._ecg_strip)
    # PR-UI: the tool prompt is drawn inside the viewport's unused black
    # letterbox (the strip under the aspect-locked image) instead of a
    # separate row above the timeline. Larger font, black background; the
    # overlay is transparent to mouse so it never steals viewer input.
    v._hint_bar = QLabel("", v._graphics.viewport())
    v._hint_bar.setObjectName("viewerHintBar")
    v._hint_bar.setWordWrap(True)
    v._hint_bar.setStyleSheet(hint_bar_style())
    v._hint_bar.setFixedHeight(HINT_BAR_HEIGHT)
    v._hint_bar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
    v._hint_bar.hide()
    layout.addWidget(v.transport.bar)


def _install_graphics_filters(v: Any) -> None:
    graphics = v._graphics
    graphics.setMouseTracking(True)
    graphics.setViewportUpdateMode(QGraphicsView.ViewportUpdateMode.SmartViewportUpdate)
    graphics.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    graphics.installEventFilter(v)
    viewport = graphics.viewport()
    if viewport is not None:
        viewport.setMouseTracking(True)
        viewport.installEventFilter(v)
    graphics.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
