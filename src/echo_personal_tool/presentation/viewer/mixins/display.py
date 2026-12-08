"""Feature methods for ViewerDisplay (extracted)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QGraphicsView, QMenu, QWidget

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.user_preferences import UserPreferences, resolve_wl_values
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.domain.services.cine_phase_timeline import PhaseTimeline
from echo_personal_tool.presentation.loop_controls import LoopControls
from echo_personal_tool.presentation.viewer.caliper_pens import refresh_caliper_line_pens
from echo_personal_tool.presentation.viewer.contour_render import rebuild_contour_pens, refresh_rendered_contour_pens
from echo_personal_tool.presentation.viewer.frame_display import refresh_after_scroll, show_frame, show_frame_fast
from echo_personal_tool.presentation.viewer.frame_panels import clear_panel_frame_graphics, refresh_panel_frame_graphics
from echo_personal_tool.presentation.viewer.overlay_labels import add_view_badge
from echo_personal_tool.presentation.viewer.state_sync import apply_viewer_state
from echo_personal_tool.presentation.viewer.transport import relay_frame_selected
from echo_personal_tool.presentation.viewer.transport_state import set_transport_state
from echo_personal_tool.presentation.viewer_contract import ViewerContract


class ViewerDisplayMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _image_smooth: Any

    def reload_text(self: Any) -> None:
        self.transport.retranslate()
        self._results_overlay_label.setAccessibleName(tr("a11y.results_overlay"))
        self._results_overlay_label.setAccessibleDescription(tr("a11y.results_overlay_desc"))
        if (loop := self.findChild(LoopControls)) is not None:
            loop.reload_text()
        if self._current_state is not None:
            total = self._current_state.total_frames
            current = self._current_state.current_frame_index + 1 if total > 0 else 0
            self.transport.refresh_labels(current=current, total=total, is_playing=self._current_state.is_playing)
        else:
            self.transport.fix_play_button_width()
        self._phase_annotation.fix_caption_width()
        self.doppler.reload_text()
        self._ste_sensitivity.reload_text()

    def _relay_frame_selected(self: Any, value: int) -> None:
        """Keep the historical guard: programmatic state sync is silent."""
        relay_frame_selected(self, value)

    def _rebuild_contour_pens(self: Any, preferences: UserPreferences) -> None:
        rebuild_contour_pens(self, preferences)

    def _refresh_rendered_contour_pens(self: Any) -> None:
        refresh_rendered_contour_pens(self)

    def _caliper_pen(self: Any, color: str, *, style: Qt.PenStyle = Qt.PenStyle.SolidLine) -> Any:
        return pg.mkPen(color, width=self._caliper_line_width, style=style)

    def _refresh_caliper_line_pens(self: Any) -> None:
        refresh_caliper_line_pens(self)

    def _apply_window_level_preferences(self: Any, preferences: UserPreferences) -> None:
        window, level, dr = resolve_wl_values(preferences)
        for slider, value in (
            (self.display.window_slider, window),
            (self.display.level_slider, level),
            (self.display.dr_slider, dr),
        ):
            slider.blockSignals(True)
            slider.setValue(value)
            slider.blockSignals(False)
        self.display.update_levels()

    def _clear_panel_frame_graphics(self: Any) -> None:
        clear_panel_frame_graphics(self)

    def _refresh_panel_frame_graphics(self: Any) -> None:
        refresh_panel_frame_graphics(self)

    def _current_instance_metadata(self: Any) -> Any:
        return self._current_state.instance if self._current_state is not None else None

    @_prof
    def set_transport_visible(self: Any, visible: bool) -> None:
        """Show or hide the built-in cine strip (UI-6 uses the floating plate)."""
        self.transport.bar.setVisible(bool(visible))

    def transport_visible(self: Any) -> bool:
        return cast(bool, self.transport.bar.isVisible())

    def set_results_overlay_suppressed(self: Any, suppressed: bool) -> None:
        """Hide the on-image results box while the focus card shows the same values.

        The text is not discarded: the window re-syncs it when the focus view is
        left, so a measurement made inside focus is not lost.
        """
        self._results_overlay_controller.set_suppressed(suppressed)

    def results_overlay_suppressed(self: Any) -> bool:
        return cast(bool, self._results_overlay_controller.is_suppressed())

    def set_results_overlay(self: Any, text: str) -> None:
        """Show session measurement summary (top-right box, left-aligned text)."""
        result = self._results_overlay_controller.set_text(text)
        if result.reason == "erased":
            self.tags_overlay.reposition()

    @property
    def is_debug_overlay_visible(self: Any) -> bool:
        return cast(bool, self.debug_overlay.is_visible())

    def debug_overlay_text(self: Any) -> str:
        """Text of the debug overlay while it is on; an empty string while it is off."""
        return cast(str, self.debug_overlay.text())

    @_prof
    def toggle_debug_overlay(self: Any) -> None:
        self.debug_overlay.toggle()

    def _update_debug_overlay(self: Any) -> None:
        self.debug_overlay.update()

    def _get_last_segment_roi(self: Any) -> tuple[float, float, float, float] | None:
        """Get last auto-segment ROI from the controller (if a provider was wired)."""
        if self._last_segment_roi_provider is not None:
            return cast(tuple[float, float, float, float] | None, self._last_segment_roi_provider())
        return None

    def _draw_debug_roi_rect(self: Any, roi: tuple[float, float, float, float] | None) -> None:
        """Draw ROI rectangle on ViewBox when debug overlay is visible."""
        self.debug_overlay.draw_roi_rect(roi)

    def _mark_results_overlay_custom_position(self: Any) -> None:
        self._results_overlay_controller.mark_custom_position()

    def results_overlay_custom_position(self: Any) -> bool:
        return cast(bool, self._results_overlay_controller.custom_position())

    def set_results_overlay_position(
        self: Any,
        x_ratio: float,
        y_ratio: float,
        *,
        custom: bool = True,
    ) -> None:
        self._results_overlay_controller.set_position(x_ratio, y_ratio, custom=custom)

    def results_overlay_position(self: Any) -> tuple[float, float]:
        return cast(tuple[float, float], self._results_overlay_controller.position())

    @_prof
    def reposition_overlays(self: Any) -> None:
        self._position_overlay_labels(reposition_results=not self._results_overlay_controller.custom_position())

    def results_overlay_text(self: Any) -> str:
        return cast(str, self._results_overlay_controller.text())

    def add_view_badge(self: Any, badge: QWidget) -> None:
        """Mount the view-recognition badge over the image (issue 639)."""
        add_view_badge(self, badge)

    def _show_save_context_menu(self: Any, ev: Any) -> None:
        self._export_controller.show_save_context_menu(ev)

    def _add_gold_export_actions(self: Any, menu: QMenu) -> None:
        self._export_controller.add_gold_export_actions(menu)

    def _save_viewer_image(self: Any) -> None:
        self._export_controller.save_image()

    def composite_frame_export(self: Any, capture: QPixmap, geo: QRect) -> None:
        """Paint the pyqtgraph scene and the Qt overlay labels into *capture*."""
        self._export_controller.composite_frame_export(capture, geo)

    def _resolve_display_mode(
        self: Any,
        frame: np.ndarray,
        media_format: str | None,
    ) -> tuple[bool, bool]:
        """Route to the pixel pool; ``media_format`` never took part in the decision."""
        del media_format
        return cast(tuple[bool, bool], self._pixel_pool.resolve_display_mode(frame))

    @property
    def _color_display_active(self: Any) -> bool:
        """Whether the frame is drawn in colour right now.

        The «Убрать цвет» (grayscale) switch of the tool panel keeps the source
        RGB for detection and for measurements but shows the grayscale copy; it
        must never erase the colour of a Doppler clip on its own (that switch is
        the only thing allowed to).
        """
        return self._is_color_frame and not self._despeckle_enabled

    def mask_phi(self: Any, pixels: np.ndarray) -> np.ndarray:
        """Mask burned-in PHI on a frame outside the render path.

        Used where frames are consumed directly rather than drawn — the M-mode
        sweep rebuilt from cached frames, and later the export seams.  Keeps one
        owner of the profile and of the on/off switch.
        """
        return cast(np.ndarray, self._phi_filter.apply(pixels, self._phi_mask_source_path()))

    @property
    def phi_masking_enabled(self: Any) -> bool:
        """Whether frames are anonymized on display — one switch for all paths.

        Export asks the viewer instead of reading preferences again, so a file
        exported right after the checkbox was toggled behaves like the frame on
        screen.
        """
        return cast(bool, self._phi_filter.enabled)

    def _phi_mask_source_path(self: Any) -> Path | None:
        """Path of the file currently displayed, used to pick a PHI profile."""
        if self._current_state is None or self._current_state.instance is None:
            return None
        return cast(Path | None, self._current_state.instance.path)

    @property
    def contract(self: Any) -> ViewerContract:
        """Declared inspection seam for the viewer tests (issue 327).

        Tests use ``w.contract.<name>`` instead of ``w._<name>``; the adapter
        owns the mapping in one place, so splitting this widget no longer
        breaks hundreds of tests. See ``presentation/viewer_contract.py``.
        """
        return ViewerContract(self)

    @property
    def has_frame(self: Any) -> bool:
        """True once a frame has been shown."""
        return self._current_frame is not None

    @property
    def frame_shape(self: Any) -> tuple[int, int] | None:
        """(height, width) of the frame on screen, also for a colour frame; ``None`` without a frame."""
        if self._current_frame is None:
            return None
        height, width = self._current_frame.shape[:2]
        return int(height), int(width)

    @property
    def is_window_level_enabled(self: Any) -> bool:
        """False for colour frames and display modes where window/level does not apply."""
        return cast(bool, self._window_level_enabled)

    @property
    def _current_frame(self: Any) -> np.ndarray | None:
        """Grayscale frame on screen; stored in the pixel pool."""
        return cast(np.ndarray | None, self._pixel_pool.gray)

    @_current_frame.setter
    def _current_frame(self: Any, frame: np.ndarray | None) -> None:
        self._pixel_pool.gray = frame

    @property
    def _color_source_rgb(self: Any) -> np.ndarray | None:
        """RGB copy of a colour frame; stored in the pixel pool."""
        return cast(np.ndarray | None, self._pixel_pool.color_rgb)

    @_color_source_rgb.setter
    def _color_source_rgb(self: Any, rgb: np.ndarray | None) -> None:
        self._pixel_pool.color_rgb = rgb

    @_prof
    def show_frame(self: Any, pixels: np.ndarray) -> None:
        """Render a 2D grayscale (H, W) or color BGR (H, W, 3) array."""
        show_frame(self, pixels)

    def cycle_zoom_mode(self: Any) -> None:
        self.zoom.cycle_mode()

    def set_zoom_mode(self: Any, mode: str) -> None:
        self.zoom.set_mode(mode)

    @property
    def zoom_mode(self: Any) -> str:
        return cast(str, self.zoom.mode)

    @property
    def zoom_factor(self: Any) -> float:
        """Factor of the manual zoom (wheel, loupe); 1.0 in the fit, 100% and 200% modes."""
        return cast(float, self.zoom.factor)

    @_prof
    def show_frame_fast(self: Any, pixels: np.ndarray) -> None:
        """Fast render for playback: skip layout/doppler/panel detection."""
        show_frame_fast(self, pixels)

    @_prof
    def refresh_after_scroll(self: Any) -> None:
        """Restore layout/overlays after fast scroll without reprocessing pixels."""
        refresh_after_scroll(self)

    def clear(self: Any) -> None:
        self._image_item.clear()
        self._clear_linear_caliper()
        self._clear_calibration_caliper()
        self._clear_contours()
        self._clear_persistent_linear_calipers()
        self._clear_ghost_overlay()

    def set_phase_timeline(self: Any, timeline: PhaseTimeline | None) -> None:
        """Show a detected phase annotation on the playback bar."""
        self._phase_annotation.set_timeline(timeline)

    def _on_phase_frame_selected(self: Any, frame: int) -> None:
        self.transport.select_frame(frame)

    def _on_phase_marker_moved(self: Any, cycle_index: int, kind: str, frame: int) -> None:
        timeline = self._phase_annotation.on_marker_moved(cycle_index, kind, frame)
        if timeline is not None:
            self.set_phase_timeline(timeline)

    def _on_phase_marker_reset(self: Any, cycle_index: int, kind: str) -> None:  # noqa: ARG002
        base = self._phase_annotation.on_marker_reset()
        if base is not None:
            self.set_phase_timeline(base)

    def set_transport_state(
        self: Any,
        *,
        frame_index: int,
        total_frames: int,
        frame_time_ms: float | None,
        is_playing: bool,
    ) -> None:
        """Update only the transport widgets (slider, counters, play button)."""
        set_transport_state(
            self,
            frame_index=frame_index,
            total_frames=total_frames,
            frame_time_ms=frame_time_ms,
            is_playing=is_playing,
        )

    def current_state(self: Any) -> ViewerState | None:
        """The state last passed to :meth:`set_state`; ``None`` before the first one."""
        return cast(ViewerState | None, self._current_state)

    @_prof
    def set_state(self: Any, viewer_state: ViewerState) -> None:
        return apply_viewer_state(self, viewer_state)

    def _set_image_smooth(self: Any, enabled: bool) -> None:
        if self._image_smooth == enabled:
            return
        self._image_smooth = enabled
        self._image_item.setOpts(smooth=enabled)

    def _set_viewport_update_for_playback(self: Any, is_playing: bool) -> None:
        mode = (
            QGraphicsView.ViewportUpdateMode.FullViewportUpdate
            if is_playing
            else QGraphicsView.ViewportUpdateMode.SmartViewportUpdate
        )
        if self._graphics.viewportUpdateMode() != mode:
            self._graphics.setViewportUpdateMode(mode)
