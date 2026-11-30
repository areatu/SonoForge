"""Unit tests for rendering a committed contour (seam 47).

``presentation.viewer.contour_render.create_contour_render`` builds the
z=20 contour line, the z=19 MA chord for open arcs, the draggable node
handles and the Simpson lines for confirmed LV open arcs.  Real pg items
against a QApplication (module fixture); the pen/xy/simpson collaborators
are fakes.
"""

from __future__ import annotations

from types import SimpleNamespace

import pyqtgraph as pg
import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer.contour_render import create_contour_render

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _qapp():
    """pg.PlotDataItem and node items construct Qt objects: an app must exist."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


PEN = pg.mkPen("#ffb300")
MA_PEN = pg.mkPen("#00b3ff")


class FakeViewer:
    def __init__(self) -> None:
        self.added: list = []
        self.simpson: list[Contour] = []
        self._view = SimpleNamespace(addItem=self.added.append)
        self._contour_pen_ma = MA_PEN

    def _contour_pen_for(self, contour: Contour) -> pg.QtGui.QPen:
        return PEN

    def _contour_xy(self, contour: Contour, *, closed: bool) -> tuple[list, list]:
        xs = [p[0] for p in contour.points]
        ys = [p[1] for p in contour.points]
        if closed and contour.points:
            xs = xs + [xs[0]]
            ys = ys + [ys[0]]
        return xs, ys

    def _append_simpson_lines(self, contour: Contour) -> None:
        self.simpson.append(contour)


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def _closed_contour() -> Contour:
    return Contour(
        phase="GEN",
        view="A4C",
        chamber="AREA",
        points=[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)],
    )


def _open_contour(**kw) -> Contour:
    return Contour(
        phase="ED",
        view="A4C",
        chamber=kw.get("chamber", "LV"),
        points=[(5.0, 1.0), (6.0, 2.0), (7.0, 3.0)],
        mitral_annulus=((0.0, 0.0), (10.0, 0.0)),
        apex_landmark=(5.0, 10.0),
        review_pending=kw.get("review_pending", False),
    )


def test_a_closed_contour_is_drawn_closed_without_an_ma_chord(owner: FakeViewer) -> None:
    line, ma, nodes = create_contour_render(owner, _closed_contour(), 0)
    assert ma is None
    assert owner.added[0] is line
    xs, ys = line.getData()
    assert list(xs) == [0.0, 10.0, 10.0, 0.0, 0.0]  # first point repeated by the closure
    assert line.zValue() == 20
    assert len(nodes) == 4
    assert len(owner.added) == 5  # line + 4 nodes
    assert owner.simpson == []


def test_an_open_arc_gets_the_ma_chord_and_the_simpson_lines(owner: FakeViewer) -> None:
    contour = _open_contour()
    line, ma, nodes = create_contour_render(owner, contour, 2)
    assert ma is not None
    assert ma.zValue() == 19
    xs, ys = ma.getData()
    assert list(xs) == [0.0, 10.0]
    assert list(ys) == [0.0, 0.0]
    assert owner.simpson == [contour]
    assert len(nodes) == 3


def test_the_simpson_lines_need_a_confirmed_lv_open_arc(owner: FakeViewer) -> None:
    owner2 = FakeViewer()
    create_contour_render(owner2, _open_contour(chamber="LA"), 0)
    assert owner2.simpson == []
    owner3 = FakeViewer()
    create_contour_render(owner3, _open_contour(review_pending=True), 0)
    assert owner3.simpson == []


def test_the_nodes_carry_their_indices(owner: FakeViewer) -> None:
    contour = _closed_contour()
    _line, _ma, nodes = create_contour_render(owner, contour, 3)
    assert [node._point_index for node in nodes] == [0, 1, 2, 3]
    assert all(node._contour_index == 3 for node in nodes)
    assert all(node.zValue() == 30 for node in nodes)


def test_a_contour_without_points_renders_only_the_line(owner: FakeViewer) -> None:
    contour = Contour(phase="GEN", view="A4C", chamber="AREA", points=[])
    line, ma, nodes = create_contour_render(owner, contour, 0)
    assert ma is None
    assert nodes == []
    assert owner.added == [line]
