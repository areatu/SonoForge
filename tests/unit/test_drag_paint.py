"""Unit tests for the drag repaint pass and the programmatic drag step (seam 63).

``presentation.viewer.drag_paint`` repaints the scene, the dragged contour
item, its node items, the view, the graphics panel and its viewport once
per drag frame (tolerating a sceneless view or a missing viewport), and
``drag_contour_point`` opens a session for the contour when none is live
before applying the RBF drag step.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.viewer import drag_paint

pytestmark = pytest.mark.gui


class FakePainter:
    def __init__(self, log: list, name: str) -> None:
        self._log = log
        self._name = name

    def update(self) -> None:
        self._log.append(f"{self._name}.update")


class FakeView:
    def __init__(self, log: list, *, scene: FakePainter | None) -> None:
        self.painter = FakePainter(log, "view")
        self._scene = scene
        self.log = log

    def scene(self):
        return self._scene

    def update(self) -> None:
        self.painter.update()


class FakeGraphics:
    def __init__(self, log: list, *, viewport: FakePainter | None) -> None:
        self.painter = FakePainter(log, "graphics")
        self._viewport = viewport

    def update(self) -> None:
        self.painter.update()

    def viewport(self):
        return self._viewport


def _viewer(
    *,
    scene: bool = True,
    viewport: bool = True,
    overlay: int | None = None,
    items: int = 2,
    nodes: list[list[int]] | None = None,
) -> tuple[object, list]:
    log: list = []
    v = SimpleNamespace()
    v.log = log
    v._view = FakeView(log, scene=FakePainter(log, "scene") if scene else None)
    v._graphics = FakeGraphics(log, viewport=FakePainter(log, "viewport") if viewport else None)
    v._drag_overlay_contour_index = overlay
    v._contour_items = [FakePainter(log, f"item{i}") for i in range(items)]
    node_groups = nodes if nodes is not None else [[0, 1], [2]]
    v._contour_nodes = [[FakePainter(log, f"node{gi}.{n}") for n in group] for gi, group in enumerate(node_groups)]
    return v, log


def test_flushing_the_paint_repaints_the_scene_view_graphics_and_viewport() -> None:
    v, log = _viewer()
    drag_paint.flush_drag_paint(v)
    assert log == ["scene.update", "view.update", "graphics.update", "viewport.update"]


def test_flushing_the_paint_survives_a_sceneless_view() -> None:
    v, log = _viewer(scene=False)
    drag_paint.flush_drag_paint(v)
    assert log == ["view.update", "graphics.update", "viewport.update"]


def test_flushing_the_paint_survives_a_missing_viewport() -> None:
    v, log = _viewer(viewport=False)
    drag_paint.flush_drag_paint(v)
    assert log == ["scene.update", "view.update", "graphics.update"]


def test_flushing_the_paint_updates_only_the_dragged_contour_items() -> None:
    v, log = _viewer(overlay=0, nodes=[[0, 1], [2]])
    drag_paint.flush_drag_paint(v)
    assert "item0.update" in log
    assert "node0.0.update" in log
    assert "node0.1.update" in log
    assert "item1.update" not in log
    assert "node1.2.update" not in log


def test_flushing_the_paint_skips_item_updates_without_an_overlay() -> None:
    v, log = _viewer(overlay=None)
    drag_paint.flush_drag_paint(v)
    assert "item0.update" not in log
    assert "node0.0.update" not in log
    assert "view.update" in log


def test_the_programmatic_drag_opens_a_session_for_a_new_contour() -> None:
    calls: list[tuple] = []
    v = SimpleNamespace()
    v._drag_session = None
    v._begin_contour_node_drag = lambda ci, pi, x, y: calls.append(("begin", ci, pi, x, y))
    v._apply_rbf_drag_step = lambda ci, x, y, *, grab_index: calls.append(("apply", ci, x, y, grab_index))
    drag_paint.drag_contour_point(v, 0, 2, 30.0, 5.0)
    assert calls == [
        ("begin", 0, 2, 30.0, 5.0),
        ("apply", 0, 30.0, 5.0, 2),
    ]


def test_the_programmatic_drag_reopens_the_session_for_a_different_contour() -> None:
    calls: list[tuple] = []
    v = SimpleNamespace()
    v._drag_session = (1, 10.0, 20.0, 3, 1)
    v._begin_contour_node_drag = lambda ci, pi, x, y: calls.append(("begin", ci, pi, x, y))
    v._apply_rbf_drag_step = lambda ci, x, y, *, grab_index: calls.append(("apply", ci, x, y, grab_index))
    drag_paint.drag_contour_point(v, 0, 2, 30.0, 5.0)
    assert calls == [
        ("begin", 0, 2, 30.0, 5.0),
        ("apply", 0, 30.0, 5.0, 2),
    ]


def test_the_programmatic_drag_reuses_the_live_session_for_the_same_contour() -> None:
    calls: list[tuple] = []
    v = SimpleNamespace()
    v._drag_session = (0, 10.0, 20.0, 2, 2)
    v._begin_contour_node_drag = lambda ci, pi, x, y: calls.append(("begin", ci, pi, x, y))
    v._apply_rbf_drag_step = lambda ci, x, y, *, grab_index: calls.append(("apply", ci, x, y, grab_index))
    drag_paint.drag_contour_point(v, 0, 2, 30.0, 5.0)
    assert calls == [("apply", 0, 30.0, 5.0, 2)]
