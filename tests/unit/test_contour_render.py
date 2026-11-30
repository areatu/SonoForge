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


def test_contour_xy_samples_a_closed_manual_polygon_spline() -> None:
    from echo_personal_tool.domain.models import Contour as _C
    from echo_personal_tool.presentation.viewer.contour_render import contour_xy

    contour = _C(phase="ED", view="A4C", chamber="LV", points=[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)])
    xs, ys = contour_xy(contour, closed=True)
    assert len(xs) >= 128  # spline-sampled, not raw
    assert xs[0] == pytest.approx(0.0, abs=1e-6)  # the spline starts at the first point
    open_xs = contour_xy(contour, closed=False)[0]
    assert len(open_xs) >= 128 and open_xs[0] == pytest.approx(0.0, abs=1e-6)


def test_contour_xy_is_raw_for_polygons_and_open_arcs() -> None:
    from echo_personal_tool.presentation.viewer.contour_render import contour_xy

    polygon = _closed_contour()  # planimeter AREA polygon
    xs, ys = contour_xy(polygon, closed=True)
    assert (xs, ys) == ([0.0, 10.0, 10.0, 0.0, 0.0], [0.0, 0.0, 10.0, 10.0, 0.0])
    arc = _open_contour()
    xs, ys = contour_xy(arc)
    assert (xs, ys) == ([5.0, 6.0, 7.0], [1.0, 2.0, 3.0])


def test_contour_xy_without_points_is_empty() -> None:
    from echo_personal_tool.presentation.viewer.contour_render import contour_xy

    assert contour_xy(Contour(phase="ED", view="A4C", chamber="LV", points=[])) == ([], [])


class _Item:
    def __init__(self) -> None:
        self.pens: list = []
        self.data: list = []
        self.brushes: list = []

    def setPen(self, pen) -> None:  # noqa: N802
        self.pens.append(pen)

    def setBrush(self, brush) -> None:  # noqa: N802
        self.brushes.append(brush)

    def setData(self, xs, ys) -> None:
        self.data.append((list(xs), list(ys)))


def _render_viewer(*contours: Contour) -> SimpleNamespace:
    v = SimpleNamespace()
    v._active_contour_item = _Item()
    v._active_ma_chord_item = _Item()
    v.contour_state = SimpleNamespace(visible=list(contours))
    v._contour_items = [_Item() for _ in contours]
    v._contour_ma_items = [_Item() for _ in contours]
    v._contour_nodes = [[_Item()] for _ in contours]
    v._contour_pen_for = lambda _c: PEN
    v._contour_pen_manual = PEN
    v._contour_pen_ma = MA_PEN
    v.simpson: list[tuple[int, Contour]] = []
    v._update_simpson_lines = lambda idx, c: v.simpson.append((idx, c))
    return v


def test_refresh_rendered_contour_geometry_samples_when_idle() -> None:
    from echo_personal_tool.presentation.viewer.contour_render import refresh_rendered_contour_geometry

    contour = Contour(phase="ED", view="A4C", chamber="LV", points=[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)])
    v = _render_viewer(contour)
    refresh_rendered_contour_geometry(v, 0)
    xs, ys = v._contour_items[0].data[-1]
    assert len(xs) >= 128  # idle → spline path
    assert v.simpson == []  # closed polygon: no Simpson lines (open-arc-only)


def test_refresh_rendered_contour_geometry_is_raw_during_drag() -> None:
    from echo_personal_tool.domain.models import Contour as _C
    from echo_personal_tool.presentation.viewer.contour_render import refresh_rendered_contour_geometry

    area = _C(phase="GEN", view="A4C", chamber="AREA", points=[(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)])
    v = _render_viewer(area)
    refresh_rendered_contour_geometry(v, 0, during_drag=True)
    xs, ys = v._contour_items[0].data[-1]
    # 3-point polygon drawn raw, first point repeated by the closure
    assert (xs, ys) == ([0.0, 10.0, 10.0, 0.0], [0.0, 0.0, 10.0, 0.0])
    assert v.simpson == []


def test_refresh_rendered_contour_geometry_guards_bad_indices() -> None:
    from echo_personal_tool.presentation.viewer.contour_render import refresh_rendered_contour_geometry

    v = _render_viewer(_closed_contour())
    refresh_rendered_contour_geometry(v, -1)
    refresh_rendered_contour_geometry(v, 5)
    assert v._contour_items[0].data == []


def test_refresh_rendered_contour_pens_reapplies_every_layer() -> None:
    from echo_personal_tool.presentation.viewer.contour_render import refresh_rendered_contour_pens

    v = _render_viewer(_closed_contour(), _closed_contour())
    refresh_rendered_contour_pens(v)
    assert v._contour_items[0].pens == [PEN]  # per-contour item, one repaint
    assert v._contour_items[1].pens == [PEN]
    assert v._contour_ma_items[0].pens == [MA_PEN]
    assert v._contour_ma_items[1].pens == [MA_PEN]
    assert v._contour_nodes[0][0].pens == [PEN]
    assert len(v._contour_nodes[0][0].brushes) == 1
    assert v._active_contour_item.pens == [PEN]


def test_rebuild_contour_pens_sets_the_five_pen_fields() -> None:
    from types import SimpleNamespace as _NS

    from echo_personal_tool.presentation.viewer.contour_render import rebuild_contour_pens

    prefs = _NS(contour_pen_manual_width=2.0, contour_pen_ai_width=1.0, contour_pen_simpson_width=3.0)
    v = _NS()
    rebuild_contour_pens(v, prefs)
    for name in (
        "_contour_pen_manual",
        "_contour_pen_ai",
        "_contour_pen_ai_pending",
        "_contour_pen_model",
        "_contour_pen_ma",
    ):
        assert getattr(v, name) is not None
    assert v._contour_pen_ai_pending.style().name == "DashLine"
    assert v._contour_pen_ma.style().name == "DashLine"


def _state_viewer(contours: list[Contour], *, frame_index: int | None, uid: str | None) -> SimpleNamespace:

    v = SimpleNamespace()
    removed: list = []
    v._view = SimpleNamespace(removeItem=removed.append)
    v._contour_items = []
    v._contour_ma_items = []
    v._contour_nodes = []
    v._contour_simpson_items = []
    v.contour_state = SimpleNamespace(visible=[], stored=list(contours))
    v.current_state_frames: list = []
    v._current_state = None if frame_index is None else SimpleNamespace(current_frame_index=frame_index)
    v.current_instance_uid = lambda: uid
    v.render_calls: list[Contour] = []

    def fake_create(contour: Contour, index: int):
        v.render_calls.append(contour)
        return _Item(), None, []

    v._create_contour_render = fake_create
    v.reindexed = 0
    v._reindex_contour_nodes = lambda: v.reindexed.__class__(v.reindexed + 1)  # int is immutable; count via list
    counter = [0]

    def _reindex() -> None:
        counter[0] += 1

    v._reindex_contour_nodes = _reindex
    v.reindex_counter = counter
    return v


def test_render_for_current_frame_filters_by_frame_and_uid() -> None:
    from echo_personal_tool.presentation.viewer.contour_render import render_contours_for_current_frame

    ed_this = Contour(phase="ED", view="A4C", chamber="LV", points=[(0.0, 0.0)], frame_index=3, sop_instance_uid="u1")
    ed_other = Contour(phase="ED", view="A4C", chamber="LV", points=[(1.0, 0.0)], frame_index=3, sop_instance_uid="u2")
    es = Contour(phase="ES", view="A4C", chamber="LV", points=[(2.0, 0.0)], frame_index=4, sop_instance_uid="u1")
    v = _state_viewer([ed_this, ed_other, es], frame_index=3, uid="u1")
    render_contours_for_current_frame(v)
    assert v.render_calls == [ed_this]  # frame + instance match only
    assert v.contour_state.visible == [ed_this]
    assert v.reindex_counter == [1]


def test_render_without_state_shows_every_stored_contour() -> None:
    from echo_personal_tool.presentation.viewer.contour_render import render_contours_for_current_frame

    a = Contour(phase="ED", view="A4C", chamber="LV", points=[(0.0, 0.0)], frame_index=None, sop_instance_uid="u1")
    b = Contour(phase="ES", view="A4C", chamber="LV", points=[(1.0, 0.0)], frame_index=9, sop_instance_uid="u9")
    v = _state_viewer([a, b], frame_index=None, uid=None)
    render_contours_for_current_frame(v)
    assert v.render_calls == [a, b]


def test_render_tolerates_legacy_contours_without_uid() -> None:
    from echo_personal_tool.presentation.viewer.contour_render import render_contours_for_current_frame

    legacy = Contour(phase="ED", view="A4C", chamber="LV", points=[(0.0, 0.0)], frame_index=3, sop_instance_uid=None)
    v = _state_viewer([legacy], frame_index=3, uid="u1")
    render_contours_for_current_frame(v)
    assert v.render_calls == [legacy]  # legacy contours survive the instance filter


def test_clear_rendered_contours_removes_every_layer() -> None:
    from echo_personal_tool.presentation.viewer.contour_render import clear_rendered_contours

    v = _state_viewer([], frame_index=None, uid=None)
    node, line, ma, simpson = _Item(), _Item(), _Item(), _Item()
    v._contour_nodes = [[node]]
    v._contour_items = [line]
    v._contour_ma_items = [ma]
    v._contour_simpson_items = [simpson]
    v.contour_state.visible = [Contour(phase="ED", view="A4C", chamber="LV", points=[(0.0, 0.0)])]
    clear_rendered_contours(v)
    assert v.contour_state.visible == []
    assert v._contour_items == [] and v._contour_ma_items == []
    assert v._contour_nodes == [] and v._contour_simpson_items == []


def test_append_rendered_contour_extends_the_visible_list() -> None:
    from echo_personal_tool.presentation.viewer.contour_render import append_rendered_contour

    contour = Contour(phase="ED", view="A4C", chamber="LV", points=[(0.0, 0.0)], frame_index=3, sop_instance_uid="u1")
    v = _state_viewer([], frame_index=3, uid="u1")
    append_rendered_contour(v, contour)
    assert v.contour_state.visible == [contour]
    assert v.render_calls == [contour]
    assert v.reindex_counter == [1]
    assert len(v._contour_items) == 1 and len(v._contour_nodes) == 1
