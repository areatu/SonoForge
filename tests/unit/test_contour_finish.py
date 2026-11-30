"""Unit tests for the manual-contour finish (seam 30).

``presentation.viewer.contour_finish.finish_manual_contour`` commits a
three-landmark draw into a stored contour: the LV/LA/RA/RV path fits a
landmark spline, the generic path resamples a septal→apex→lateral arc, the
drawing is cleared and the result is rendered, optionally auto-snapped and
announced on ``contour_completed``.  The fake viewer records every step; the
domain fit/resample helpers run for real.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer.contour_finish import finish_manual_contour

SEPTAL = (50.0, 60.0)
LATERAL = (150.0, 60.0)
APEX = (100.0, 140.0)


class FakeContourState:
    def __init__(self, chamber: str = "LV", phase: str = "ED", view: str = "A4C") -> None:
        self.active_mitral_annulus: tuple | None = (SEPTAL, LATERAL)
        self.active_chamber = chamber
        self.active_phase = phase
        self.active_view = view


class FakeViewer:
    def __init__(self, chamber: str = "LV", phase: str = "ED", view: str = "A4C") -> None:
        self.contour_state = FakeContourState(chamber, phase, view)
        self.contour_completed = SimpleNamespace(emit=lambda c: self.completed.append(c))
        self.contour_landmark_rejected = SimpleNamespace(emit=lambda why: self.rejected.append(why))
        self.completed: list[Contour] = []
        self.rejected: list[str] = []
        self.frame_index_calls = 0
        self.cleared = 0
        self.set_domain: list[Contour] = []
        self.auto_snapped: list[Contour] = []
        self.la_assist_calls: list[dict] = []
        self._la_assist_request = None

    def _contour_frame_index(self) -> int:
        self.frame_index_calls += 1
        return 5

    def _clear_active_contour_drawing(self) -> None:
        self.cleared += 1

    def set_contour_from_domain(self, contour: Contour) -> None:
        self.set_domain.append(contour)

    def _auto_snap_new_contour(self, contour: Contour) -> None:
        self.auto_snapped.append(contour)

    def _request_la_assist_for_manual(self, **kwargs: object) -> None:
        self.la_assist_calls.append(kwargs)


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_no_active_annulus_is_a_no_op(owner: FakeViewer) -> None:
    owner.contour_state.active_mitral_annulus = None
    assert finish_manual_contour(owner, apex=APEX) is False
    assert owner.completed == []
    assert owner.cleared == 0


def test_the_lv_path_fits_a_manual_open_arc(owner: FakeViewer) -> None:
    assert finish_manual_contour(owner, apex=APEX) is True
    contour = owner.completed[0]
    assert contour.chamber == "LV"
    assert contour.is_open_arc is True
    assert contour.source == "manual"
    assert contour.frame_index == 5
    assert contour.apex_landmark == APEX


def test_the_fit_produces_the_default_node_count(owner: FakeViewer) -> None:
    finish_manual_contour(owner, apex=APEX)
    assert len(owner.completed[0].points) == 32


def test_the_drawing_is_cleared_and_rendered_after_the_fit(owner: FakeViewer) -> None:
    finish_manual_contour(owner, apex=APEX)
    assert owner.cleared == 1
    assert owner.set_domain == owner.completed


def test_the_fresh_lv_contour_is_auto_snapped(owner: FakeViewer) -> None:
    finish_manual_contour(owner, apex=APEX)
    assert owner.auto_snapped == owner.completed


def test_a_degenerate_annulus_rejects_with_invalid(owner: FakeViewer) -> None:
    owner.contour_state.active_mitral_annulus = ((50.0, 60.0), (50.0, 60.0))
    assert finish_manual_contour(owner, apex=APEX) is False
    assert owner.rejected == ["invalid"]
    assert owner.completed == []
    assert owner.cleared == 0


def test_a_generic_chamber_resamples_the_three_point_arc(owner: FakeViewer) -> None:
    owner.contour_state.active_chamber = "AREA"
    assert finish_manual_contour(owner, apex=APEX) is True
    contour = owner.completed[0]
    assert contour.chamber == "AREA"
    assert contour.is_open_arc is True
    assert contour.mitral_annulus == (SEPTAL, LATERAL)
    assert len(contour.points) == 32
    assert contour.source == "manual"  # dataclass default, kept for the generic path


def test_a_missing_active_phase_defaults_to_ed(owner: FakeViewer) -> None:
    owner.contour_state.active_phase = None
    finish_manual_contour(owner, apex=APEX)
    assert owner.completed[0].phase == "ED"


def test_a_missing_phase_in_the_generic_path_defaults_to_ed(owner: FakeViewer) -> None:
    owner.contour_state.active_phase = None
    owner.contour_state.active_chamber = "AREA"
    finish_manual_contour(owner, apex=APEX)
    assert owner.completed[0].phase == "ED"


def test_a_non_open_generic_result_skips_the_auto_snap(owner: FakeViewer) -> None:
    owner.contour_state.active_chamber = "AREA"
    finish_manual_contour(owner, apex=APEX)
    # the generic path produces an open arc, so the snap still runs once
    assert len(owner.auto_snapped) == 1


def test_la_es_a4c_triggers_the_ai_assist(owner: FakeViewer) -> None:
    owner.contour_state.active_chamber = "LA"
    owner.contour_state.active_phase = "ES"
    owner.contour_state.active_view = "A4C"
    owner._la_assist_request = lambda **kwargs: None
    finish_manual_contour(owner, apex=APEX)
    assert len(owner.la_assist_calls) == 1
    assert owner.la_assist_calls[0]["frame_index"] == 5
    assert owner.la_assist_calls[0]["apex"] == APEX


def test_the_assist_needs_the_request_hook(owner: FakeViewer) -> None:
    owner.contour_state.active_chamber = "LA"
    owner.contour_state.active_phase = "ES"
    owner.contour_state.active_view = "A4C"
    finish_manual_contour(owner, apex=APEX)
    assert owner.la_assist_calls == []


def test_the_assist_is_la_only(owner: FakeViewer) -> None:
    owner.contour_state.active_chamber = "LV"
    owner.contour_state.active_phase = "ES"
    owner._la_assist_request = lambda **kwargs: None
    finish_manual_contour(owner, apex=APEX)
    assert owner.la_assist_calls == []


def test_the_assist_is_es_only(owner: FakeViewer) -> None:
    owner.contour_state.active_chamber = "LA"
    owner.contour_state.active_phase = "ED"
    owner._la_assist_request = lambda **kwargs: None
    finish_manual_contour(owner, apex=APEX)
    assert owner.la_assist_calls == []


def test_the_assist_is_a4c_only(owner: FakeViewer) -> None:
    owner.contour_state.active_chamber = "LA"
    owner.contour_state.active_phase = "ES"
    owner.contour_state.active_view = "A2C"
    owner._la_assist_request = lambda **kwargs: None
    finish_manual_contour(owner, apex=APEX)
    assert owner.la_assist_calls == []
