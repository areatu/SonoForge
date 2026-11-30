"""Unit tests for the fusion ghost contour overlay (seam 35).

``presentation.viewer.ghost_overlay.render_ghost_overlay`` paints the
neighbouring cavity outline under the live drawing.  The fake viewer serves
a scripted fusion result and records every item added to the view; the real
``pg.PlotDataItem`` items carry the data, so the assertions pin which
contour is painted per ghost mode and what the open-arc extra chord adds.
"""

from __future__ import annotations

from types import SimpleNamespace

import pyqtgraph as pg
import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer.ghost_overlay import render_ghost_overlay


@pytest.fixture(autouse=True)
def _qapp():
    """pg.PlotDataItem constructs Qt objects: an app must exist, or the
    worker aborts natively much later in an unrelated test file."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def _closed() -> Contour:
    return Contour(
        phase="GEN",
        view="A4C",
        chamber="AREA",
        points=[(10.0, 10.0), (110.0, 10.0), (110.0, 110.0)],
        source="model",
        frame_index=4,
    )


def _arc(chamber: str = "LV", phase: str = "ES") -> Contour:
    return Contour(
        phase=phase,
        view="A4C",
        chamber=chamber,
        points=[(50.0, 60.0), (70.0, 120.0), (110.0, 60.0)],
        source="model",
        mitral_annulus=((50.0, 60.0), (110.0, 60.0)),
        frame_index=4,
    )


class FakeView:
    def __init__(self) -> None:
        self.added: list = []

    def addItem(self, item: object) -> None:
        self.added.append(item)


class FakeViewer:
    def __init__(self) -> None:
        self._ghost_mode = "off"
        self._ghost_neighbor_index = 1
        self._ghost_items: list = []
        self._view = FakeView()
        # real pens: a fake pen string breaks pg.PlotDataItem construction
        self._contour_pen_ghost_center = pg.mkPen(color="#3d7cb8")
        self._contour_pen_ghost_neighbor = pg.mkPen(color="#7c3db8")
        self.center = _arc(phase="ED")
        self.neighbor = _arc(phase="ES")
        self.fusion_result: object | None = SimpleNamespace(
            center_contour=self.center,
            neighbor_contours={1: self.neighbor, 2: None},
        )
        self._fusion_result_provider = lambda: self.fusion_result
        self.cleared = 0

    def _clear_ghost_overlay(self) -> None:
        self.cleared += 1
        self._ghost_items.clear()

    def _get_fusion_result(self) -> object | None:
        return self.fusion_result

    def _contour_xy(self, contour: Contour, *, closed: bool) -> tuple[list[float], list[float]]:
        xs = [p[0] for p in contour.points]
        ys = [p[1] for p in contour.points]
        if closed:
            xs.append(xs[0])
            ys.append(ys[0])
        return xs, ys


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_an_off_mode_paints_nothing(owner: FakeViewer) -> None:
    render_ghost_overlay(owner)
    assert owner._view.added == []


def test_the_overlay_is_cleared_before_rebuilding(owner: FakeViewer) -> None:
    owner._ghost_items.append(object())
    render_ghost_overlay(owner)
    assert owner.cleared == 1
    assert owner._ghost_items == []


def test_a_missing_fusion_result_paints_nothing(owner: FakeViewer) -> None:
    owner._ghost_mode = "center"
    owner.fusion_result = None
    render_ghost_overlay(owner)
    assert owner._view.added == []


def test_an_unknown_mode_paints_nothing(owner: FakeViewer) -> None:
    owner._ghost_mode = "somewhere"
    owner.fusion_result = SimpleNamespace(center_contour=None, neighbor_contours={})
    render_ghost_overlay(owner)
    assert owner._view.added == []


def test_the_center_mode_paints_the_center_contour(owner: FakeViewer) -> None:
    owner._ghost_mode = "center"
    owner.center = _closed()
    owner.fusion_result = SimpleNamespace(center_contour=owner.center, neighbor_contours={})
    render_ghost_overlay(owner)
    assert len(owner._view.added) == 1
    item = owner._view.added[0]
    x, y = item.getData()
    assert x.tolist() == pytest.approx([10.0, 110.0, 110.0, 10.0])  # closed: the first point repeats
    assert y.tolist() == pytest.approx([10.0, 10.0, 110.0, 10.0])
    assert item.zValue() == 18


def test_the_neighbor_mode_paints_the_selected_neighbor(owner: FakeViewer) -> None:
    owner._ghost_mode = "neighbor"
    owner.neighbor = _closed()
    owner.fusion_result = SimpleNamespace(center_contour=None, neighbor_contours={1: owner.neighbor})
    render_ghost_overlay(owner)
    assert len(owner._view.added) == 1
    x, _y = owner._view.added[0].getData()
    assert x.tolist() == pytest.approx([10.0, 110.0, 110.0, 10.0])


def test_a_missing_neighbor_paints_nothing(owner: FakeViewer) -> None:
    owner._ghost_mode = "neighbor"
    owner._ghost_neighbor_index = 2  # mapped to None in the scripted result
    render_ghost_overlay(owner)
    assert owner._view.added == []


def test_the_ghost_items_are_registered_for_the_teardown(owner: FakeViewer) -> None:
    owner._ghost_mode = "center"
    owner.center = _closed()
    owner.fusion_result = SimpleNamespace(center_contour=owner.center, neighbor_contours={})
    render_ghost_overlay(owner)
    assert len(owner._ghost_items) == 1
    assert owner._ghost_items[0] is owner._view.added[0]


def test_an_open_arc_ghost_adds_the_annulus_chord(owner: FakeViewer) -> None:
    owner._ghost_mode = "center"
    render_ghost_overlay(owner)
    assert len(owner._view.added) == 2
    chord = owner._view.added[1]
    x, y = chord.getData()
    assert x.tolist() == pytest.approx([50.0, 110.0])
    assert y.tolist() == pytest.approx([60.0, 60.0])
    assert chord.zValue() == 17
    assert len(owner._ghost_items) == 2


def test_a_closed_ghost_adds_no_chord(owner: FakeViewer) -> None:
    owner._ghost_mode = "center"
    owner.center = _closed()
    owner.fusion_result = SimpleNamespace(center_contour=owner.center, neighbor_contours={})
    render_ghost_overlay(owner)
    assert len(owner._view.added) == 1


def test_cycle_wraps_around_the_sorted_keys() -> None:
    from echo_personal_tool.presentation.viewer.ghost_overlay import cycle_neighbor_ghost

    owner = FakeViewer()
    owner._ghost_mode = "off"
    owner._ghost_neighbor_index = 1
    rendered = 0

    def _render() -> None:
        nonlocal rendered
        rendered += 1

    owner._render_ghost_overlay = _render
    cycle_neighbor_ghost(owner, 1)
    assert owner._ghost_neighbor_index == 2
    assert owner._ghost_mode == "neighbor"
    cycle_neighbor_ghost(owner, 1)  # key 2 maps to a None contour but stays a key
    assert owner._ghost_neighbor_index == 1  # wrapped
    assert rendered == 2


def test_cycle_backwards_selects_the_previous_key() -> None:
    from echo_personal_tool.presentation.viewer.ghost_overlay import cycle_neighbor_ghost

    owner = FakeViewer()
    owner._ghost_mode = "off"
    owner._ghost_neighbor_index = 1
    owner._render_ghost_overlay = lambda: None
    cycle_neighbor_ghost(owner, -1)
    assert owner._ghost_neighbor_index == 2  # wraps to the last key


def test_cycle_without_a_fusion_result_keeps_the_mode() -> None:
    from echo_personal_tool.presentation.viewer.ghost_overlay import cycle_neighbor_ghost

    owner = FakeViewer()
    owner.fusion_result = None
    owner._ghost_mode = "center"
    owner._render_ghost_overlay = lambda: None
    cycle_neighbor_ghost(owner, 1)
    assert owner._ghost_mode == "center"  # untouched
    assert owner._ghost_neighbor_index == 1


def test_cycle_without_neighbours_keeps_the_mode() -> None:
    from echo_personal_tool.presentation.viewer.ghost_overlay import cycle_neighbor_ghost

    owner = FakeViewer()
    owner.fusion_result = SimpleNamespace(center_contour=owner.center, neighbor_contours={})
    owner._ghost_mode = "center"
    owner._render_ghost_overlay = lambda: None
    cycle_neighbor_ghost(owner, 1)
    assert owner._ghost_mode == "center"


def test_get_fusion_result_reads_the_provider() -> None:
    from echo_personal_tool.presentation.viewer.ghost_overlay import get_fusion_result

    owner = FakeViewer()
    owner._fusion_result_provider = lambda: owner.fusion_result
    assert get_fusion_result(owner) is owner.fusion_result
    owner._fusion_result_provider = None
    assert get_fusion_result(owner) is None
