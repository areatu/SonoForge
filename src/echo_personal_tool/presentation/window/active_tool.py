"""Active-tool cancellation and the armed tool-button identity."""

from __future__ import annotations

from typing import Any, cast

from echo_personal_tool.application.localization import tr


def cancel_active_tool(self: Any) -> None:
    """«Esc»: drop whatever tool is armed — and unlight its button.

    The button state is derived from the viewer, so every way out of a tool
    has to push it again, including the early returns (item 3 of the
    2026-10-23 list: the row kept a pressed button after Esc)."""
    try:
        if self._prepared_draw.structure is not None:
            self._prepared_draw.cancel()
            return
        if self._viewer.is_label_picker_visible() and self._viewer.dismiss_label_picker():
            return
        if self.protocol.escape():
            return
        if self._viewer.discard_pending_ai_contour():
            self._controller.on_contours_changed(self._viewer.contours())
            self._show_status(tr("status.ai_contour_cancelled"))
            return
        self._viewer.cancel_active_tool()
    finally:
        self._sync_tool_button_active()


def armed_tool_button(self: Any) -> str | None:
    """Which mode button is armed right now, read from the viewer itself.

    One authority (the viewer's own state) for both the pressed look of the
    row/rail and the hotkeys, so «the button does not light up when I press
    its key» cannot happen (item 3 of the 2026-10-23 list).
    """
    viewer = self._active_tool_viewer()
    if viewer is None:
        return None
    if viewer.zoom_loupe_active():
        return "zoom"
    if getattr(viewer, "is_calibration_active", False):
        return "calibration"
    if viewer.doppler.calibration_in_progress:
        return "calibration"
    doppler_mode = viewer.doppler.get_tool_mode()
    if doppler_mode == "trace":
        return "vti_trace"
    if doppler_mode == "interval":
        return "doppler_interval"
    if doppler_mode == "peak":
        return "model_contour"
    # Both are Qt properties of the viewer, not methods.
    if getattr(viewer, "is_linear_caliper_active", False):
        return "tool.caliper"  # the strip button carries the catalog id (variant В, issue 275)
    if getattr(viewer, "is_contour_mode_active", False):
        # Three contour tools share one flag on the viewer; its kind says
        # which button was pressed.  A closed contour (area / volume) has no
        # kind of its own, so the button that started it is remembered.
        kind = getattr(viewer, "_contour_mode_kind", None)
        if kind == "model":
            return "model_contour"
        if kind == "closed":
            return cast("str | None", self._last_contour_button)
        return "manual_contour"
    return None
