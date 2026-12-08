"""Feature methods for ViewerDrag (extracted)."""

from __future__ import annotations

import math
from typing import Any, cast

import numpy as np
from PySide6.QtCore import QTimer

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.viewer.compare_press import build_comparison_d_overlay
from echo_personal_tool.presentation.viewer.contour_drag_apply import apply_rbf_drag_step, finalize_contour_point_drag
from echo_personal_tool.presentation.viewer.contour_hover import (
    compute_hover_target,
    handle_contour_zone_press,
    update_contour_hover,
)
from echo_personal_tool.presentation.viewer.contour_render import refresh_rendered_contour_geometry
from echo_personal_tool.presentation.viewer.drag_overlay import (
    begin_contour_node_drag,
    begin_drag_overlay,
    cancel_contour_drag,
    end_drag_overlay,
)
from echo_personal_tool.presentation.viewer.drag_paint import drag_contour_point, flush_drag_paint
from echo_personal_tool.presentation.viewer.drag_release import (
    handle_contour_drag_release,
    handle_contour_drag_release_from_global,
    handle_contour_zone_drag,
    handle_contour_zone_release,
)
from echo_personal_tool.presentation.viewer.drag_session import (
    clear_drag_session,
    locked_drag_weights,
    resolve_locked_tier,
    start_drag_session,
)
from echo_personal_tool.presentation.viewer.frame_overlays import refresh_frame_overlays
from echo_personal_tool.presentation.viewer.history import linear_measurement_key, measurements_for_frame
from echo_personal_tool.presentation.viewer.linear_caliper_graphics import (
    clear_persistent_linear_calipers,
    render_persistent_linear_calipers,
)


class ViewerDragMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _auto_calibration_succeeded: Any
    _calibration_ok_timer: Any
    _hover_contour_index: Any
    _hover_grab_index: Any
    _hover_tier: Any

    def _clear_contour_hover(self: Any) -> None:
        if self._hover_contour_index is None:
            return
        if self._hover_contour_index < len(self._contour_nodes):
            self._clear_contour_node_highlights(self._hover_contour_index)
        self._hover_contour_index = None
        self._hover_tier = None
        self._hover_grab_index = None

    def _start_drag_session(
        self: Any,
        contour_index: int,
        x: float,
        y: float,
        grab_index: int,
        locked_tier: int,
    ) -> None:
        start_drag_session(self, contour_index, x, y, grab_index, locked_tier)

    def _resolve_locked_tier(
        self: Any,
        contour_index: int,
        grab_index: int,
        cursor: tuple[float, float],
    ) -> int:
        return resolve_locked_tier(self, contour_index, grab_index, cursor)

    def _locked_drag_weights(
        self: Any,
        contour: Contour,
        grab_index: int,
        locked_tier: int,
    ) -> np.ndarray:
        return locked_drag_weights(self, contour, grab_index, locked_tier)

    def _clear_drag_session(self: Any) -> None:
        clear_drag_session(self)

    def _contour_editing_blocked(self: Any) -> bool:
        return cast(bool, self.contour_state.mode_active or self._linear_caliper_active or self._calibration_active)

    def _map_view_event(self: Any, ev: Any) -> tuple[float, float] | None:
        if hasattr(ev, "globalPosition"):
            return cast(tuple[float, float] | None, self._cursor_from_global(ev.globalPosition()))
        point = ev.scenePos()
        if point is None:
            return None
        mapped = self._view.mapSceneToView(point)
        if mapped is None:
            return None
        return float(mapped.x()), float(mapped.y())

    def _cursor_from_global(self: Any, global_pos: Any) -> tuple[float, float] | None:
        viewport = self._graphics.viewport()
        if viewport is None:
            return None
        # QGraphicsView.mapToScene expects viewport-local coordinates, whereas
        # mapping through the outer widget includes the frame offset.
        local = viewport.mapFromGlobal(global_pos.toPoint())
        scene_pos = self._graphics.mapToScene(local)
        mapped = self._view.mapSceneToView(scene_pos)
        if mapped is None:
            return None
        return float(mapped.x()), float(mapped.y())

    def _handle_contour_hover_at_global(self: Any, global_pos: Any) -> bool:
        if self._drag_session is not None or self._contour_editing_blocked():
            return False
        cursor = self._cursor_from_global(global_pos)
        if cursor is None:
            return False
        return cast(bool, self._update_contour_hover(cursor))

    def _handle_contour_hover(self: Any, ev: Any) -> bool:
        if self._drag_session is not None or self._contour_editing_blocked():
            return False
        cursor = self._map_view_event(ev)
        if cursor is None:
            return False
        if self.mmode.handle_line_hover(float(cursor[0]), float(cursor[1])):
            return True
        return cast(bool, self._update_contour_hover(cursor))

    def _update_contour_hover(self: Any, cursor: tuple[float, float]) -> bool:
        """Refresh the node highlights for the contour under the cursor."""
        return update_contour_hover(self, cursor)

    def _compute_hover_target(
        self: Any,
        cursor: tuple[float, float],
    ) -> tuple[int, int, np.ndarray, float] | None:
        """Best (contour_index, grab_index, weights, tier) under the cursor, if any."""
        return compute_hover_target(self, cursor)

    def _handle_contour_zone_press(self: Any, ev: Any) -> bool:
        """Left press near a contour starts the drag session; anything else is refused."""
        return handle_contour_zone_press(self, ev)

    def _handle_contour_zone_drag(self: Any, ev: Any) -> bool:
        return handle_contour_zone_drag(self, ev)

    def _handle_contour_drag_release(self: Any, ev: Any) -> bool:
        return handle_contour_drag_release(self, ev)

    def _handle_contour_drag_release_from_global(self: Any, global_pos: Any) -> None:
        handle_contour_drag_release_from_global(self, global_pos)

    def _handle_contour_zone_release(self: Any, ev: Any) -> bool:
        return handle_contour_zone_release(self, ev)

    def _apply_rbf_drag_step(
        self: Any,
        contour_index: int,
        x: float,
        y: float,
        *,
        grab_index: int,
        force: bool = False,
    ) -> bool:
        """Return True if displacement was applied."""
        return apply_rbf_drag_step(self, contour_index, x, y, grab_index=grab_index, force=force)

    def _begin_contour_node_drag(
        self: Any,
        contour_index: int,
        point_index: int,
        x: float,
        y: float,
    ) -> None:
        begin_contour_node_drag(self, contour_index, point_index, x, y)

    def _begin_drag_overlay(self: Any, contour_index: int) -> None:
        begin_drag_overlay(self, contour_index)

    def _end_drag_overlay(self: Any, contour_index: int) -> None:
        end_drag_overlay(self, contour_index)

    def _cancel_contour_drag(self: Any) -> None:
        cancel_contour_drag(self)

    def _flush_drag_paint(self: Any) -> None:
        flush_drag_paint(self)

    def _drag_contour_point(
        self: Any,
        contour_index: int,
        point_index: int,
        x: float,
        y: float,
    ) -> None:
        drag_contour_point(self, contour_index, point_index, x, y)

    def _finalize_contour_point_drag(
        self: Any,
        contour_index: int,
        point_index: int,
        x: float,
        y: float,
    ) -> None:
        return finalize_contour_point_drag(self, contour_index, point_index, x, y)

    def _refresh_rendered_contour_geometry(
        self: Any,
        contour_index: int,
        *,
        during_drag: bool = False,
    ) -> None:
        refresh_rendered_contour_geometry(self, contour_index, during_drag=during_drag)

    def _resolve_contour_phase(self: Any) -> str:
        return "ED"

    def _effective_pixel_spacing(self: Any) -> tuple[tuple[float, float], bool]:
        if self._current_state is not None:
            spacing = self._current_state.effective_pixel_spacing
            if spacing is not None:
                row_spacing, col_spacing = spacing
                if (
                    math.isfinite(row_spacing)
                    and math.isfinite(col_spacing)
                    and row_spacing > 0.0
                    and col_spacing > 0.0
                ):
                    return spacing, True
        return (1.0, 1.0), False

    def _needs_calibration_prompt(self: Any) -> bool:
        if self._current_state is None or self._current_state.instance is None:
            return False
        if self._current_state.instance.media_format == "dicom":
            return False
        _, spacing_calibrated = self._effective_pixel_spacing()
        return not spacing_calibrated

    def _auto_calibration_ok(self: Any) -> bool:
        if self._current_state is None or self._current_state.instance is None:
            return False
        if self._current_state.instance.media_format == "dicom":
            return False
        _, spacing_calibrated = self._effective_pixel_spacing()
        return cast(bool, spacing_calibrated and self._auto_calibration_succeeded)

    def show_calibration_ok_overlay(self: Any) -> None:
        if self._calibration_active:
            self._clear_calibration_caliper()
        self._clear_crosshair()
        self._auto_calibration_succeeded = True
        self._refresh_frame_overlays()
        if self._calibration_ok_timer is None:
            self._calibration_ok_timer = QTimer(self)
            self._calibration_ok_timer.setSingleShot(True)
            self._calibration_ok_timer.timeout.connect(self._fade_out_calibration_ok)
        self._calibration_ok_timer.start(4000)

    def _fade_out_calibration_ok(self: Any) -> None:
        self._auto_calibration_succeeded = False
        self._refresh_frame_overlays()

    def _refresh_frame_overlays(self: Any, *, extra_lines: tuple[str, ...] = ()) -> None:
        refresh_frame_overlays(self, extra_lines=extra_lines)

    def _build_comparison_d_overlay(self: Any) -> str:
        return build_comparison_d_overlay(self._comparison_state, self._length_display_unit)

    def _linear_measurement_key(self: Any, measurement: LinearMeasurement) -> tuple[str, int]:
        return linear_measurement_key(measurement)

    def _linear_measurements_for_frame(self: Any, frame_index: int) -> list[LinearMeasurement]:
        return measurements_for_frame(self, frame_index)

    @_prof
    def _clear_persistent_linear_calipers(self: Any) -> None:
        clear_persistent_linear_calipers(self)

    @_prof
    def _render_persistent_linear_calipers(self: Any) -> None:
        render_persistent_linear_calipers(self)

    def _pixel_spacing(self: Any) -> tuple[float, float] | None:
        spacing, _calibrated = self._effective_pixel_spacing()
        return cast(tuple[float, float] | None, spacing)
