"""Style sheets of the viewer's Qt overlay labels (moved from viewer_widget).

The tool-hint strip drawn in the viewport's black letterbox and the plain
frame-overlay notice label.  The results box has its own builder,
``viewer.user_preferences._results_overlay_style``, because its font size
and opacity follow the user preferences.
"""

from __future__ import annotations

from typing import Final

#: Plain frame-overlay notice (top-left label over the image).
DEFAULT_OVERLAY_STYLE: Final = (
    "background-color: rgba(0, 0, 0, 180); color: #f5f5f5; padding: 8px; font-size: 12px; border: 1px solid #4caf50;"
)


def hint_bar_style() -> str:
    """Tool-hint overlay style: readable on the viewer's black letterbox."""
    return (
        "QLabel#viewerHintBar {"
        " background: #000000; color: #eaeaea;"
        " padding: 4px 12px; font-size: 15px; font-weight: 600;"
        " border: none; }"
    )
