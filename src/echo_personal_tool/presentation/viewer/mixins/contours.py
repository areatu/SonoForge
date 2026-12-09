"""Feature methods for ViewerContours (extracted)."""

from __future__ import annotations

from typing import Any, cast

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.speckle import StrainResult
from echo_personal_tool.presentation.viewer.armed_next_actions import (
    arm_next_caliper,
    arm_next_contour,
    armed_next,
    armed_next_waits_for_another_frame,
    clear_armed_next,
    hint_armed_next_needs_another_frame,
    start_armed_next,
)
from echo_personal_tool.presentation.viewer.contour_click import handle_contour_click
from echo_personal_tool.presentation.viewer.contour_finish import (
    dedupe_closed_polygon,
    finish_closed_contour,
    finish_contour,
    finish_freehand_contour,
    finish_freehand_open_arc,
    finish_manual_contour,
    finish_model_contour,
    rollback_freehand_segment,
)
from echo_personal_tool.presentation.viewer.contour_refine import (
    apply_optical_flow_refinement,
    on_optical_flow_refined,
    refine_active_open_contour,
)
from echo_personal_tool.presentation.viewer.contour_start import (
    start_closed_contour,
    start_contour,
    start_generic_area_contour,
    start_generic_volume_contour,
    start_model_contour,
)
from echo_personal_tool.presentation.viewer.epicardial import ensure_lv_epicardial_contours
from echo_personal_tool.presentation.viewer.history import delete_contour_for_current_phase, redo, undo
from echo_personal_tool.presentation.viewer.la_assist import (
    discard_pending_ai_contour,
    on_la_assist_contour_ready,
    pending_ai_review_contour,
    request_la_assist_for_manual,
)
from echo_personal_tool.presentation.viewer.ste_overlay import show_speckle_result
from echo_personal_tool.presentation.viewer.tool_cancel import cancel_active_tool


class ViewerContoursMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _speckle_result: Any

    def start_contour(
        self: Any,
        *,
        phase: str | None = None,
        view: str = "A4C",
        chamber: str = "LV",
        force_landmarks: bool = False,
    ) -> bool:
        """Start a manual draw: freehand trace when enabled, landmarks otherwise."""
        return start_contour(self, phase=phase, view=view, chamber=chamber, force_landmarks=force_landmarks)

    def start_model_contour(
        self: Any,
        *,
        phase: str | None = None,
        view: str = "A4C",
        chamber: str = "LV",
    ) -> bool:
        return start_model_contour(self, phase=phase, view=view, chamber=chamber)

    def start_closed_contour(
        self: Any,
        *,
        chamber: str = "LA",
        phase: str | None = None,
        view: str = "A4C",
    ) -> bool:
        return start_closed_contour(self, chamber=chamber, phase=phase, view=view)

    def start_generic_area_contour(self: Any) -> bool:
        """Closed polygon planimeter (Площадь1, Площадь2, …)."""
        return start_generic_area_contour(self)

    def start_generic_volume_contour(self: Any) -> bool:
        """Closed polygon → Simpson volume (Объем1, Объем2, …)."""
        return start_generic_volume_contour(self)

    def set_contour_from_domain(self: Any, contour: Contour) -> None:
        self.contour_state.upsert(self._tag_contour_instance(contour))
        self._render_contours_for_current_frame()
        self._refresh_frame_overlays()
        if not self._syncing_state:
            self.contours_changed.emit(self.contours())

    def apply_contours(self: Any, contours: list[Contour]) -> None:
        self.contour_state.stored = list(contours)
        self._render_contours_for_current_frame()

    def handle_contour_click(self: Any, point: tuple[float, float]) -> bool:
        """Route a view-space click by the armed drawing stage."""
        return handle_contour_click(self, point)

    def _finish_model_contour(self: Any, *, apex: tuple[float, float]) -> bool:
        """Finish the model-reconstruction draw at the apex landmark."""
        return finish_model_contour(self, apex=apex)

    def refine_active_open_contour(self: Any) -> tuple[bool, str]:
        """Smooth manual/model LV open-arc nodes on the current frame (R key)."""
        return refine_active_open_contour(self)

    def refine_active_model_contour(self: Any) -> tuple[bool, str]:
        """Backward-compatible alias for refine_active_open_contour."""
        return cast(tuple[bool, str], self.refine_active_open_contour())

    def _finish_manual_contour(self: Any, *, apex: tuple[float, float]) -> bool:
        return finish_manual_contour(self, apex=apex)

    def _request_la_assist_for_manual(
        self: Any,
        *,
        septal: tuple[float, float],
        lateral: tuple[float, float],
        apex: tuple[float, float],
        frame_index: int,
    ) -> None:
        """Request LA AI assist for the current manual contour."""
        request_la_assist_for_manual(self, septal=septal, lateral=lateral, apex=apex, frame_index=frame_index)

    def _on_la_assist_contour_ready(self: Any, contour: Any) -> None:
        """Replace current LA contour with AI-assisted version."""
        on_la_assist_contour_ready(self, contour)

    def _apply_optical_flow_refinement(self: Any, contour_index: int) -> None:
        """Launch optical flow refinement for a contour in a background thread."""
        apply_optical_flow_refinement(self, contour_index)

    def _on_optical_flow_refined(self: Any, contour_index: int, refined_points: list) -> None:
        """Apply optical flow refined points to the contour."""
        on_optical_flow_refined(self, contour_index, refined_points)

    def finish_contour(self: Any) -> bool:
        """Finish the active draw by stage: trace, polygon or landmark arc."""
        return finish_contour(self)

    @staticmethod
    def _dedupe_closed_polygon(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return dedupe_closed_polygon(points)

    def _finish_closed_contour(self: Any) -> bool:
        return finish_closed_contour(self)

    def rollback_freehand_segment(self: Any) -> bool:
        """Undo the last drawn segment of an in-progress freehand stroke."""
        return rollback_freehand_segment(self)

    def _finish_freehand_contour(self: Any) -> bool:
        return finish_freehand_contour(self)

    def _finish_active_freehand_contour(self: Any) -> bool:
        """Finish the running freehand stroke for whichever contour kind is active."""
        if self.contour_state.freehand_open_arc:
            return cast(bool, self._finish_freehand_open_arc())
        return cast(bool, self._finish_freehand_contour())

    def _finish_freehand_open_arc(self: Any) -> bool:
        """Build an open-arc contour from a freehand trace (Variant B)."""
        return finish_freehand_open_arc(self)

    def arm_next_caliper(self: Any, label: str) -> None:
        """Make the next click on the image start the caliper *label*."""
        arm_next_caliper(self, label)

    def arm_next_contour(
        self: Any,
        *,
        chamber: str,
        view: str,
        phase: str,
        model: bool = False,
    ) -> None:
        """Make the next click on the image start this contour (ES after ED)."""
        arm_next_contour(self, chamber=chamber, view=view, phase=phase, model=model)

    def clear_armed_next(self: Any) -> None:
        """Forget the chained step (Esc, tool switch, another clip)."""
        clear_armed_next(self)

    def armed_next(self: Any) -> tuple | None:
        """What the next click would start, for tests and the status line."""
        return armed_next(self)

    def armed_next_waits_for_another_frame(self: Any) -> bool:
        """Whether the chain is armed but the operator is still on that frame."""
        return armed_next_waits_for_another_frame(self)

    def hint_armed_next_needs_another_frame(self: Any) -> None:
        """Tell the operator why the click did nothing (item 13, no silent no-op)."""
        hint_armed_next_needs_another_frame(self)

    def start_armed_next(self: Any, *, force: bool = False) -> bool:
        """Start the armed step now.  ``False`` when nothing is armed/frame-less."""
        return start_armed_next(self, force=force)

    def cancel_active_tool(self: Any) -> None:
        cancel_active_tool(self)

    def contours(self: Any) -> list[Contour]:
        return list(self.contour_state.stored)

    def get_lv_contour(self: Any, *, phase: str | None = None, view: str | None = None) -> Contour | None:
        """Return an LV contour, preferring the requested phase/view.

        With no filters this matches the historical behaviour (first LV
        contour), so existing callers keep working.
        """
        for contour in self.contour_state.stored:
            if contour.chamber != "LV":
                continue
            if phase is not None and (contour.phase or "").upper() != phase.upper():
                continue
            if view is not None and (contour.view or "").upper() != view.upper():
                continue
            return cast(Contour | None, contour)
        return None

    def get_lv_epicardial_contour(self: Any, *, phase: str, view: str = "A4C") -> Contour | None:
        """Return the editable STE epicardial contour for a phase/view."""
        for contour in self.contour_state.stored:
            if (
                contour.chamber == "LV_EPI"
                and (contour.phase or "").upper() == phase.upper()
                and (contour.view or "").upper() == view.upper()
            ):
                return cast(Contour | None, contour)
        return None

    def ensure_lv_epicardial_contours(self: Any, *, view: str = "A4C", thickness_mm: float = 8.0) -> list[Contour]:
        """Create editable epicardial contours from existing endocardial LV contours."""
        return ensure_lv_epicardial_contours(self, view=view, thickness_mm=thickness_mm)

    def show_speckle_result(self: Any, result: object) -> None:
        """Display speckle tracking overlay from StrainResult."""
        show_speckle_result(self, result)

    def _position_ste_overlay(self: Any) -> None:
        """Position the STE sensitivity overlay at bottom-left of viewer."""
        vh = self.height()
        oh = self._ste_sensitivity.sizeHint().height()
        self._ste_sensitivity.move(10, vh - oh - 10)

    def _on_ste_smoothness_changed(self: Any, smoothness: float) -> None:
        """Re-smooth trajectories with new smoothness factor and refresh overlay."""
        new_result = self._ste_overlay_controller.resmooth(
            self._speckle_result,
            smoothness,
            self._current_state.pixel_spacing if self._current_state else (1.0, 1.0),
        )
        if new_result is not None:
            self._speckle_result = new_result
        self._refresh_speckle_overlay_for_current_frame()

    def _refresh_speckle_overlay_for_current_frame(self: Any) -> None:
        """Update the STE overlay for the frame on screen (the controller decides)."""
        self._ste_overlay_controller.refresh(self._speckle_result)

    def clear_speckle_overlay(self: Any) -> None:
        self._speckle_result = None
        self._speckle_overlay.clear()
        self._speckle_overlay.hide()
        self._ste_sensitivity.hide()

    def speckle_result(self: Any) -> StrainResult | None:
        """The speckle-tracking result on display; ``None`` when nothing is shown."""
        return cast(StrainResult | None, self._speckle_result)

    def pending_ai_review_contour(self: Any) -> Contour | None:
        return pending_ai_review_contour(self)

    def discard_pending_ai_contour(self: Any) -> bool:
        return discard_pending_ai_contour(self)

    def delete_contour_for_current_phase(self: Any, view: str = "A4C") -> bool:
        return delete_contour_for_current_phase(self, view)

    def can_undo(self: Any) -> bool:
        """Whether an undo is available (measurement deletion to reverse)."""
        return cast(bool, self._undo_redo.can_undo)

    def can_redo(self: Any) -> bool:
        """Whether a redo is available (undone deletion to re-apply)."""
        return cast(bool, self._undo_redo.can_redo)

    def undo(self: Any) -> bool:
        return undo(self)

    def redo(self: Any) -> bool:
        return redo(self)

    def clear_undo_redo(self: Any) -> None:
        """Clear the undo/redo stack.

        Called when the tab/viewer closes so that no measurement data
        survives beyond tab life (S2-04: no PHI beyond tab life).
        """
        self._undo_redo.clear()
