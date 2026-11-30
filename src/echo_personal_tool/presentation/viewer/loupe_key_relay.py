"""The focus-scoped Z-key relay for the cine loupe (extracted from ViewerWidget).

An application-wide Python event filter would force Shiboken to wrap every
event receiver — including QtWebEngine's internal no-RTTI compositor objects.
Instead the relay is installed on the viewer's window and re-attached on every
focus change to just the focused control (never the graphics viewport, never
WebEngine internals), so the loupe shortcut stays available over the gallery
and tool panel without observing unrelated native objects.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QWidget
from shiboken6 import delete as shiboken_delete
from shiboken6 import isValid

from echo_personal_tool.presentation.viewer.graphics_items import _LoupeKeyRelay


def install_loupe_key_relay(v: Any) -> None:
    """Relay Z from the focused control, never from QApplication."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None or v._loupe_key_relay is not None:
        return
    relay = _LoupeKeyRelay(v)
    v._loupe_key_relay = relay
    window = v.window()
    if window is not None and window is not v:
        window.installEventFilter(relay)
        v._loupe_window_target = window
    v._loupe_focus_connection = app.focusChanged.connect(v._update_loupe_key_relay_focus)
    v._update_loupe_key_relay_focus(None, app.focusWidget())


def update_loupe_key_relay_focus(v: Any, _old: QWidget | None, focused: QWidget | None) -> None:
    """Re-attach the relay to the newly focused control."""
    relay = v._loupe_key_relay
    if relay is None:
        return
    previous = getattr(v, "_loupe_focus_widget", None)
    if previous is not None and isValid(previous):
        try:
            previous.removeEventFilter(relay)
        except RuntimeError:
            pass
    v._loupe_focus_widget = None
    if focused is None or not isValid(focused):
        return
    # Do not attach to QtWebEngine internals; the web reference has its own
    # keyboard handling and must not drive the cine loupe.
    if "WebEngine" in focused.metaObject().className():
        return
    if v._graphics is not None and focused in (v._graphics, v._graphics.viewport()):
        return
    focused.installEventFilter(relay)
    v._loupe_focus_widget = focused


def remove_loupe_key_relay(v: Any) -> None:
    """Detach the relay from every target and free it (no deleteLater race)."""
    relay = v._loupe_key_relay
    v._loupe_key_relay = None
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    connection = getattr(v, "_loupe_focus_connection", None)
    if connection is not None and app is not None:
        try:
            app.focusChanged.disconnect(connection)
        except (RuntimeError, TypeError):
            pass
    v._loupe_focus_connection = None
    for target in (getattr(v, "_loupe_focus_widget", None), getattr(v, "_loupe_window_target", None)):
        if target is not None and isValid(target) and relay is not None and isValid(relay):
            try:
                target.removeEventFilter(relay)
            except RuntimeError:
                pass
    v._loupe_focus_widget = None
    v._loupe_window_target = None
    if relay is None:
        return
    relay._viewer = None
    # deleteLater races the between-test gc.collect() and double-frees.
    if isValid(relay):
        shiboken_delete(relay)
