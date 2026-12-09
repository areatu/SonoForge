"""Keyboard routing for ``MainWindow`` (extracted).

One ordered chain decides which consumer gets a key press: the viewer's
label picker, the multiview blocked-shortcut guard, the tool-panel
favourites, the panel search, playback gating, the measurement and
contour tool shortcuts, deletion and cancellation, and the ghost-overlay
keys.  Unmatched keys fall through (``False``) so Qt keeps routing them.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent

from echo_personal_tool.application.localization import tr
from echo_personal_tool.keyboard_shortcuts import (
    event_matches_shortcut,
    favorite_shortcut_index,
    shortcut_label,
    shortcuts_for_profile,
)

_KeyHandler = Callable[[Any, Any, QKeyEvent], bool]


def _handle_label_picker(w: Any, v: Any, event: QKeyEvent) -> bool:
    if v.is_label_picker_visible() and v.handle_label_picker_key(event):
        return True
    return False


def _handle_multiview_blocked(w: Any, event: QKeyEvent) -> bool:
    active_shortcut_ids = {shortcut.id for shortcut in shortcuts_for_profile(w._profile_name)}
    blocked = any(
        shortcut_id in active_shortcut_ids and event_matches_shortcut(event, shortcut_id)
        for shortcut_id in w._MULTIVIEW_BLOCKED_SHORTCUTS
    )
    if not blocked or not w._multiview_tool_blocked("hotkey"):
        return False
    event.accept()
    return True


def _handle_favorite_shortcut(w: Any, event: QKeyEvent) -> bool:
    if not w._tool_panel.is_v2 or event.isAutoRepeat():
        return False
    favorite_index = favorite_shortcut_index(event)
    if favorite_index is None or not w._tool_panel.activate_favorite(favorite_index):
        return False
    # The favourites' visible 1–9 badges must work while the user is
    # focused on the image, not only after tabbing into the panel.
    event.accept()
    return True


def _handle_multiview_or_favorite(w: Any, _v: Any, event: QKeyEvent) -> bool:
    if w._multiview_enabled():
        return _handle_multiview_blocked(w, event)
    return _handle_favorite_shortcut(w, event)


def _handle_panel_search(w: Any, _v: Any, event: QKeyEvent) -> bool:
    if event_matches_shortcut(event, "panel_search") and not event.isAutoRepeat():
        if getattr(w._tool_panel, "is_v2", False):
            w._focus_panel_search()
            event.accept()
            return True
    return False


def _handle_playback(w: Any, _v: Any, event: QKeyEvent) -> bool:
    if not event_matches_shortcut(event, "play_pause", exact_modifiers=False):
        return False
    if w._controller.state_manager.snapshot.decode_in_progress:
        event.accept()
        return True
    if w._multiview_enabled():
        # Space drives shared playback in sync modes and the active pane's own
        # playback in independent mode (spec §5.3).
        w._multiview.toggle_play(w._multiview.session.active_pane)
    else:
        w._controller.toggle_playback()
    event.accept()
    return True


def _handle_caliper_shortcuts(w: Any, v: Any, event: QKeyEvent) -> bool:
    if event_matches_shortcut(event, "caliper"):
        v.toggle_linear_caliper()
        w._sync_tool_button_active()
        event.accept()
        return True
    if event_matches_shortcut(event, "calibration_toggle"):
        # One implementation for the key and the button (D-09 TP).
        w._toggle_calibration_tool()
        event.accept()
        return True
    if event_matches_shortcut(event, "calibration_clear"):
        w._controller.clear_manual_calibration()
        event.accept()
        return True
    if event_matches_shortcut(event, "cycle_caliper_label"):
        v.cycle_caliper_label()
        event.accept()
        return True
    return False


def _handle_contour_shortcuts(w: Any, v: Any, event: QKeyEvent) -> bool:
    if event_matches_shortcut(event, "manual_contour"):
        if v.start_contour():
            w._show_hint("Manual contour: click MA septal, lateral, then arc")
        else:
            w._show_status("Load a frame first (or finish the active contour)")
        w._sync_tool_button_active()
        event.accept()
        return True
    if event_matches_shortcut(event, "model_contour"):
        if v.doppler.get_tool_mode() != "none":
            v.doppler.set_tool_mode("peak")
            w._show_hint(f"Doppler peak ({shortcut_label('model_contour')})")
        elif v.start_model_contour():
            w._show_hint("MBS-lite: click MA septal, lateral, then apex")
        else:
            w._show_status("Load a frame first (or finish the active contour)")
        w._sync_tool_button_active()
        event.accept()
        return True
    return False


def _handle_doppler_shortcuts(w: Any, v: Any, event: QKeyEvent) -> bool:
    if event_matches_shortcut(event, "doppler_interval"):
        w._start_doppler_interval_tool()
        event.accept()
        return True
    if event_matches_shortcut(event, "vti_trace"):
        if w._ensure_doppler_ready(require_time=True):
            w._on_doppler_trace_tool("VTI")
        w._sync_tool_button_active()
        event.accept()
        return True
    if event_matches_shortcut(event, "refine_contour"):
        w._refine_active_contour()
        event.accept()
        return True
    if w._profile_capabilities.ai_segmentation and event_matches_shortcut(event, "auto_segment"):
        w._request_auto_segment_shortcut()
        event.accept()
        return True
    return False


def _handle_finish_tool(w: Any, v: Any, event: QKeyEvent) -> bool:
    if not event_matches_shortcut(event, "finish_tool", exact_modifiers=False):
        return False
    trace_active = v.doppler.get_tool_mode() == "trace"
    if trace_active and v.doppler.finish_trace():
        w._sync_tool_button_active()
        event.accept()
        return True
    if v.finish_contour():
        w._sync_tool_button_active()
        event.accept()
        return True
    return False


def _handle_delete_selection(w: Any, v: Any, event: QKeyEvent) -> bool:
    if (
        event_matches_shortcut(event, "delete_selection", exact_modifiers=False)
        and event.key() == Qt.Key.Key_Backspace
        and v.rollback_freehand_segment()
    ):
        event.accept()
        return True
    if not event_matches_shortcut(event, "delete_selection", exact_modifiers=False):
        return False
    if v._delete_selected_caliper():
        w._show_status(tr("status.caliper_deleted"))
        event.accept()
        return True
    if v.delete_contour_for_current_phase():
        w._controller.on_contours_changed(v.contours())
        w._show_status(tr("status.contour_deleted"))
    event.accept()
    return True


def _handle_cancel_tool(w: Any, _v: Any, event: QKeyEvent) -> bool:
    if not event_matches_shortcut(event, "cancel_tool", exact_modifiers=False):
        return False
    w._cancel_active_tool()
    w._sync_tool_button_active()
    event.accept()
    return True


def _handle_ghost_shortcuts(w: Any, v: Any, event: QKeyEvent) -> bool:
    if event_matches_shortcut(event, "ghost_toggle"):
        mode = v.toggle_ghost_mode()
        w._show_hint(f"Ghost: {mode}")
        event.accept()
        return True
    if event_matches_shortcut(event, "ghost_neighbor"):
        v.set_ghost_mode("neighbor")
        w._show_hint("Ghost: neighbor")
        event.accept()
        return True
    if event_matches_shortcut(event, "ghost_previous", exact_modifiers=False):
        v.cycle_neighbor_ghost(-1)
        w._show_hint(f"Ghost: neighbor {v.ghost_mode}")
        event.accept()
        return True
    if event_matches_shortcut(event, "ghost_next", exact_modifiers=False):
        v.cycle_neighbor_ghost(1)
        w._show_hint(f"Ghost: neighbor {v.ghost_mode}")
        event.accept()
        return True
    return False


_HANDLERS: tuple[_KeyHandler, ...] = (
    _handle_label_picker,
    _handle_multiview_or_favorite,
    _handle_panel_search,
    _handle_playback,
    _handle_caliper_shortcuts,
    _handle_contour_shortcuts,
    _handle_doppler_shortcuts,
    _handle_finish_tool,
    _handle_delete_selection,
    _handle_cancel_tool,
    _handle_ghost_shortcuts,
)


def handle_key_press(w: Any, event: QKeyEvent) -> bool:
    """Route one key press through the ordered shortcut handlers."""
    v = w._active_viewer or w._viewer
    for handler in _HANDLERS:
        if handler(w, v, event):
            return True
    return False
