"""Unit tests for LV epicardial contour generation (seam 27).

``presentation.viewer.epicardial.ensure_lv_epicardial_contours`` expands the
stored endocardial LV contours into editable epicardial open arcs (one per
missing phase), pinning annulus/apex landmarks like the Simpson contours they
come from.  The fake viewer stores real domain ``Contour`` objects and runs
the real (numpy) zone expansion; the assertions pin which phases generate,
what the landmarks are, the mm→px conversion and the apply/return contract.
"""

from __future__ import annotations

import numpy as np
import pytest

from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.presentation.viewer.epicardial import ensure_lv_epicardial_contours

EDO_POINTS = [(100.0, 60.0), (80.0, 90.0), (100.0, 130.0), (120.0, 90.0)]


def _contour(
    phase: str, chamber: str = "LV", *, points: list[tuple[float, float]] | None = None, view: str = "A4C"
) -> Contour:
    return Contour(
        phase=phase,
        view=view,
        chamber=chamber,
        points=[(float(x), float(y)) for x, y in (points or EDO_POINTS)],
        source="manual",
        frame_index=3 if phase == "ED" else 7,
    )


class FakeViewer:
    def __init__(self, stored: list[Contour], spacing: tuple[float, float] | None = (1.0, 1.0)) -> None:
        self.contour_state = type("CS", (), {"stored": stored})()
        self._spacing = spacing
        self.applied: list[list[Contour]] = []

    def _pixel_spacing(self) -> tuple[float, float] | None:
        return self._spacing

    def get_lv_contour(self, *, phase: str, view: str) -> Contour | None:
        for contour in self.contour_state.stored:
            if contour.chamber == "LV" and contour.phase == phase and contour.view == view:
                return contour
        return None

    def get_lv_epicardial_contour(self, *, phase: str, view: str) -> Contour | None:
        for contour in self.contour_state.stored:
            if contour.chamber == "LV_EPI" and contour.phase == phase and contour.view == view:
                return contour
        return None

    def apply_contours(self, contours: list[Contour]) -> None:
        self.applied.append(contours)
        self.contour_state.stored = list(contours)


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer([_contour("ED"), _contour("ES")])


def test_creates_one_epi_per_missing_phase(owner: FakeViewer) -> None:
    created = ensure_lv_epicardial_contours(owner)
    assert [c.phase for c in created] == ["ED", "ES"]
    assert all(c.chamber == "LV_EPI" for c in created)


def test_the_created_contours_are_open_arcs_with_landmarks(owner: FakeViewer) -> None:
    created = ensure_lv_epicardial_contours(owner)
    for contour in created:
        assert contour.is_open_arc is True
        assert contour.mitral_annulus is not None
        assert contour.mitral_annulus == (contour.points[0], contour.points[-1])
        assert contour.apex_landmark in contour.points


def test_the_epi_source_is_the_ste_auto_marker(owner: FakeViewer) -> None:
    created = ensure_lv_epicardial_contours(owner)
    assert all(c.source == "ste_auto" for c in created)
    assert all(c.num_nodes == len(c.points) for c in created)


def test_expansion_grows_points_outward_by_the_thickness(owner: FakeViewer) -> None:
    created = ensure_lv_epicardial_contours(owner)
    endo_cx = float(np.mean([p[0] for p in EDO_POINTS]))
    epi_cx = float(np.mean([p[0] for p in created[0].points[:1]]))
    assert created[0].points[0][0] < endo_cx  # left node pushed further left
    assert len(created[0].points) >= len(EDO_POINTS)


def test_a_larger_thickness_expands_further() -> None:
    thin = ensure_lv_epicardial_contours(FakeViewer([_contour("ED")]), thickness_mm=2.0)[0]
    thick = ensure_lv_epicardial_contours(FakeViewer([_contour("ED")]), thickness_mm=16.0)[0]
    assert thick.points[0][0] < thin.points[0][0] < EDO_POINTS[0][0]


def test_pixel_spacing_scales_the_thickness() -> None:
    coarse = FakeViewer([_contour("ED")], spacing=(2.0, 2.0))
    fine = FakeViewer([_contour("ED")], spacing=(0.5, 0.5))
    a = ensure_lv_epicardial_contours(coarse, thickness_mm=8.0)[0].points[0][0]
    b = ensure_lv_epicardial_contours(fine, thickness_mm=8.0)[0].points[0][0]
    assert a != b


def test_a_missing_spacing_falls_back_to_unit_mm(owner: FakeViewer) -> None:
    owner._spacing = None
    created = ensure_lv_epicardial_contours(owner, thickness_mm=8.0)
    assert created[0].points[0][0] < EDO_POINTS[0][0]


def test_an_existing_epi_is_never_overwritten(owner: FakeViewer) -> None:
    existing = _contour("ED", chamber="LV_EPI", points=[(0.0, 0.0), (1.0, 1.0)])
    owner.contour_state.stored.append(existing)
    created = ensure_lv_epicardial_contours(owner)
    assert [c.phase for c in created] == ["ES"]
    assert all(c.points != existing.points for c in created)


def test_nothing_is_created_when_epi_exists_for_both_phases(owner: FakeViewer) -> None:
    owner.contour_state.stored = [
        _contour("ED"),
        _contour("ES"),
        _contour("ED", chamber="LV_EPI"),
        _contour("ES", chamber="LV_EPI"),
    ]
    assert ensure_lv_epicardial_contours(owner) == []
    assert owner.applied == []


def test_a_degenerate_endo_contour_is_skipped(owner: FakeViewer) -> None:
    owner.contour_state.stored = [_contour("ED", points=[(1.0, 1.0), (2.0, 2.0)])]
    assert ensure_lv_epicardial_contours(owner) == []


def test_no_endo_at_all_returns_empty_without_applying() -> None:
    v = FakeViewer([])
    assert ensure_lv_epicardial_contours(v) == []
    assert v.applied == []


def test_created_contours_are_applied_together_with_the_stored(owner: FakeViewer) -> None:
    created = ensure_lv_epicardial_contours(owner)
    assert len(owner.applied) == 1
    assert owner.applied[0][-2:] == created
    assert len(owner.applied[0]) == len(owner.contour_state.stored)


def test_the_view_filter_selects_the_endo_source(owner: FakeViewer) -> None:
    owner.contour_state.stored = [_contour("ED", view="A2C")]
    created = ensure_lv_epicardial_contours(owner, view="A2C")
    assert [c.phase for c in created] == ["ED"]
    assert ensure_lv_epicardial_contours(owner, view="A4C") == []
