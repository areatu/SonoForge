"""The tool-hint strip in the viewport letterbox (extracted from ViewerWidget).

The strip is a mouse-transparent label pinned to the bottom of the graphics
viewport (the black band under the aspect-locked image).  It is built in the
last construction phase, but ``set_hint`` may be called earlier (the zoom
owner gets it as a callback), so every entry point tolerates a missing bar.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.presentation.viewer.overlay_styles import hint_bar_style


def show_hint(v: Any, text: str) -> None:
    """Show ``text`` in the strip; empty text hides it (idle keeps the letterbox clean)."""
    bar = getattr(v, "_hint_bar", None)
    if bar is None:
        return
    bar.setText(text)
    if text:
        v._position_hint_bar()
        bar.show()
        bar.raise_()
    else:
        bar.hide()


def position_hint_bar(v: Any) -> None:
    """Pin the strip to the bottom edge of the image viewport, full width."""
    bar = getattr(v, "_hint_bar", None)
    if bar is None:
        return
    viewport = v._graphics.viewport()
    if viewport is None:
        return
    height = bar.height()
    bar.setGeometry(0, max(0, viewport.height() - height), viewport.width(), height)


def refresh_hint_theme(v: Any) -> None:
    """Re-apply the strip style after a theme switch and re-pin it."""
    bar = getattr(v, "_hint_bar", None)
    if bar is None:
        return
    bar.setStyleSheet(hint_bar_style())
    v._position_hint_bar()
