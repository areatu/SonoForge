"""Feature methods for ViewerInput (extracted)."""

from __future__ import annotations

from typing import Any, cast

import numpy as np

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.services.contour_edge_snap import EdgeMap
from echo_personal_tool.presentation.viewer.contour_snap import apply_magnetic_snap_to_contour, auto_snap_new_contour


class ViewerInputMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _despeckle_enabled: Any
    _magnetic_snap_enabled: Any

    def _set_caliper_label(self: Any, label: str) -> None:
        self.label_picker_owner.set_label(label)

    def _on_timeline_changed(self: Any, value: int) -> None:
        """Loop-strip entry point; the transport owns the emit and the guard."""
        self.transport.on_timeline_changed(value)

    def bind_display_controls(
        self: Any,
        window_slider: object,
        level_slider: object,
        dr_slider: object,
    ) -> None:
        """Wire external sliders to the display projection owner."""
        self.display.bind_external(window_slider, level_slider, dr_slider)

    def disconnect_display_controls(self: Any) -> None:
        """Block external slider signals to prevent dangling references."""
        self.display.disconnect_external()

    def set_magnetic_snap_enabled(self: Any, enabled: bool) -> None:
        self._magnetic_snap_enabled = bool(enabled)

    def magnetic_snap_enabled(self: Any) -> bool:
        return cast(bool, self._magnetic_snap_enabled)

    def set_area_tool_mode(self: Any, mode: str) -> None:
        if mode in ("click", "freehand"):
            self.contour_state.area_tool_mode = mode

    def area_tool_mode(self: Any) -> str:
        return cast(str, self.contour_state.area_tool_mode)

    def set_lv_contour_input(self: Any, mode: str) -> None:
        if mode in ("landmarks", "trace"):
            self.contour_state.lv_input = mode

    def lv_contour_input(self: Any) -> str:
        return cast(str, self.contour_state.lv_input)

    def set_atrial_contour_input(self: Any, mode: str) -> None:
        if mode in ("landmarks", "trace"):
            self.contour_state.atrial_input = mode

    def atrial_contour_input(self: Any) -> str:
        return cast(str, self.contour_state.atrial_input)

    def set_despeckle_enabled(self: Any, enabled: bool) -> None:
        self._despeckle_enabled = bool(enabled)
        # Re-render current frame with updated filter
        if self._current_frame is not None:
            self.display.update_levels()

    def despeckle_enabled(self: Any) -> bool:
        return cast(bool, self._despeckle_enabled)

    def _invalidate_edge_map_cache(self: Any) -> None:
        self._pixel_pool.invalidate_edge_map()

    def get_edge_map(self: Any) -> EdgeMap | None:
        return cast(
            EdgeMap | None,
            self._pixel_pool.edge_map(self._current_frame, self.display.effective_levels(), self._is_color_frame),
        )

    def _is_unassisted_freehand_trace(self: Any) -> bool:
        """True while a freehand LV/atrial trace or freehand area stroke is being finished."""
        return bool(
            self.contour_state.freehand_recording
            and (self.contour_state.freehand_open_arc or self.contour_state.area_tool_mode == "freehand")
        )

    def _apply_magnetic_snap_to_contour(
        self: Any,
        contour_index: int,
        weights: np.ndarray,
        *,
        grab_index: int | None = None,
    ) -> None:
        apply_magnetic_snap_to_contour(self, contour_index, weights.tolist(), grab_index=grab_index)

    def _auto_snap_new_contour(self: Any, contour: Contour) -> None:
        """Apply magnetic edge snap to a freshly placed contour."""
        auto_snap_new_contour(self, contour)

    def _current_caliper_label(self: Any) -> str:
        return cast(str, self.label_picker_owner.current_label())
