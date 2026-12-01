"""The viewport cursor arbitration (extracted from ViewerWidget).

One pointer for the image area: loupe > M-mode scan line > default.
Children of the ViewerWidget (buttons, slider, labels) do not inherit
this cursor because it is set on the graphics viewport alone — exactly
the pattern the magnifier tool already used.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt

from echo_personal_tool.presentation.magnifier_cursor import magnifier_cursor


def apply_viewport_cursor(v: Any) -> None:
    """Pick the viewport cursor for the current tool state."""
    viewport = v._graphics.viewport() if v._graphics is not None else None
    if viewport is None:
        return
    if v.zoom.loupe_active:
        viewport.setCursor(magnifier_cursor())
    elif v.mmode.line_active or getattr(v, "_linear_caliper_active", False):
        viewport.setCursor(Qt.CursorShape.CrossCursor)
    else:
        viewport.unsetCursor()

    # NOTE: Do NOT emit mmode_line_completed here — it triggers expensive
    # recalculate_from_frames on every mouse-move. Only emit on drag end.
