"""Frame-wheel navigation for the viewer (extracted from ViewerWidget).

Plain scroll steps through the cine frames (coalesced by the transport's
scroll debounce); Ctrl+scroll zooms the viewport instead — that concern
lives in :meth:`~echo_personal_tool.presentation.viewer.zoom.ViewerZoom.handle_ctrl_wheel`.
Wheel events are duck-typed on purpose: real Qt wheel events carry
``angleDelta``, the historical test fakes carry ``delta``; an event with
neither is not a wheel event we understand, and the widget falls through to
the default ``QWidget.wheelEvent``.
"""

from __future__ import annotations

import logging
import os
import time
from typing import Any

from PySide6.QtCore import Qt

_FREEZE_DIAG = os.environ.get("ECHO_FREEZE_DIAG", "0") == "1"
_diag_log = logging.getLogger("echo_freeze_diag") if _FREEZE_DIAG else None


def handle_wheel(v: Any, ev: Any) -> bool:
    """Route one wheel tick: Ctrl zooms the viewport, plain scroll navigates.

    Returns whether the event was consumed; ``False`` lets the widget fall
    through to the default ``QWidget.wheelEvent``.
    """
    _wt0 = time.perf_counter() if _FREEZE_DIAG else 0
    if v._current_state is None:
        return False
    if hasattr(ev, "angleDelta"):
        delta_y = ev.angleDelta().y()
    elif hasattr(ev, "delta"):
        delta_y = ev.delta()
    else:
        return False
    if delta_y == 0:
        return False

    # Ctrl+Scroll → zoom
    modifiers = ev.modifiers() if hasattr(ev, "modifiers") else Qt.KeyboardModifier.NoModifier
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        return bool(v.zoom.handle_ctrl_wheel(ev, delta_y))

    # Plain scroll → frame navigation
    if v._current_state.total_frames <= 1:
        return False
    step = -1 if delta_y > 0 else 1
    pending = v.transport.pending_scroll_index
    current = pending if pending is not None else v._current_state.current_frame_index
    total = v._current_state.total_frames
    new_index = (current + step) % total
    if new_index == current:
        return False
    ev.accept()
    if _FREEZE_DIAG and _diag_log:
        _diag_log.warning(
            "[wheel] new_idx=%d elapsed=%.3fms",
            new_index,
            (time.perf_counter() - _wt0) * 1000,
        )
    v.transport.queue_scroll(new_index)
    return True
