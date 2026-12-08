"""Feature methods for ViewerContourEditing (extracted)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, cast

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.presentation import dark_theme
from echo_personal_tool.presentation.viewer.contour_render import (
    append_rendered_contour,
    clear_rendered_contours,
    contour_xy,
    create_contour_render,
    render_contours_for_current_frame,
)
from echo_personal_tool.presentation.viewer.contour_snap import snap_open_arc_endpoints
from echo_personal_tool.presentation.viewer.ghost_overlay import (
    cycle_neighbor_ghost,
    get_fusion_result,
    render_ghost_overlay,
)
from echo_personal_tool.presentation.viewer.graphics_items import _ContourNodeItem
from echo_personal_tool.presentation.viewer.linear_caliper_graphics import clear_linear_caliper_graphics
from echo_personal_tool.presentation.viewer.linear_caliper_press import clear_linear_caliper
from echo_personal_tool.presentation.viewer.simpson_lines import append_simpson_lines, update_simpson_lines
from echo_personal_tool.presentation.viewer.wheel_navigation import handle_wheel


class ViewerContourEditingMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _active_contour_item: Any
    _active_ma_chord_item: Any
    _ghost_mode: Any

    @property
    def is_contour_mode_active(self: Any) -> bool:
        return cast(bool, self.contour_state.mode_active)

    def set_scroll_debounce_ms(self: Any, ms: int) -> None:
        self.transport.set_scroll_debounce_ms(ms)

    def _handle_wheel(self: Any, ev: Any) -> bool:
        return handle_wheel(self, ev)

    def zoom_around(self: Any, mx: float, my: float, factor: float) -> bool:
        """Show the frame at *factor*, keeping the scene point under (mx, my) fixed."""
        return cast(bool, self.zoom.zoom_around(mx, my, factor))

    def set_zoom_loupe_active(self: Any, active: bool) -> None:
        """Arm/disarm the magnifier tool (the row's «Лупа» button)."""
        self.zoom.set_loupe_active(active)

    def zoom_loupe_active(self: Any) -> bool:
        return cast(bool, self.zoom.loupe_active)

    def _update_timeline_indicator(self: Any, viewer_state: ViewerState) -> None:
        self.transport.update_timeline_indicator(viewer_state)

    def append_frame_overlay(self: Any, line: str) -> None:
        self._frame_overlay_model.append(line)
        self._refresh_frame_overlay()

    def clear_frame_overlay(self: Any) -> None:
        self._frame_overlay_model.clear()
        self._refresh_frame_overlay()

    def frame_overlay_lines(self: Any) -> tuple[str, ...]:
        """The lines of the frame overlay, in the order they were added."""
        return cast(tuple[str, ...], self._frame_overlay_model.lines())

    def _refresh_frame_overlay(self: Any) -> None:
        """Render the overlay model into the child label (one binding block)."""
        style, min_width = self._frame_overlay_model.style()
        text = self._frame_overlay_model.text()
        if not text:
            self._overlay_label.hide()
            return
        self._overlay_label.setStyleSheet(style)
        self._overlay_label.setMinimumWidth(min_width)
        self._overlay_label.setText(text)
        self._overlay_label.adjustSize()
        self._overlay_label.show()
        self._overlay_label.raise_()
        self._position_overlay_labels()

    def _clear_linear_caliper(self: Any) -> None:
        clear_linear_caliper(self)

    def _clear_linear_caliper_graphics(self: Any) -> None:
        clear_linear_caliper_graphics(self)

    def _clear_calibration_caliper(self: Any) -> None:
        self._calibration_press_controller.clear_caliper(self)

    def _clear_calibration_graphics(self: Any) -> None:
        self._calibration_press_controller.clear_graphics(self)

    def _ensure_calibration_horizontal_guides(self: Any) -> None:
        self._calibration_press_controller.ensure_horizontal_guides(self)

    def _update_calibration_horizontal_guides(self: Any, end_y: float) -> None:
        self._calibration_press_controller.update_horizontal_guides(self, end_y)

    def _clear_rendered_contours(self: Any) -> None:
        clear_rendered_contours(self)

    def _clear_contours(self: Any) -> None:
        self.contour_state.stored.clear()
        self._clear_rendered_contours()
        self._clear_active_contour_drawing()
        if not self._syncing_state:
            self.contours_changed.emit([])

    @property
    def ghost_mode(self: Any) -> str:
        return cast(str, self._ghost_mode)

    def toggle_ghost_mode(self: Any) -> str:
        """Toggle center-only ghost overlay. Returns new mode."""
        if self._ghost_mode == "center":
            self._ghost_mode = "off"
        else:
            self._ghost_mode = "center"
        self._render_ghost_overlay()
        return cast(str, self._ghost_mode)

    def set_ghost_mode(self: Any, mode: str) -> None:
        self._ghost_mode = mode
        self._render_ghost_overlay()

    def cycle_neighbor_ghost(self: Any, direction: int = 1) -> None:
        """Cycle which neighbor ghost is shown."""
        cycle_neighbor_ghost(self, direction)

    def _get_fusion_result(self: Any) -> Any:
        """Get temporal fusion result from the controller (if a provider was wired)."""
        return get_fusion_result(self)

    def _clear_ghost_overlay(self: Any) -> None:
        for item in self._ghost_items:
            self._view.removeItem(item)
        self._ghost_items.clear()

    def _render_ghost_overlay(self: Any) -> None:
        """Render ghost contour based on current ghost_mode."""
        render_ghost_overlay(self)

    def _render_contours_for_current_frame(self: Any) -> None:
        render_contours_for_current_frame(self)

    def _append_rendered_contour(self: Any, contour: Contour) -> None:
        append_rendered_contour(self, contour)

    def _tag_contour_instance(self: Any, contour: Contour) -> Contour:
        instance_uid = self.current_instance_uid()
        if instance_uid is None or contour.sop_instance_uid == instance_uid:
            return contour
        return replace(contour, sop_instance_uid=instance_uid)

    def _contour_frame_index(self: Any) -> int | None:
        if self._current_state is None:
            return None
        return cast(int | None, self._current_state.current_frame_index)

    def _clear_active_contour_drawing(self: Any) -> None:
        if self._active_contour_item is not None:
            self._view.removeItem(self._active_contour_item)
            self._active_contour_item = None
        if self._active_ma_chord_item is not None:
            self._view.removeItem(self._active_ma_chord_item)
            self._active_ma_chord_item = None
        self.contour_state.clear_active()
        self._set_contour_nodes_pickable(True)

    @staticmethod
    def _event_screen_point(ev: Any) -> tuple[float, float] | None:
        """Screen-space position of a graphics event, or None when unavailable."""
        try:
            pos = ev.screenPos()
        except (AttributeError, RuntimeError):  # test doubles may not provide screenPos
            return None
        if pos is None:
            return None
        return float(pos.x()), float(pos.y())

    def _set_contour_nodes_pickable(self: Any, enabled: bool) -> None:
        buttons = Qt.MouseButton.LeftButton if enabled else Qt.MouseButton.NoButton
        for node_items in self._contour_nodes:
            for node in node_items:
                node.setAcceptedMouseButtons(buttons)

    def _create_contour_render(
        self: Any,
        contour: Contour,
        contour_index: int,
    ) -> tuple[pg.PlotDataItem, pg.PlotDataItem | None, list[_ContourNodeItem]]:
        return create_contour_render(self, contour, contour_index)

    def _append_simpson_lines(self: Any, contour: Contour) -> None:
        append_simpson_lines(self, contour)

    def _update_simpson_lines(self: Any, contour_index: int, contour: Contour) -> None:
        update_simpson_lines(self, contour_index, contour)

    def _reindex_contour_nodes(self: Any) -> None:
        for contour_index, node_items in enumerate(self._contour_nodes):
            for point_index, node in enumerate(node_items):
                node.set_indices(contour_index, point_index)

    def _contour_pen_for(self: Any, contour: Contour) -> pg.QtGui.QPen:
        if contour.source == "ai":
            if contour.review_pending:
                return self._contour_pen_ai_pending
            return self._contour_pen_ai
        if contour.source == "model":
            return self._contour_pen_model
        if contour.chamber.upper() == "LV_EPI":
            return pg.mkPen(dark_theme.get_theme_tokens()["overlay.marker"], width=2, style=Qt.PenStyle.DashLine)
        return self._contour_pen_manual

    def _contour_xy(
        self: Any,
        contour: Contour,
        *,
        closed: bool = False,
    ) -> tuple[list[float], list[float]]:
        return contour_xy(contour, closed=closed)

    def _rbf_highlight_color(self: Any, contour: Contour) -> str:
        if contour.source == "model":
            return dark_theme.get_theme_tokens()["overlay.contour.manual"]
        return dark_theme.get_theme_tokens()["overlay.contour.model"]

    def _view_metrics_for_rbf(self: Any) -> tuple[float, float]:
        x_range, _y_range = self._view.viewRange()
        range_width = x_range[1] - x_range[0]
        viewport_w = float(self._view.width())
        if viewport_w < 10.0 and self._current_frame is not None:
            viewport_w = max(range_width, float(self._current_frame.shape[1]))
        return range_width, max(viewport_w, 1.0)

    def _pinned_indices_for_contour(self: Any, contour: Contour) -> frozenset[int]:
        if contour.is_open_arc and len(contour.points) >= 2:
            return frozenset({0, len(contour.points) - 1})
        return frozenset()

    def _snap_open_arc_endpoints(self: Any, contour: Contour) -> None:
        snap_open_arc_endpoints(self, contour)

    def _refresh_mitral_annulus_line(self: Any, contour_index: int) -> None:
        if contour_index < 0 or contour_index >= len(self._contour_ma_items):
            return
        ma_item = self._contour_ma_items[contour_index]
        if ma_item is None or contour_index >= len(self.contour_state.visible):
            return
        contour = self.contour_state.visible[contour_index]
        if contour.mitral_annulus is None:
            return
        septal, lateral = contour.mitral_annulus
        ma_item.setData([septal[0], lateral[0]], [septal[1], lateral[1]])

    def _update_contour_node_highlights(
        self: Any,
        contour_index: int,
        weights: np.ndarray,
        *,
        color: str,
    ) -> None:
        if contour_index < 0 or contour_index >= len(self._contour_nodes):
            return
        for idx, node in enumerate(self._contour_nodes[contour_index]):
            active = idx < len(weights) and weights[idx] > 0.0
            node.set_rbf_highlight(active=active, color=color)

    def _clear_contour_node_highlights(self: Any, contour_index: int) -> None:
        if contour_index < 0 or contour_index >= len(self._contour_nodes):
            return
        for node in self._contour_nodes[contour_index]:
            node.set_rbf_highlight(active=False)
