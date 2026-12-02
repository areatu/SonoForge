"""The tool-button dispatch (extracted from MainWindow).

The one entry of both views: a measurement button carries the payload
of its catalogue entry into ``_on_measure_action`` (arming the freehand
area-tool mode for the freehand pair, restoring the stored preference
for the plain pair and remembering the last contour button), and a mode
button calls the handler its own shortcut is bound to.  The prepared
draw cancels and the active-button sync runs on every dispatch.
"""

from __future__ import annotations

import logging
from typing import Any

from echo_personal_tool.presentation.tool_buttons import buttons as tool_buttons

logger = logging.getLogger(__name__)


def on_tool_button_requested(w: Any, button_id: str) -> None:
    """The one entry of both views (D-09 TP).

    A measurement button carries the payload of its catalog entry and ends in
    :meth:`_on_measure_action` — the same sink the Measures menu and the panel
    use; a mode button calls the handler its own shortcut is bound to, so a
    click and the key cannot drift apart.
    """
    spec = tool_buttons.tool_button_spec(button_id)
    if spec is None:
        logger.warning("unknown tool button: %s", button_id)
        return
    payload = tool_buttons.payload(spec)
    if payload is not None:
        if spec.id in {"freehand_area", "freehand_volume"}:
            # The freehand pair arms the General tool in stroke mode for
            # this drawing; the preference itself stays untouched.
            w._viewer.set_area_tool_mode("freehand")
        elif spec.id in {"tool.area", "tool.volume"}:
            # Plain pair: back to the stored preference after a freehand use.
            w._viewer.set_area_tool_mode(getattr(w._user_preferences, "area_tool_mode", "click"))
        w._last_contour_button = (
            spec.id if spec.id in {"tool.area", "tool.volume", "freehand_area", "freehand_volume"} else None
        )
        w._on_measure_action(payload.action, payload.view, payload.phase, payload.extra)
        w._sync_tool_button_active()
        return
    handler = w._tool_button_handlers().get(spec.ref)
    if handler is None:
        logger.warning("tool button %s has no handler", button_id)
        return
    w._prepared_draw.cancel()
    handler()
    w._sync_tool_button_active()
