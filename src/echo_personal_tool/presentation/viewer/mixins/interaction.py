"""Feature methods for ViewerInteraction (extracted)."""

from __future__ import annotations

from typing import Any, cast

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QWidget

from echo_personal_tool.application.diagnostics import profiled as _prof
from echo_personal_tool.application.user_preferences import UserPreferences
from echo_personal_tool.presentation.viewer.context import ViewerContext, sync_viewer_context
from echo_personal_tool.presentation.viewer.dispose import dispose_viewer_resources
from echo_personal_tool.presentation.viewer.loupe_key_relay import remove_loupe_key_relay, update_loupe_key_relay_focus
from echo_personal_tool.presentation.viewer.magnifier_controller import MagnifierController
from echo_personal_tool.presentation.viewer.overlay_controller import ResultsOverlayController
from echo_personal_tool.presentation.viewer.overlay_labels import position_overlay_labels
from echo_personal_tool.presentation.viewer.scene_mouse import handle_scene_mouse_moved
from echo_personal_tool.presentation.viewer.user_preferences import apply_user_preferences


class ViewerInteractionMixin:
    """Grouped facade methods; state remains owned by the widget."""

    def _on_scene_mouse_moved(self: Any, scene_pos: Any) -> None:
        handle_scene_mouse_moved(self, scene_pos)

    def _update_loupe_key_relay_focus(self: Any, _old: QWidget | None, focused: QWidget | None) -> None:
        """Re-attach the relay to the newly focused control."""
        update_loupe_key_relay_focus(self, _old, focused)

    def _remove_loupe_key_relay(self: Any) -> None:
        """Detach the relay from every target and free it (no deleteLater race)."""
        remove_loupe_key_relay(self)

    @property
    def magnifier_controller(self: Any) -> MagnifierController:
        """The single owner of magnifier state and of the loupe (issue 420)."""
        return cast(MagnifierController, self._magnifier_controller)

    def _create_magnifier_lens(self: Any) -> Any:
        """Lens factory: the controller configures and tracks the widget.

        The lens stays a plain child of the viewer for lifetime reasons (§7.3:
        a QGraphicsEffect on a native sub-window crashed X11), so only the
        parentage is the viewer's business here.
        """
        from echo_personal_tool.presentation.magnifier_lens import MagnifierLens

        return MagnifierLens(self)

    def _update_magnifier_loupe(self: Any, scene_pos: Any) -> None:
        """Event → controller translation; geometry and the lens live in the owner."""
        try:
            display = self._image_item.image
        except (AttributeError, RuntimeError):
            display = None
        self._magnifier_controller.update_loupe(
            scene_pos,
            display=display,
            view_mapping=self._view.mapSceneToView,
        )

    def _scene_pos_under_cursor(self: Any) -> Any:
        """Scene position when the cursor is over the viewer, else None."""
        if not self.isVisible():
            return None
        try:
            global_pos = QCursor.pos()
        except RuntimeError:
            return None
        if not self.rect().contains(self.mapFromGlobal(global_pos)):
            return None
        graphics_local = self._graphics.mapFromGlobal(global_pos)
        if not self._graphics.rect().contains(graphics_local):
            return None
        return self._graphics.mapToScene(graphics_local)

    def _text_input_has_focus(self: Any) -> bool:
        focus = QApplication.focusWidget()
        if focus is None:
            return False
        from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit, QTextEdit

        return isinstance(focus, (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox))

    def _sync_persistent_loupe(self: Any) -> None:
        """The persistent-loupe predicate (linear B/M only) lives in the controller."""
        self._magnifier_controller.sync_persistent(
            bool(self._linear_caliper_active),
            doppler_mode=self.doppler.get_tool_mode(),
            vessel_status=self.doppler.overlay.vessel_status(),
        )

    def _position_overlay_labels(self: Any, *, reposition_results: bool = False) -> None:
        position_overlay_labels(self, reposition_results=reposition_results)

    def reset_results_overlay_to_default(self: Any) -> None:
        self._results_overlay_controller.reset_to_default()

    def reset_results_overlay_cleared(self: Any) -> None:
        """Allow measurements to reappear after a state change (study/frame switch)."""
        self._results_overlay_controller.reset_cleared()

    @property
    def results_overlay_controller(self: Any) -> ResultsOverlayController:
        """Owner of the results overlay (position, pin state, style).

        Callers read the pin state here instead of through a forwarding method on
        the widget; the inventory of the remaining forwarding bridges is kept in
        docs/reviews/2026-11-05-qh-3-bridge-inventory-ru.md.
        """
        return cast(ResultsOverlayController, self._results_overlay_controller)

    def get_viewer_context(self: Any) -> ViewerContext:
        """Current explicit context (identity + generation) for controllers."""
        if hasattr(self, "_viewer_context"):
            return cast(ViewerContext, self._viewer_context)
        return ViewerContext()

    def _sync_viewer_context(self: Any, *, bump_generation: bool = False) -> ViewerContext:
        """Rebuild ViewerContext from current state; the builder lives in viewer.context."""
        return sync_viewer_context(self, bump_generation=bump_generation)

    def dispose_viewer_resources(self: Any) -> None:
        """Owner-scoped teardown: idempotent, breaks QObject cycles (§7.3)."""
        dispose_viewer_resources(self)

    def qh3_controller_inventory(self: Any) -> list[str]:
        """Names of owner-scoped controllers (lifecycle harness checks they are gone)."""
        return [type(c).__name__ for c in getattr(self, "_all_qh3_controllers", ())]

    @_prof
    def _on_results_overlay_clear(self: Any) -> None:
        self._results_overlay_controller.mark_cleared()
        self._stored_linear_measurements.clear()
        self._clear_persistent_linear_calipers()
        self._emit_stored_linear_measurements()
        self.set_results_overlay("")

    def _on_results_overlay_hide(self: Any) -> None:
        """«Скрыть» — remove the box from the image, keep every measurement.

        Unlike «Очистить» no caliper, contour or Doppler marker is dropped and
        nothing is emitted: the box simply disappears and returns by itself
        when another clip or frame is opened (2026-12-25, item 4).
        """
        self._results_overlay_controller.hide()

    def _on_results_overlay_reset_position(self: Any) -> None:
        self.reset_results_overlay_to_default()

    def _on_results_overlay_pin_toggled(self: Any, pinned: bool) -> None:
        if pinned:
            self._results_overlay_label.setCursor(Qt.CursorShape.ArrowCursor)
            if self._results_overlay_controller.custom_position():
                x_ratio, y_ratio = self._results_overlay_controller.position()
                self.results_overlay_position_changed.emit(x_ratio, y_ratio)
        else:
            self._results_overlay_label.setCursor(Qt.CursorShape.OpenHandCursor)

    def _graphics_content_geometry(self: Any) -> QRect:
        return cast(QRect, self._graphics.geometry())

    def apply_user_preferences(self: Any, preferences: UserPreferences) -> None:
        apply_user_preferences(self, preferences)
