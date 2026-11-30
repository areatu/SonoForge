"""Unit tests for the contour magnetic snap (seam 33).

``presentation.viewer.contour_snap`` owns the three snap entry points: the
weighted snap of one stored contour (open arcs softly, closed polygons via
the closed variant), the annulus-endpoint glue of open arcs (drag-aware) and
the auto snap of a freshly placed contour.  The fakes run the real snap math
on a uniform edge map (no displacement) and record the wiring instead.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.services.contour_edge_snap import EdgeMap
from echo_personal_tool.presentation.viewer.contour_snap import (
    apply_magnetic_snap_to_contour,
    auto_snap_new_contour,
    snap_open_arc_endpoints,
)

ZERO_EDGES = EdgeMap(
    magnitude=np.zeros((256, 256), dtype=np.float32),
    grad_x=np.zeros((256, 256), dtype=np.float32),
    grad_y=np.zeros((256, 256), dtype=np.float32),
    height=256,
    width=256,
)


def _open_contour(chamber: str = "LV", *, uid: str | None = None, unassisted: bool = False, frame: int = 5) -> Contour:
    return Contour(
        phase="ED",
        view="A4C",
        chamber=chamber,
        points=[(50.0, 60.0), (70.0, 120.0), (90.0, 130.0), (110.0, 60.0)],
        source="manual",
        mitral_annulus=((50.0, 60.0), (110.0, 60.0)),
        frame_index=frame,
        sop_instance_uid=uid,
        unassisted=unassisted,
    )


def _closed_contour(chamber: str = "AREA") -> Contour:
    return Contour(
        phase="GEN",
        view="A4C",
        chamber=chamber,
        points=[(10.0, 10.0), (110.0, 10.0), (110.0, 110.0), (10.0, 110.0), (10.0, 10.0)],
        source="manual",
        frame_index=5,
    )


class FakeViewer:
    def __init__(self) -> None:
        self.contour_state = SimpleNamespace(visible=[_open_contour()])
        self._magnetic_snap_enabled = True
        self._magnetic_snap_release_strength = 0.5
        self._magnetic_snap_release_max_radial_px = 10.0
        self._magnetic_snap_weight_threshold = 0.2
        self._drag_session = None
        self.edge_map: EdgeMap | None = ZERO_EDGES
        self.edge_map_calls = 0
        self.ma_line_refreshed: list[int] = []
        self.geometry_refreshed: list[int] = []
        self.snap_calls: list[tuple[int, np.ndarray, int | None]] = []
        self.frame_index = 5
        self.instance_uid: str | None = "uid-1"

    def get_edge_map(self) -> EdgeMap | None:
        self.edge_map_calls += 1
        return self.edge_map

    def _pinned_indices_for_contour(self, contour: Contour) -> frozenset[int]:
        return frozenset({0, len(contour.points) - 1})

    def _snap_open_arc_endpoints(self, contour: Contour) -> None:
        snap_open_arc_endpoints(self, contour)

    def _refresh_mitral_annulus_line(self, contour_index: int) -> None:
        self.ma_line_refreshed.append(contour_index)

    def _refresh_rendered_contour_geometry(self, contour_index: int) -> None:
        self.geometry_refreshed.append(contour_index)

    def _apply_magnetic_snap_to_contour(
        self, contour_index: int, weights: np.ndarray, *, grab_index: int | None = None
    ) -> None:
        self.snap_calls.append((contour_index, weights, grab_index))

    def _is_unassisted_freehand_trace(self) -> bool:
        return False

    def _contour_frame_index(self) -> int:
        return self.frame_index

    def current_instance_uid(self) -> str | None:
        return self.instance_uid


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_a_disabled_snap_is_a_no_op(owner: FakeViewer) -> None:
    owner._magnetic_snap_enabled = False
    apply_magnetic_snap_to_contour(owner, 0, np.ones(4))
    assert owner.edge_map_calls == 0


def test_an_unassisted_contour_is_never_moved(owner: FakeViewer) -> None:
    owner.contour_state.visible = [_open_contour(unassisted=True)]
    apply_magnetic_snap_to_contour(owner, 0, np.ones(4))
    assert owner.edge_map_calls == 0


def test_a_missing_edge_map_is_a_no_op(owner: FakeViewer) -> None:
    owner.edge_map = None
    apply_magnetic_snap_to_contour(owner, 0, np.ones(4))
    assert owner.edge_map_calls == 1
    assert len(owner.contour_state.visible[0].points) == 4


def test_an_out_of_range_index_is_a_no_op(owner: FakeViewer) -> None:
    apply_magnetic_snap_to_contour(owner, 7, np.ones(4))
    assert owner.edge_map_calls == 1


def test_a_negative_index_is_a_no_op(owner: FakeViewer) -> None:
    apply_magnetic_snap_to_contour(owner, -1, np.ones(4))
    assert owner.edge_map_calls == 1


def test_the_open_arc_snap_preserves_the_node_count(owner: FakeViewer) -> None:
    apply_magnetic_snap_to_contour(owner, 0, np.ones(4))
    assert len(owner.contour_state.visible[0].points) == 4


def test_the_open_arc_snap_keeps_the_annulus_glued(owner: FakeViewer) -> None:
    apply_magnetic_snap_to_contour(owner, 0, np.ones(4))
    contour = owner.contour_state.visible[0]
    assert contour.points[0] == contour.mitral_annulus[0]
    assert contour.points[-1] == contour.mitral_annulus[1]


def test_the_closed_polygon_snaps_in_place(owner: FakeViewer) -> None:
    contour = _closed_contour()
    owner.contour_state.visible = [contour]
    apply_magnetic_snap_to_contour(owner, 0, np.ones(5))
    assert len(contour.points) == 5
    assert contour.points[0] == (10.0, 10.0)  # uniform edges: no displacement


def test_snap_open_arc_endpoints_without_an_annulus_keeps_the_points(owner: FakeViewer) -> None:
    contour = replace(owner.contour_state.visible[0], mitral_annulus=None)
    contour.points[0] = (0.0, 0.0)
    snap_open_arc_endpoints(owner, contour)
    assert contour.points[0] == (0.0, 0.0)  # nothing pins it back


def test_endpoints_are_pinned_to_the_annulus(owner: FakeViewer) -> None:
    contour = owner.contour_state.visible[0]
    contour.points[0] = (0.0, 0.0)
    contour.points[-1] = (200.0, 200.0)
    snap_open_arc_endpoints(owner, contour)
    assert contour.points[0] == (50.0, 60.0)
    assert contour.points[-1] == (110.0, 60.0)


def test_a_dragged_first_endpoint_moves_the_annulus_with_it(owner: FakeViewer) -> None:
    contour = owner.contour_state.visible[0]
    contour.points[0] = (40.0, 55.0)
    owner._drag_session = (0, None, None, 0, None)
    snap_open_arc_endpoints(owner, contour)
    stored = owner.contour_state.visible[0]
    assert stored.mitral_annulus[0] == (40.0, 55.0)
    assert stored.mitral_annulus[1] == (110.0, 60.0)
    assert owner.ma_line_refreshed == [0]


def test_a_dragged_last_endpoint_moves_the_annulus_with_it(owner: FakeViewer) -> None:
    contour = owner.contour_state.visible[0]
    contour.points[-1] = (120.0, 65.0)
    owner._drag_session = (0, None, None, len(contour.points) - 1, None)
    snap_open_arc_endpoints(owner, contour)
    stored = owner.contour_state.visible[0]
    assert stored.mitral_annulus[0] == (50.0, 60.0)
    assert stored.mitral_annulus[1] == (120.0, 65.0)
    assert owner.ma_line_refreshed == [0]


def test_the_annulus_follows_only_the_session_contour(owner: FakeViewer) -> None:
    other = _open_contour()
    owner.contour_state.visible = [other]
    contour = _open_contour()
    owner._drag_session = (0, None, None, 0, None)
    snap_open_arc_endpoints(owner, contour)
    assert owner.ma_line_refreshed == []
    assert contour.points[0] == contour.mitral_annulus[0]


def test_auto_snap_finds_the_same_contour_object(owner: FakeViewer) -> None:
    contour = owner.contour_state.visible[0]
    auto_snap_new_contour(owner, contour)
    assert [(i, w.shape, g) for i, w, g in owner.snap_calls] == [(0, (4,), None)]
    assert owner.geometry_refreshed == [0]


def test_auto_snap_matches_by_frame_and_chamber(owner: FakeViewer) -> None:
    contour = _open_contour()
    owner.contour_state.visible = [contour, _open_contour(frame=9, chamber="LA")]
    auto_snap_new_contour(owner, contour)
    assert [(i, w.shape, g) for i, w, g in owner.snap_calls] == [(0, (4,), None)]


def test_auto_snap_ignores_an_unassisted_trace(owner: FakeViewer) -> None:
    auto_snap_new_contour(owner, _open_contour(unassisted=True))
    assert owner.snap_calls == []


def test_auto_snap_ignores_a_disabled_snap(owner: FakeViewer) -> None:
    owner._magnetic_snap_enabled = False
    auto_snap_new_contour(owner, owner.contour_state.visible[0])
    assert owner.snap_calls == []


def test_auto_snap_ignores_another_chamber_on_the_same_frame(owner: FakeViewer) -> None:
    auto_snap_new_contour(owner, _open_contour(chamber="LA"))
    assert owner.snap_calls == []
