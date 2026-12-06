"""Assembling the contour and caliper owners (extracted from ViewerWidget.__init__).

The second construction phase of ``ViewerWidget``: the contour drawing and
storage owner with its graphics slots and theme pens (manual / AI / model /
ghost / Simpson), the measurement and undo state, the label-picker owner,
the narrow controller providers, the armed-next chain, the viewport zoom
owner, and the drag / hover / magnetic-snap / loupe-relay slots.
"""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg
from PySide6.QtCore import Qt

from echo_personal_tool.presentation import dark_theme
from echo_personal_tool.presentation.viewer.armed_next import ArmedNextChain
from echo_personal_tool.presentation.viewer.contours import ViewerContours
from echo_personal_tool.presentation.viewer.controller_providers import (
    init_controller_providers,
)
from echo_personal_tool.presentation.viewer.frame_overlay import FrameOverlayModel
from echo_personal_tool.presentation.viewer.label_picker_owner import ViewerLabelPicker
from echo_personal_tool.presentation.viewer.measurement_state import (
    initialize_measurement_state,
)
from echo_personal_tool.presentation.viewer.zoom import ViewerZoom

#: Default magnetic-snap tuning until the user preferences are applied.
MAGNETIC_SNAP_WEIGHT_THRESHOLD = 0.15
MAGNETIC_RELEASE_STRENGTH = 0.9
MAGNETIC_RELEASE_MAX_RADIAL_PX = 15.0


def build_viewer_contours_calipers(v: Any) -> None:
    """Contour owner and pens, measurement state, label picker, providers, zoom."""
    _build_contour_owner(v)
    _build_contour_pens(v)
    v._frame_overlay_model = FrameOverlayModel()
    v._pending_viewer_state = None
    initialize_measurement_state(v)
    # A4: the naming popup and the caliper-label cycle live in their own
    # owner; the viewer keeps only the clinical apply path.
    v.label_picker_owner = ViewerLabelPicker(
        parent=v,
        apply_label=v._apply_picked_label,
        can_cycle_label=lambda: not v._caliper_repeat_mode,
        cardiac_provider=v._header_cardiac_context,
    )
    init_controller_providers(v)
    #: The second half of a paired tool armed for the *next click* (the chain
    #: resolves on the click: scrolling cancels a running tool, ТЗ 2026-10-23
    #: п. 2) and the ``(frame, clip)`` it was armed on — item 13: a click on the
    #: ED-contour frame stays a click instead of starting ES there.
    #: State and transitions live in ``viewer.armed_next.ArmedNextChain``.
    v._armed_next_chain = ArmedNextChain()
    v._syncing_state = False
    #: Viewport mode/factor and the loupe state live in one owner; the
    #: widget keeps only public delegate methods for callers/tests.
    v.zoom = ViewerZoom(
        graphics=v._graphics,
        view=v._view,
        frame_provider=lambda: v._current_frame,
        set_hint=v.set_hint,
        refresh_cursor=v._apply_viewport_cursor,
    )
    _init_drag_and_snap_slots(v)


def _build_contour_owner(v: Any) -> None:
    # A5: one owner for drawing/storage state; only graphics items stay here.
    v.contour_state = ViewerContours()
    v._contour_items = []
    v._contour_nodes = []
    # the radial-menu controller the window attaches; the viewer
    # only forwards the three gesture entry points (QH-3 rule).
    v.radial_controller = None
    v._ghost_neighbor_index = 0
    v._ghost_items = []
    v._contour_ma_items = []
    v._contour_simpson_items = []


def _build_contour_pens(v: Any) -> None:
    tokens = dark_theme.get_theme_tokens()
    dash, dot = Qt.PenStyle.DashLine, Qt.PenStyle.DotLine
    v._contour_pen_manual = pg.mkPen(tokens["overlay.contour.manual"], width=2)
    v._contour_pen_ai = pg.mkPen(tokens["overlay.contour.auto"], width=2)
    v._contour_pen_ai_pending = pg.mkPen(tokens["overlay.contour.auto"], width=2, style=dash)
    v._contour_pen_model = pg.mkPen(tokens["overlay.contour.model"], width=2)
    v._contour_pen_ma = pg.mkPen(tokens["overlay.contour.manual"], width=1, style=dash)
    # Ghost overlay pens (temporal fusion).
    v._contour_pen_ghost_center = pg.mkPen(tokens["overlay.contour.auto"], width=1, style=dash)
    v._contour_pen_ghost_neighbor = pg.mkPen(tokens["overlay.label"], width=1, style=dot)
    v._contour_pen_simpson = pg.mkPen(tokens["overlay.caliper"], width=1, style=dash)


def _init_drag_and_snap_slots(v: Any) -> None:
    v._is_color_frame = False
    v._window_level_enabled = True
    v._drag_session = None
    v._zone_drag_active = False
    v._drag_overlay_contour_index = None
    v._last_drag_apply_pos = None
    v._caliper_line_width = 2.0
    v._magnetic_snap_weight_threshold = MAGNETIC_SNAP_WEIGHT_THRESHOLD
    v._magnetic_snap_release_strength = MAGNETIC_RELEASE_STRENGTH
    v._magnetic_snap_release_max_radial_px = MAGNETIC_RELEASE_MAX_RADIAL_PX
    v._show_crosshair = True
    # Issue 420: the magnifier has exactly one owner — `_magnifier_controller`,
    # built with the overlays.  enabled/zoom/radius/linear-persistent, the
    # transient held/persistent flags, reduce-motion and the lens itself live
    # there; this widget only translates Qt events into controller calls.
    v._loupe_key_relay = None
    v.destroyed.connect(v._remove_loupe_key_relay)
    v._show_panel_frames = False
    v._panel_frame_items = []
