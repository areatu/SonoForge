"""Keyboard dispatch for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: shortcut matching and the dispatch
order for key events live here; the widget keeps only the Qt overrides
(``keyPressEvent`` / ``keyReleaseEvent`` / the app-level loupe relay) as
thin delegates.  The dispatcher owns no state — every hook is a call back
into the viewer or one of its controllers (the magnifier hold remains
owned by ``MagnifierController``, issue 420), so replacing the viewer
rebuilds nothing here.

The dispatch order is historical behaviour, kept verbatim: label picker
first, then the hold-Z magnifier (auto-repeat rejected, Ctrl forbidden),
caliper-drag cancel, PSV vessel tool, finish-tool, vessel cancel,
delete-selection, debug overlay, zoom steps/fit, vessel cycle stepping;
an unconsumed event returns ``False`` and the caller falls back to
``super()``.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QEvent
from PySide6.QtGui import QKeyEvent

from echo_personal_tool.keyboard_shortcuts import event_matches_shortcut


class KeyboardDispatcher:
    """Route key events to viewer actions in the canonical order."""

    def __init__(self, viewer: Any) -> None:
        self._viewer = viewer

    def press(self, event: QKeyEvent) -> bool:
        """Handle one key press; ``True`` when the event was consumed."""
        v = self._viewer
        if v.is_label_picker_visible() and v.handle_label_picker_key(event):
            return True
        if (
            event_matches_shortcut(event, "magnifier_hold", exact_modifiers=False, forbidden_modifiers=("Ctrl",))
            and not event.isAutoRepeat()
        ):
            magnifier = v.magnifier_controller
            if magnifier.enabled:
                # Ownership (issue 420): the controller raises the hold and asks
                # the viewer for the cursor position through its own provider.
                magnifier.set_held(True)
                event.accept()
                return True
        if event_matches_shortcut(event, "cancel_tool", exact_modifiers=False):
            if v._caliper_drag_active:
                v._finish_caliper_node_drag(cancel=True)
                event.accept()
                return True
        if (
            event_matches_shortcut(event, "vessel_psv", exact_modifiers=False, forbidden_modifiers=("Ctrl",))
            and v.is_vessel_available()
        ):
            v.start_vessel_psv()
            event.accept()
            return True
        if event_matches_shortcut(event, "finish_tool", exact_modifiers=False):
            if v.doppler.overlay.vessel_cycle_selection_active() and v.doppler.overlay.assign_vessel_cycle_psv():
                v.accept_vessel_measurement()
                event.accept()
                return True
            if v.doppler.overlay.vessel_status() == "done" and v.is_vessel_available():
                v.accept_vessel_measurement()
                event.accept()
                return True
            if v.contour_state.freehand_recording and v.contour_state.mode_active:
                if v._finish_active_freehand_contour():
                    event.accept()
                    return True
        if event_matches_shortcut(event, "cancel_tool", exact_modifiers=False):
            if v.doppler.overlay.vessel_cycle_selection_active():
                v.doppler.overlay.cancel_vessel_cycle_selection()
                v._vessel_tools_controller.restore_average_label()
                event.accept()
                return True
            if v.doppler.overlay.vessel_status() != "none":
                v.clear_vessel_measurement()
                event.accept()
                return True
        if event_matches_shortcut(event, "delete_selection", exact_modifiers=False):
            if v.doppler.remove_measurement_at_cursor():
                event.accept()
                return True
            if v._delete_selected_caliper():
                event.accept()
                return True
        if event_matches_shortcut(event, "debug_overlay", exact_modifiers=False):
            v.toggle_debug_overlay()
            event.accept()
            return True
        if event_matches_shortcut(event, "zoom_in", exact_modifiers=False, forbidden_modifiers=("Ctrl",)):
            v.zoom.step_mode(1)
            event.accept()
            return True
        if event_matches_shortcut(event, "zoom_out", exact_modifiers=False, forbidden_modifiers=("Ctrl",)):
            v.zoom.step_mode(-1)
            event.accept()
            return True
        if event_matches_shortcut(event, "zoom_fit", exact_modifiers=False, forbidden_modifiers=("Ctrl",)):
            v.zoom.set_mode("fit")
            event.accept()
            return True
        if (
            v.doppler.overlay.vessel_cycle_selection_active()
            and event_matches_shortcut(
                event, "vessel_previous_cycle", exact_modifiers=False, forbidden_modifiers=("Ctrl",)
            )
            and v.doppler.overlay.move_vessel_cycle(-1)
        ):
            v._vessel_tools_controller.update_cycle_selection_label()
            event.accept()
            return True
        if (
            v.doppler.overlay.vessel_cycle_selection_active()
            and event_matches_shortcut(event, "vessel_next_cycle", exact_modifiers=False, forbidden_modifiers=("Ctrl",))
            and v.doppler.overlay.move_vessel_cycle(1)
        ):
            v._vessel_tools_controller.update_cycle_selection_label()
            event.accept()
            return True
        return False

    def release(self, event: QKeyEvent) -> bool:
        """Handle one key release; ``True`` when the event was consumed."""
        if (
            event_matches_shortcut(event, "magnifier_hold", exact_modifiers=False, forbidden_modifiers=("Ctrl",))
            and not event.isAutoRepeat()
        ):
            # set_held(False) drops the hold and hides the lens unless the
            # persistent (linear caliper) mode is armed — all in the owner.
            self._viewer.magnifier_controller.set_held(False)
            event.accept()
            return True
        return False

    def app_key_event(self, watched: object, event: QKeyEvent) -> bool:
        """Relay app-level hold-Z events to the viewer when focus is elsewhere."""
        v = self._viewer
        if not hasattr(v, "_graphics") or v._graphics is None or not v.isVisible():
            return False
        if event.type() not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            return False
        if (
            not event_matches_shortcut(event, "magnifier_hold", exact_modifiers=False, forbidden_modifiers=("Ctrl",))
            or event.isAutoRepeat()
        ):
            return False
        if v._text_input_has_focus():
            return False
        if watched is v._graphics or watched is v._graphics.viewport():
            return False
        if event.type() == QEvent.Type.KeyPress and v._scene_pos_under_cursor() is not None:
            v.keyPressEvent(event)
            return True
        if event.type() == QEvent.Type.KeyRelease and v.magnifier_controller.held:
            v.keyReleaseEvent(event)
            return True
        return False
