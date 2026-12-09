"""Assembling the viewer scene (extracted from ViewerWidget.__init__).

The first construction phase of ``ViewerWidget``: the PyQtGraph graphics
widget with its aspect-locked :class:`ContourViewBox` and the image item,
the Doppler and M-mode controllers (the widget re-emits their signals), the
speckle / STE-sensitivity / vessel-sensitivity overlays, the crosshair and
on-screen pixel pool, and the graphics slots of the linear and calibration
calipers.  The widget's own mutable tool flags stay inline in ``__init__``;
everything built here is declared as a slot annotation on the class.
"""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSizePolicy

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.viewer.doppler_controller import DopplerController
from echo_personal_tool.presentation.viewer.graphics_items import ContourViewBox
from echo_personal_tool.presentation.viewer.mmode_controller import MModeController
from echo_personal_tool.presentation.viewer.pixel_pool import PixelPool
from echo_personal_tool.presentation.viewer.ports import build_doppler_port, build_mmode_port
from echo_personal_tool.presentation.viewer.ste_overlay import SteOverlayController

#: Caliper labels measured along the image vertical / the time axis.
VERTICAL_CALIPER_LABELS = frozenset({"TAPSE", "M-mode", "IVC-EXP", "IVC-INSP"})
HORIZONTAL_TIME_CALIPER_LABELS = frozenset({"Time"})


def build_viewer_scene(v: Any) -> None:
    """Graphics view, image item and the Doppler / M-mode / overlay owners."""
    _build_graphics(v)
    _build_doppler(v)
    _build_strain_and_vessel_overlays(v)
    _build_mmode(v)
    _init_caliper_graphics_slots(v)


def _build_graphics(v: Any) -> None:
    v._graphics = pg.GraphicsLayoutWidget()
    v._graphics.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
    v._view = ContourViewBox(lockAspect=True, invertY=True)
    v._graphics.ci.addItem(v._view)
    # GraphicsLayout adds a z=1000 border rectangle around every cell. Its
    # default mouse acceptance obscures interactive items inside the ViewBox.
    for border in v._graphics.ci.itemBorders.values():
        border.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
    v._view.set_viewer_widget(v)
    scene = v._view.scene()
    if scene is not None:
        scene.sigMouseMoved.connect(v._on_scene_mouse_moved)
    v._image_item = pg.ImageItem(axisOrder="row-major")
    v._image_item.setAutoDownsample(False)
    v._image_item.setOpts(smooth=True)
    v._view.addItem(v._image_item)


def _build_doppler(v: Any) -> None:
    # Spectral Doppler calibration, mode, auto-detect and overlay tools
    # (issue 420): owned by DopplerController; the widget re-emits its signals.
    v.doppler = DopplerController(build_doppler_port(v), eager_overlay=True, parent=v)
    v.doppler.markers_changed.connect(v.doppler_markers_changed)
    v.doppler.calibration_changed.connect(v.doppler_calibration_changed)
    v.doppler.spectral_calibration_completed.connect(v.spectral_calibration_completed)
    v.doppler.frame_changing.connect(v.doppler_frame_changing)
    v.doppler.frame_changed.connect(v.doppler_frame_changed)


def _build_strain_and_vessel_overlays(v: Any) -> None:
    from echo_personal_tool.presentation.speckle_overlay import SpeckleOverlay
    from echo_personal_tool.presentation.ste_sensitivity_overlay import SteSensitivityOverlay
    from echo_personal_tool.presentation.vessel_sensitivity_overlay import VesselSensitivityOverlay

    v._speckle_overlay = SpeckleOverlay(v._view, v)
    v._speckle_overlay.hide()
    #: STE overlay decisions and re-smoothing math (``viewer.ste_overlay``).
    v._ste_overlay_controller = SteOverlayController(
        sink=v._speckle_overlay,
        frame_provider=v._current_frame_index,
        tr_func=tr,
    )
    v._ste_sensitivity = SteSensitivityOverlay(v)
    v._ste_sensitivity.smoothness_changed.connect(v._on_ste_smoothness_changed)
    v._vessel_sensitivity = VesselSensitivityOverlay(v)
    v._vessel_sensitivity.preset_changed.connect(lambda preset: v._vessel_tools_controller.on_preset_changed(preset))
    v._vessel_direction = None
    v._vessel_site_label = ""
    v._vessel_current_preset = "normal"


def _build_mmode(v: Any) -> None:
    # M-mode calibration, scan line and frame calipers (issue 479): the
    # controller owns that state; the widget re-emits its signals.
    v.mmode = MModeController(build_mmode_port(v), parent=v)
    v.mmode.calibration_changed.connect(v.mmode_calibration_changed)
    v.mmode.time_calibration_completed.connect(v.mmode_time_calibration_completed)
    v.mmode.line_completed.connect(v.mmode_line_completed)


def _init_caliper_graphics_slots(v: Any) -> None:
    v._crosshair_h_item = None
    v._crosshair_v_item = None
    v._last_view_cursor_xy = None
    v._vertical_caliper_labels = set(VERTICAL_CALIPER_LABELS)
    v._horizontal_time_caliper_labels = HORIZONTAL_TIME_CALIPER_LABELS
    #: On-screen pixels and display-mode memory (``viewer.pixel_pool``).
    v._pixel_pool = PixelPool()
    v._current_state = None
    v._linear_caliper_line_item = None
    v._linear_caliper_marker_item = None
    v._calibration_line_item = None
    v._calibration_marker_item = None
    v._calibration_h_guide_start_item = None
    v._calibration_h_guide_end_item = None
    v._depth_tick_y_positions = []
    v._calibration_tick_snap_enabled = True
    v._calibration_tick_snap_radius_px = 8.0
