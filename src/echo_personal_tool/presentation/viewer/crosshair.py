"""The measurement crosshair over a Doppler/M-mode measuring zone (extracted from ViewerWidget).

While a measuring tool is active over a spectrogram/M-mode panel, the
scanner-style dashed crosshair follows the pointer inside that panel's ROI:
which panel wins is decided by tool precedence in
:func:`crosshair_panel_bounds`, the guide rides the dP/dt velocity guide
instead of the free cursor when one is active, and the lines are cleared
whenever the cursor leaves the zone (or crosshairs are switched off).
"""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg
from PySide6.QtCore import Qt

from echo_personal_tool.presentation import dark_theme
from echo_personal_tool.presentation.viewer.linear_measure import _is_generic_dist_label


def clear_crosshair(v: Any) -> None:
    """Hide both crosshair guide lines (empty data, the items stay alive)."""
    if v._crosshair_h_item is not None:
        v._crosshair_h_item.setData([], [])
    if v._crosshair_v_item is not None:
        v._crosshair_v_item.setData([], [])


def crosshair_panel_bounds(v: Any) -> Any | None:
    """The measuring-zone ROI the crosshair must stay inside, if any."""
    if v.doppler.get_tool_mode() != "none" and v.doppler.calibration_state is not None:
        return v.doppler.calibration_state.roi
    if (
        v._linear_caliper_active
        and not v._vessel_measurement_mode
        and _is_generic_dist_label(v._current_caliper_label())
    ):
        # Generic caliper over the Doppler ROI: show the scanner-style
        # crosshair so the time/velocity measuring zone is visible.
        doppler_zone = v.doppler.caliper_zone()
        if doppler_zone is not None:
            return doppler_zone
    if (
        v._linear_caliper_active
        and v._current_caliper_label() in v._vertical_caliper_labels
        and v.mmode.calibration_state is not None
    ):
        return v.mmode.calibration_state.roi
    if v._calibration_kind in {"mmode_time", "mmode_depth"}:
        if v.mmode.pending_roi is not None:
            return v.mmode.pending_roi
        if v.mmode.calibration_state is not None:
            return v.mmode.calibration_state.roi
        if v._calibration_kind == "mmode_time":
            panels = v._resolve_frame_panels()
            if panels is not None and panels.m_mode is not None:
                return panels.m_mode.bounds
    if v.doppler.cal_step is not None and v.doppler.pending_roi is not None:
        return v.doppler.pending_roi
    return None


def measurement_crosshair_active(v: Any) -> bool:
    """Whether a measuring zone is under the pointer's jurisdiction."""
    return crosshair_panel_bounds(v) is not None


def ensure_crosshair_graphics(v: Any) -> None:
    """Create the two dashed guide lines once (z=30, never mouse/hover targets)."""
    pen = pg.mkPen(dark_theme.get_theme_tokens()["overlay.label"], width=1, style=Qt.PenStyle.DashLine)
    if v._crosshair_h_item is None:
        v._crosshair_h_item = pg.PlotDataItem(pen=pen)
        v._crosshair_h_item.setZValue(30)
        v._crosshair_h_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        v._crosshair_h_item.setAcceptHoverEvents(False)
        v._view.addItem(v._crosshair_h_item)
    if v._crosshair_v_item is None:
        v._crosshair_v_item = pg.PlotDataItem(pen=pen)
        v._crosshair_v_item.setZValue(30)
        v._crosshair_v_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        v._crosshair_v_item.setAcceptHoverEvents(False)
        v._view.addItem(v._crosshair_v_item)


def update_measurement_crosshair(v: Any, x: float, y: float) -> None:
    """Move the crosshair to the pointer; cleared outside the measuring zone."""
    v._last_view_cursor_xy = (float(x), float(y))
    panel = crosshair_panel_bounds(v)
    if panel is None or not measurement_crosshair_active(v) or not panel.contains(x, y):
        clear_crosshair(v)
        return
    # The guide follows the raw pointer even when crosshairs are disabled.
    v.doppler.overlay.interval_guide.follow_cursor(y)
    if not v._show_crosshair:
        clear_crosshair(v)
        return
    # dP/dt: the interval is a duration between two known velocities, so the
    # crosshair rides the velocity guide instead of the free cursor — the
    # physician aims the *time* of the click, not its height (2026-11-17
    # list, item 1).
    guide_y = v.doppler.overlay.interval_guide.plot_y()
    if guide_y is not None:
        y = guide_y
    ensure_crosshair_graphics(v)
    assert v._crosshair_h_item is not None
    assert v._crosshair_v_item is not None
    v._crosshair_h_item.setData([panel.x0, panel.x1], [y, y])
    v._crosshair_v_item.setData([x, x], [panel.y0, panel.y1])
