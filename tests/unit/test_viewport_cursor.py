"""Unit tests for the viewport cursor arbitration (seam 67).

``presentation.viewer.viewport_cursor`` picks one cursor for the graphics
viewport: the magnifier loupe cursor while the loupe is active, the cross
cursor for the M-mode scan line, and unset otherwise.  A missing graphics
panel or viewport leaves everything untouched.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt

from echo_personal_tool.presentation.viewer import viewport_cursor

pytestmark = pytest.mark.gui


class FakeViewport:
    def __init__(self) -> None:
        self.events: list = []

    def setCursor(self, cursor) -> None:
        self.events.append(("set", cursor))

    def unsetCursor(self) -> None:
        self.events.append(("unset",))


LOUPE_CURSOR = "loupe-cursor"


def _viewer(*, graphics_viewport=None, loupe: bool = False, mmode_line: bool = False):
    viewport = graphics_viewport if graphics_viewport is not False else None
    graphics = None if viewport is None else SimpleNamespace(viewport=lambda: viewport)
    return SimpleNamespace(
        _graphics=graphics,
        zoom=SimpleNamespace(loupe_active=loupe),
        mmode=SimpleNamespace(line_active=mmode_line),
    )


def test_a_missing_graphics_panel_leaves_the_cursor_alone() -> None:
    v = _viewer(graphics_viewport=False)
    assert viewport_cursor.apply_viewport_cursor(v) is None


def test_a_missing_viewport_leaves_the_cursor_alone(monkeypatch) -> None:
    seen: list = []
    monkeypatch.setattr(viewport_cursor, "magnifier_cursor", lambda: seen.append(1))
    graphics = SimpleNamespace(viewport=lambda: None)
    v = SimpleNamespace(
        _graphics=graphics, zoom=SimpleNamespace(loupe_active=True), mmode=SimpleNamespace(line_active=False)
    )
    viewport_cursor.apply_viewport_cursor(v)
    assert seen == []


def test_the_loupe_sets_the_magnifier_cursor(monkeypatch) -> None:
    viewport = FakeViewport()
    monkeypatch.setattr(viewport_cursor, "magnifier_cursor", lambda: LOUPE_CURSOR)
    v = _viewer(graphics_viewport=viewport, loupe=True)
    viewport_cursor.apply_viewport_cursor(v)
    assert viewport.events == [("set", LOUPE_CURSOR)]


def test_the_mmode_scan_line_sets_the_cross_cursor(monkeypatch) -> None:
    viewport = FakeViewport()
    seen: list = []
    monkeypatch.setattr(viewport_cursor, "magnifier_cursor", lambda: seen.append(1))
    v = _viewer(graphics_viewport=viewport, mmode_line=True)
    viewport_cursor.apply_viewport_cursor(v)
    assert len(viewport.events) == 1
    kind, cursor = viewport.events[0]
    assert kind == "set"
    assert str(cursor) == str(Qt.CursorShape.CrossCursor)
    assert seen == []


def test_the_default_state_unsets_the_cursor(monkeypatch) -> None:
    viewport = FakeViewport()
    seen: list = []
    monkeypatch.setattr(viewport_cursor, "magnifier_cursor", lambda: seen.append(1))
    v = _viewer(graphics_viewport=viewport)
    viewport_cursor.apply_viewport_cursor(v)
    assert viewport.events == [("unset",)]
    assert seen == []


def test_the_loupe_wins_over_the_mmode_scan_line(monkeypatch) -> None:
    viewport = FakeViewport()
    monkeypatch.setattr(viewport_cursor, "magnifier_cursor", lambda: LOUPE_CURSOR)
    v = _viewer(graphics_viewport=viewport, loupe=True, mmode_line=True)
    viewport_cursor.apply_viewport_cursor(v)
    assert viewport.events == [("set", LOUPE_CURSOR)]
