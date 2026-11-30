"""Unit tests for the drag session lifecycle and locked tier resolution (seam 61).

``presentation.viewer.drag_session`` records the grab (contour index,
float-coerced point, grab index, locked tier), resolves the tier from the
hover cache when the hover triple still matches or recomputes it through
the RBF weights, computes the tier-locked weights for the node highlights,
and clears the session, the zone flag and the last apply position on
finish or cancel.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer import drag_session

pytestmark = pytest.mark.gui


class FakeViewer:
    def __init__(self) -> None:
        self.contour_state = SimpleNamespace(visible=[_contour()])
        self._drag_session = None
        self._zone_drag_active = True
        self._last_drag_apply_pos = (5.0, 7.0)
        self._hover_contour_index = None
        self._hover_grab_index = None
        self._hover_tier = None
        self.metrics = (100.0, 800.0)
        self.pinned = frozenset({1})

    def _view_metrics_for_rbf(self):
        return self.metrics

    def _pinned_indices_for_contour(self, _contour):
        return self.pinned


def _contour() -> Contour:
    points = [(float(x), 0.0) for x in range(0, 101, 10)]
    return Contour(
        phase="ED",
        view="A4C",
        chamber="LV",
        points=points,
        mitral_annulus=((0.0, 0.0), (100.0, 0.0)),
    )


def test_starting_the_drag_resets_the_last_apply_position_and_records_the_grab() -> None:
    v = FakeViewer()
    drag_session.start_drag_session(v, 0, 30.0, 5.0, 2, 3)
    assert v._last_drag_apply_pos is None
    assert v._drag_session == (0, 30.0, 5.0, 2, 3)


def test_the_drag_session_stores_the_grabbed_point_as_floats() -> None:
    v = FakeViewer()
    drag_session.start_drag_session(v, 1, 30, 5, 2, 1)
    assert v._drag_session[:3] == (1, 30.0, 5.0)
    assert all(isinstance(coordinate, float) for coordinate in v._drag_session[1:3])


def test_the_locked_tier_prefers_a_matching_hover_cache(monkeypatch) -> None:
    v = FakeViewer()
    v._hover_contour_index = 0
    v._hover_grab_index = 2
    v._hover_tier = 3

    def fail_rbf(*_args, **_kwargs):
        raise AssertionError("rbf_influence_weights must not run on a cache hit")

    monkeypatch.setattr(drag_session, "rbf_influence_weights", fail_rbf)
    assert drag_session.resolve_locked_tier(v, 0, 2, (30.0, 5.0)) == 3


def test_a_stale_hover_cache_is_recomputed_through_the_rbf_weights(monkeypatch) -> None:
    v = FakeViewer()
    seen: list[tuple] = []

    def fake_rbf(points, cursor, grab_index, range_width, viewport_w, *, pinned_indices):
        seen.append((points, cursor, grab_index, range_width, viewport_w, pinned_indices))
        return None, None, 4

    monkeypatch.setattr(drag_session, "rbf_influence_weights", fake_rbf)
    assert drag_session.resolve_locked_tier(v, 0, 2, (30.0, 5.0)) == 4
    assert len(seen) == 1
    assert seen[0][0] == v.contour_state.visible[0].points
    assert seen[0][1] == (30.0, 5.0)
    assert seen[0][2] == 2
    assert seen[0][3:5] == (100.0, 800.0)
    assert seen[0][5] == frozenset({1})


def test_a_zero_recomputed_tier_resolves_to_the_first_tier(monkeypatch) -> None:
    v = FakeViewer()

    def fake_rbf(*_args, **_kwargs):
        return None, None, 0

    monkeypatch.setattr(drag_session, "rbf_influence_weights", fake_rbf)
    assert drag_session.resolve_locked_tier(v, 0, 2, (30.0, 5.0)) == 1


def test_locked_drag_weights_use_the_locked_tier_and_the_pinned_indices(monkeypatch) -> None:
    v = FakeViewer()
    contour = v.contour_state.visible[0]
    weights = np.array([0.5, 1.0, 0.5])
    seen: list[tuple] = []

    def fake_tiered(points, grab_index, *, tier, pinned_indices):
        seen.append((points, grab_index, tier, pinned_indices))
        return weights

    monkeypatch.setattr(drag_session, "tiered_influence_weights", fake_tiered)
    result = drag_session.locked_drag_weights(v, contour, 2, 3)
    assert result is weights
    assert seen == [(contour.points, 2, 3, frozenset({1}))]


def test_clearing_the_drag_session_resets_the_zone_flag_and_last_position() -> None:
    v = FakeViewer()
    drag_session.clear_drag_session(v)
    assert v._drag_session is None
    assert v._zone_drag_active is False
    assert v._last_drag_apply_pos is None
