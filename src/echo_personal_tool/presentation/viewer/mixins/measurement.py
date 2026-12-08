"""Feature methods for ViewerMeasurement (extracted)."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable
from typing import Any, cast

import pyqtgraph as pg
from PySide6.QtGui import QKeyEvent

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement, pixel_to_mm_length
from echo_personal_tool.presentation.viewer.caliper_drag import (
    apply_caliper_node_drag,
    begin_caliper_node_drag,
    caliper_node_edit_allowed,
    delete_selected_caliper,
    finish_caliper_node_drag,
    handle_caliper_drag_release,
    select_caliper,
)
from echo_personal_tool.presentation.viewer.contour_click import handle_contour_mouse_click, undo_last_contour_point
from echo_personal_tool.presentation.viewer.contour_start import start_atrial_area_length_contour
from echo_personal_tool.presentation.viewer.drawing_preview import (
    update_active_contour_item,
    update_freehand_preview,
    update_planimeter_progress_label,
)
from echo_personal_tool.presentation.viewer.history import emit_stored_linear_measurements
from echo_personal_tool.presentation.viewer.la_assist import set_la_assist_provider
from echo_personal_tool.presentation.viewer.label_apply import apply_contour_label, apply_picked_label
from echo_personal_tool.presentation.viewer.label_offer import (
    on_doppler_trace_committed,
    open_for_caliper,
    open_for_contour,
    should_show_label_picker,
)
from echo_personal_tool.presentation.viewer.linear_caliper_graphics import (
    update_caliper_label_graphics,
    update_linear_caliper_label_preview,
    update_linear_caliper_label_preview_from_state,
    update_linear_caliper_preview,
)
from echo_personal_tool.presentation.viewer.linear_caliper_press import (
    constrain_linear_endpoint,
    handle_linear_caliper_mouse_press,
)
from echo_personal_tool.presentation.viewer.linear_measure import (
    add_linear_measurements,
    commit_linear_measurement_from_endpoints,
    linear_measurement_from_endpoints,
    pixel_spacing_for_linear_label,
)


class ViewerMeasurementMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _active_ma_chord_item: Any
    _fusion_result_provider: Any
    _last_segment_roi_provider: Any
    _protocol_active: Any
    _protocol_active_provider: Any

    def _handle_contour_mouse_click(self: Any, ev: Any) -> bool:
        """Qt-level dispatch: right-click undoes, left-click routes by stage."""
        return handle_contour_mouse_click(self, ev)

    def _undo_last_contour_point(self: Any) -> bool:
        """Remove the most recently placed point of the active contour."""
        return undo_last_contour_point(self)

    @staticmethod
    def _distance(a: tuple[float, float], b: tuple[float, float]) -> float:
        return cast(float, ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5)

    def _update_freehand_preview(self: Any) -> None:
        update_freehand_preview(self)

    def _show_active_ma_chord(self: Any) -> None:
        if self.contour_state.active_mitral_annulus is None:
            return
        if self._active_ma_chord_item is None:
            self._active_ma_chord_item = pg.PlotDataItem(pen=self._contour_pen_ma)
            self._active_ma_chord_item.setZValue(19)
            self._view.addItem(self._active_ma_chord_item)
        septal, lateral = self.contour_state.active_mitral_annulus
        self._active_ma_chord_item.setData([septal[0], lateral[0]], [septal[1], lateral[1]])

    def _update_active_contour_item(self: Any) -> None:
        update_active_contour_item(self)

    def _update_planimeter_progress_label(self: Any) -> None:
        """Show the provisional area/volume while the polygon is still open."""
        update_planimeter_progress_label(self)

    def _handle_calibration_mouse_press(self: Any, ev: Any) -> bool:
        return cast(bool, self._calibration_press_controller.handle_mouse_press(self, ev))

    def _update_calibration_preview(self: Any, start_y: float, end_y: float) -> None:
        self._calibration_press_controller.update_preview(self, start_y, end_y)

    def _update_mmode_time_preview(self: Any, x_start: float, x_end: float, y: float) -> None:
        self._calibration_press_controller.update_mmode_time_preview(self, x_start, x_end, y)

    def _handle_linear_caliper_mouse_press(self: Any, ev: Any) -> bool:
        return handle_linear_caliper_mouse_press(self, ev)

    def _handle_diameter_compare_press(self: Any, ev: Any, *, stenosis: bool = False) -> bool:
        return cast(bool, self._compare_press_controller.handle_diameter_press(ev, stenosis=stenosis))

    def _compare_mm_length(
        self: Any,
        label: str,
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> float:
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        pixel_length = math.hypot(dx, dy)
        angle_degrees = math.degrees(math.atan2(dy, dx))
        pixel_spacing = self._pixel_spacing_for_linear_label(label, start, end)
        if pixel_spacing is not None:
            return pixel_to_mm_length(pixel_length, angle_degrees, pixel_spacing)
        return pixel_length

    def _constrain_linear_endpoint(
        self: Any,
        start: tuple[float, float],
        end: tuple[float, float],
        label: str | None = None,
    ) -> tuple[float, float]:
        return constrain_linear_endpoint(self, start, end, label)

    def _pixel_spacing_for_linear_label(
        self: Any,
        label: str,
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> tuple[float, float] | None:
        return pixel_spacing_for_linear_label(self, label, start, end)

    def start_atrial_area_length_contour(
        self: Any,
        *,
        chamber: str,
        view: str = "A4C",
        phase: str = "ES",
    ) -> bool:
        """Closed polygon for an atrial area, then the length caliper prompt."""
        return start_atrial_area_length_contour(self, chamber=chamber, view=view, phase=phase)

    def _update_linear_caliper_preview(
        self: Any,
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> None:
        update_linear_caliper_preview(self, start, end)

    def _update_caliper_label_graphics(
        self: Any,
        start: tuple[float, float],
        end: tuple[float, float],
        *,
        color: str,
        is_preview: bool,
        label: str | None = None,
        measurement: LinearMeasurement | None = None,
    ) -> None:
        update_caliper_label_graphics(
            self, start, end, color=color, is_preview=is_preview, label=label, measurement=measurement
        )

    def _linear_measurement_from_endpoints(
        self: Any,
        start: tuple[float, float],
        end: tuple[float, float],
        label: str,
        *,
        spatial_only: bool | None = None,
    ) -> LinearMeasurement:
        return linear_measurement_from_endpoints(self, start, end, label, spatial_only=spatial_only)

    def _update_linear_caliper_label_preview(
        self: Any,
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> None:
        update_linear_caliper_label_preview(self, start, end)

    def _update_linear_caliper_label_preview_from_state(self: Any) -> None:
        update_linear_caliper_label_preview_from_state(self)

    def _commit_linear_measurement_from_endpoints(
        self: Any,
        start: tuple[float, float],
        end: tuple[float, float],
    ) -> None:
        commit_linear_measurement_from_endpoints(self, start, end)

    def label_picker(self: Any) -> Any:
        """Return (creating if needed) the viewer's :class:`LabelPicker` widget."""
        return self.label_picker_owner.picker()

    def is_label_picker_visible(self: Any) -> bool:
        return cast(bool, self.label_picker_owner.visible)

    def set_label_picker_enabled(self: Any, enabled: bool) -> None:
        self.label_picker_owner.set_enabled(enabled)

    def is_label_picker_enabled(self: Any) -> bool:
        return cast(bool, self.label_picker_owner.enabled)

    def set_protocol_active(self: Any, active: bool) -> None:
        self._protocol_active = bool(active)
        if self._protocol_active:
            self.dismiss_label_picker()

    def set_protocol_active_provider(self: Any, provider: Callable[[], bool] | None) -> None:
        self._protocol_active_provider = provider

    def set_last_segment_roi_provider(
        self: Any,
        provider: Callable[[], tuple[float, float, float, float] | None] | None,
    ) -> None:
        """Wire the ROI of the last automatic segmentation (issue 420 follow-up, slice 1)."""
        self._last_segment_roi_provider = provider

    def set_fusion_result_provider(self: Any, provider: Callable[[], Any] | None) -> None:
        """Wire the application controller's temporal fusion result (issue 420 follow-up, slice 1)."""
        self._fusion_result_provider = provider

    def set_la_assist_provider(
        self: Any,
        request: Callable[..., None] | None,
        ready_signal: Any | None = None,
    ) -> None:
        """Wire the LA AI-assist request/response ports (issue 420 follow-up, slice 1)."""
        set_la_assist_provider(self, request, ready_signal)

    def is_protocol_active(self: Any) -> bool:
        if self._protocol_active:
            return True
        if self._protocol_active_provider is not None and bool(self._protocol_active_provider()):
            return True
        if self._caliper_sequence or self._caliper_sequence_size > 1:
            return True
        if self.doppler.workflow_active():
            return True
        return False

    def set_label_picker_context(self: Any, context: str | None) -> None:
        self.label_picker_owner.set_context(context)

    def set_cardiac_context(self: Any, cardiac: bool | None) -> None:
        """Tell the viewer whether the study is echocardiography.

        ``None`` restores the header-derived rule.  General ultrasound has no
        closed set of measurement names, so the naming window is a cardiology
        affordance (:mod:`domain.services.cardiac_study`).
        """
        self.label_picker_owner.set_cardiac_context(cardiac)

    def _header_cardiac_context(self: Any) -> bool:
        instance = self._current_instance_metadata()
        if instance is None:
            return False
        from echo_personal_tool.domain.services.cardiac_study import is_cardiac_study

        return is_cardiac_study(
            body_part=getattr(instance, "body_part", ""),
            series_description=getattr(instance, "series_description", ""),
            study_description=getattr(instance, "study_description", ""),
        )

    def is_cardiac_context(self: Any) -> bool:
        """Is this an echocardiographic clip?  Unknown means *no* (ТЗ п. 1)."""
        return cast(bool, self.label_picker_owner.is_cardiac_context())

    def _should_show_label_picker(self: Any) -> bool:
        return should_show_label_picker(self)

    def _open_label_picker_for_contour(
        self: Any,
        contour: Contour,
        *,
        anchor_point: tuple[float, float] | None = None,
        allow_free_text: bool = False,
    ) -> None:
        open_for_contour(self, contour, anchor_point=anchor_point, allow_free_text=allow_free_text)

    def rename_contour_measurement(self: Any, measurement_id: str, label: str) -> bool:
        """Rename a stored contour by its ``measurement_id`` (item 10).

        Used by the report sheet: the physician sees «Площадь1» twice in the
        protocol and names the row in place.  The contour is the single source
        of the name, so the overlay and the report follow the same edit.
        """
        return apply_contour_label(self, f"id:{measurement_id}", label)

    def _open_label_picker_for_caliper(
        self: Any,
        key: tuple[str, int],
        measurement: LinearMeasurement,
        *,
        anchor_point: tuple[float, float] | None = None,
        allow_free_text: bool = False,
    ) -> None:
        open_for_caliper(self, key, measurement, anchor_point=anchor_point, allow_free_text=allow_free_text)

    def _on_doppler_trace_committed(self: Any, trace: object) -> None:
        on_doppler_trace_committed(self, trace)

    def accept_label_picker(self: Any) -> bool:
        return cast(bool, self.label_picker_owner.accept())

    def dismiss_label_picker(self: Any) -> bool:
        return cast(bool, self.label_picker_owner.dismiss())

    def handle_label_picker_key(self: Any, event: QKeyEvent) -> bool:
        return cast(bool, self.label_picker_owner.handle_key(event))

    def _apply_picked_label(self: Any, option: object, target: tuple[str, Any] | None = None) -> None:
        apply_picked_label(self, option, target)

    def add_linear_measurements(self: Any, measurements: Iterable[LinearMeasurement]) -> None:
        """Insert calipers measured outside the click-click flow (e.g. M-mode)."""
        add_linear_measurements(self, measurements)

    def _emit_stored_linear_measurements(self: Any) -> None:
        emit_stored_linear_measurements(self)

    def _caliper_node_edit_allowed(self: Any) -> bool:
        return caliper_node_edit_allowed(self)

    def _begin_caliper_node_drag(
        self: Any,
        caliper_key: tuple[str, int],
        endpoint_index: int,
        x: float,
        y: float,
    ) -> None:
        begin_caliper_node_drag(self, caliper_key, endpoint_index, x, y)

    def _apply_caliper_node_drag(self: Any, x: float, y: float) -> None:
        apply_caliper_node_drag(self, x, y)

    def _finish_caliper_node_drag(self: Any, *, cancel: bool = False) -> None:
        finish_caliper_node_drag(self, cancel=cancel)

    def _handle_caliper_drag_release(self: Any, ev: Any) -> bool:
        return handle_caliper_drag_release(self, ev)

    def _select_caliper(self: Any, caliper_key: tuple[str, int] | None) -> None:
        select_caliper(self, caliper_key)

    @_prof
    def _delete_selected_caliper(self: Any) -> bool:
        return delete_selected_caliper(self)
