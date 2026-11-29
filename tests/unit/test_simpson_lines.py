"""Unit tests for the Simpson-lines rendering seam.

``simpson_lines`` draws the central axis and the transverse disk lines
of the Simpson biplane method from a closed LV contour.  These tests
script the calculator at its source module (the seam imports it inside
the call) and use a recording fake owner with real pyqtgraph items, so
the draw count, the item accumulation on the widget list and the
clear-before-redraw stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pyqtgraph as pg
import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer.simpson_lines import (
    append_simpson_lines,
    update_simpson_lines,
)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def qapp() -> Any:
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class FakeView:
    def __init__(self) -> None:
        self.added: list[Any] = []
        self.removed: list[Any] = []

    def addItem(self, item: Any) -> None:
        self.added.append(item)

    def removeItem(self, item: Any) -> None:
        self.removed.append(item)


class FakeViewer:
    """Recording stand-in; the item list is the widget's own state."""

    def __init__(self) -> None:
        self._view = FakeView()
        self._contour_simpson_items: list[Any] = []
        self._contour_pen_simpson = pg.mkPen("white")


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


@pytest.fixture()
def calculator(monkeypatch: pytest.MonkeyPatch):
    """Script ``compute_simpson_lines`` at its source module."""

    def install(result: Any) -> list[Any]:
        calls: list[Any] = []

        def fake(contour: Any) -> Any:
            calls.append(contour)
            return result

        monkeypatch.setattr("echo_personal_tool.domain.calculations.lvef_simpson.compute_simpson_lines", fake)
        return calls

    return install


def _lines(disk_count: int = 2) -> SimpleNamespace:
    return SimpleNamespace(
        central_line=((0.0, 0.0), (10.0, 2.0)),
        disk_lines=[((1.0, -1.0), (1.0, 1.0)), ((5.0, -1.5), (5.0, 1.5))][:disk_count],
    )


def test_append_draws_axis_and_disks(owner: FakeViewer, calculator: Any) -> None:
    calls = calculator(_lines())
    contour = Contour(phase="ED", points=[(0.0, 0.0)])
    append_simpson_lines(owner, contour)
    assert calls == [contour]
    assert len(owner._view.added) == 3  # axis + 2 disks
    assert len(owner._contour_simpson_items) == 3
    axis = owner._contour_simpson_items[0]
    assert list(axis.xData) == [0.0, 10.0]
    assert list(axis.yData) == [0.0, 2.0]
    for item in owner._contour_simpson_items:
        assert item.zValue() == 15


def test_append_without_lines_is_noop(owner: FakeViewer, calculator: Any) -> None:
    calculator(None)
    append_simpson_lines(owner, Contour(phase="ED"))
    assert owner._view.added == []
    assert owner._contour_simpson_items == []


def test_update_clears_then_redraws(owner: FakeViewer, calculator: Any) -> None:
    calculator(_lines())
    update_simpson_lines(owner, 0, Contour(phase="ED"))
    stale = list(owner._contour_simpson_items)
    fresh = _lines(disk_count=1)
    calculator(fresh)
    update_simpson_lines(owner, 0, Contour(phase="ES"))
    assert owner._view.removed == stale
    assert len(owner._contour_simpson_items) == 2  # axis + 1 disk
    assert all(item not in stale for item in owner._contour_simpson_items)


def test_update_without_lines_clears_only(owner: FakeViewer, calculator: Any) -> None:
    calculator(_lines())
    update_simpson_lines(owner, 0, Contour(phase="ED"))
    stale = list(owner._contour_simpson_items)
    calculator(None)
    update_simpson_lines(owner, 0, Contour(phase="ED"))
    assert owner._view.removed == stale
    assert owner._contour_simpson_items == []
    assert owner._view.added == stale  # nothing new drawn
