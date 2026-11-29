"""The Esc / tool-switch cascade and crosshair reset (extracted from ViewerWidget).

Cancelling must leave no half-finished step alive behind the next tool: the
armed loupe, the pending paired step, a dragged caliper node, an M-mode ROI,
a Doppler calibration, an armed-but-undrawn contour or the calibration
caliper.  The order is fixed by precedence — whatever is *actively mid-step*
wins over the passive leftovers — and every branch that consumed the event
returns early so at most one reset runs.  A tool switch must also not leave
the previous tool's prompt in the hint strip (e.g. the Doppler «AV VTI» hint
sticking after selecting a contour).
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.presentation.viewer.graphics_items import _ComparisonState


def clear_crosshair(v: Any) -> None:
    """Hide both crosshair guide lines (empty data, the items stay alive)."""
    if v._crosshair_h_item is not None:
        v._crosshair_h_item.setData([], [])
    if v._crosshair_v_item is not None:
        v._crosshair_v_item.setData([], [])


def cancel_active_tool(v: Any) -> None:
    """Stop whatever tool is mid-step and clear the leftover tool state."""
    if v.zoom.loupe_active:
        v.set_zoom_loupe_active(False)
    v._armed_next_chain.clear()
    v.dismiss_label_picker()
    v.set_hint("")
    if v._caliper_drag_active:
        v._finish_caliper_node_drag(cancel=True)
        return
    if v.mmode.cancel_roi_step():
        v._clear_crosshair()
        return
    if v.doppler.cancel_calibration_step():
        return
    if v.doppler.cancel_active_tool():
        return
    if v._active_contour_item is not None or v.contour_state.mode_active:
        # A contour mode armed but *not yet drawn* (no node placed) used to
        # survive Esc: the drawing item was None, so every branch fell
        # through and the mode stayed on, leaving the «Контур» button lit
        # forever (item 3 of the 2026-10-23 list).
        v._clear_active_contour_drawing()
        return
    if v._calibration_active:
        v._clear_calibration_caliper()
        v._clear_crosshair()
        return
    v._clear_linear_caliper()
    v._clear_crosshair()
    v._comparison_state = _ComparisonState()
