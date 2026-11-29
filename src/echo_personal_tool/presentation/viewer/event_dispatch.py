"""Graphics-view event dispatch for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: the ``eventFilter`` body for
events on the graphics view (or its viewport) lives here as one
``dispatch_graphics_event`` function; the widget keeps the Qt override
with the badge branch and the graphics-target check as a thin delegate.
The dispatcher owns no state — every step is a call back into the viewer
or one of its controllers — and the order is historical behaviour, kept
verbatim:

* the armed loupe owns a left press (a zoom must not also drop a caliper
  point under the pointer);
* a right press rolls back the last freehand segment, then names a
  committed general-tools point, then starts the radial-menu gesture,
  and always ends in the save context menu;
* a mouse move drives the radial gesture, the contour hover (only while
  no drag session runs) and the loupe following the held cursor;
* a resize re-positions the hint bar; a left release finishes a contour
  node drag, a right release ends the radial gesture;
* key presses/releases are forwarded to the widget's own handlers —
  pyqtgraph's GraphicsView eats them by sending them to the scene.

Returns ``True`` when the event was consumed; the caller falls back to
``super().eventFilter`` otherwise.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent, Qt

from echo_personal_tool.presentation.viewer.point_label_menu import offer_point


def dispatch_graphics_event(viewer: Any, watched: object, event: Any) -> bool:
    """Handle one event on the graphics view; ``True`` when consumed."""
    if (
        viewer.zoom.loupe_active
        and event.type() == QEvent.Type.MouseButtonPress
        and event.button() == Qt.MouseButton.LeftButton
        and hasattr(event, "position")
        and viewer.zoom.loupe_click(event)
    ):
        # The loupe owns the left click while it is armed: a zoom must not
        # also drop a caliper point on the frame under the pointer.
        return True
    if event.type() == QEvent.Type.MouseButtonPress:
        if event.button() == Qt.MouseButton.RightButton:
            # Freehand: right-click rolls back the last segment (B)
            # instead of opening the save menu while a stroke is drawn.
            if viewer.rollback_freehand_segment():
                return True
            # A right-click on a committed general-tools point names it
            # (item 1) instead of starting the radial gesture.
            if offer_point(viewer, event.globalPosition()):
                return True
            # an idle right-press starts the radial-menu gesture
            # (three controller entry points; the window owns it).
            if (
                viewer.radial_controller is not None
                and not viewer.contour_state.mode_active
                and not viewer.contour_state.freehand_recording
                and viewer.radial_controller.on_right_press(event.globalPosition())
            ):
                return True
            viewer._show_save_context_menu(event)
            return True
    if event.type() == QEvent.Type.MouseMove:
        if (
            viewer.radial_controller is not None
            and viewer.radial_controller.gesture_active
            and hasattr(event, "globalPosition")
            and viewer.radial_controller.on_pointer_move(event.globalPosition())
        ):
            return True
        if viewer._drag_session is None and hasattr(event, "globalPosition"):
            viewer._handle_contour_hover_at_global(event.globalPosition())
        # Keep the loupe glued to the cursor while Z is held: some
        # platforms do not deliver scene.sigMouseMoved reliably.
        magnifier = viewer.magnifier_controller
        if (
            magnifier.lens is not None
            and (magnifier.held or magnifier.persistent_active)
            and hasattr(event, "position")
        ):
            viewer._update_magnifier_loupe(viewer._graphics.mapToScene(event.position().toPoint()))
    if event.type() == QEvent.Type.Resize:
        viewer._position_hint_bar()
    if (
        event.type() == QEvent.Type.MouseButtonRelease
        and event.button() == Qt.MouseButton.LeftButton
        and viewer._drag_session is not None
        and hasattr(event, "globalPosition")
    ):
        viewer._handle_contour_drag_release_from_global(event.globalPosition())
    if (
        event.type() == QEvent.Type.MouseButtonRelease
        and event.button() == Qt.MouseButton.RightButton
        and viewer.radial_controller is not None
        and hasattr(event, "globalPosition")
        and viewer.radial_controller.on_right_release(event.globalPosition())
    ):
        return True
    # Forward key events (Delete/Backspace/Escape) so they reach
    # ViewerWidget.keyPressEvent — pyqtgraph.GraphicsView eats them
    # by sending them to the scene, which ignores unhandled ones.
    if event.type() == QEvent.Type.KeyPress:
        viewer.keyPressEvent(event)
        return bool(event.isAccepted())
    if event.type() == QEvent.Type.KeyRelease:
        viewer.keyReleaseEvent(event)
        return bool(event.isAccepted())
    return False
