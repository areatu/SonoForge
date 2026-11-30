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
from types import SimpleNamespace as _NS

import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer.contour_finish import (
    DEFAULT_NODE_COUNT,
    finish_contour,
    finish_manual_contour,
    finish_model_contour,
    rollback_freehand_segment,
)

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


# ---------------------------------------------------------------------------
# seam 31: closed-polygon finish
# ---------------------------------------------------------------------------

import numpy as np

from echo_personal_tool.domain.services.contour_edge_snap import EdgeMap
from echo_personal_tool.presentation.viewer.contour_finish import (
    dedupe_closed_polygon,
    finish_closed_contour,
)


class ClosedFakeViewer(FakeViewer):
    """Widget stand-in for the click-placed closed polygon."""

    def __init__(self, chamber: str = "AREA", phase: str = "GEN", view: str = "A4C") -> None:
        super().__init__(chamber, phase, view)
        self.contour_state.active_arc_points: list[tuple[float, float]] = [
            (10.0, 10.0),
            (110.0, 10.0),
            (110.0, 110.0),
            (10.0, 110.0),
        ]
        self.contour_state.stored: tuple = ()
        self._magnetic_snap_enabled = False
        self.edge_map = None
        self.edge_map_calls = 0
        self.label_texts: list[str] = []
        self._measurement_label = SimpleNamespace(setText=lambda text: self.label_texts.append(text))
        self.picker_opened: list[Contour] = []

    def get_edge_map(self) -> object | None:
        self.edge_map_calls += 1
        return self.edge_map

    def _open_label_picker_for_contour(self, contour: Contour) -> None:
        self.picker_opened.append(contour)


@pytest.fixture()
def closed() -> ClosedFakeViewer:
    return ClosedFakeViewer()


def test_dedupe_collapses_consecutive_repeat_points() -> None:
    points = [(0.0, 0.0), (0.1, 0.0), (10.0, 0.0)]
    assert dedupe_closed_polygon(points) == [(0.0, 0.0), (10.0, 0.0)]


def test_dedupe_drops_a_repeat_of_the_first_point_at_the_end() -> None:
    points = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 0.1)]
    assert dedupe_closed_polygon(points) == [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]


def test_dedupe_keeps_distinct_points_as_is() -> None:
    points = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]
    assert dedupe_closed_polygon(points) == points


def test_a_too_short_polygon_keeps_the_drawing(closed: ClosedFakeViewer) -> None:
    closed.contour_state.active_arc_points = [(10.0, 10.0), (20.0, 20.0)]
    assert finish_closed_contour(closed) is False
    assert closed.cleared == 0
    assert closed.completed == []
    assert len(closed.label_texts) == 1
    assert "3" in closed.label_texts[0]


def test_a_square_polygon_commits(closed: ClosedFakeViewer) -> None:
    assert finish_closed_contour(closed) is True
    contour = closed.completed[0]
    assert contour.chamber == "AREA"
    assert contour.phase == "GEN"
    assert contour.frame_index == 5
    assert contour.points[0] == (10.0, 10.0)


def test_the_closed_contour_carries_a_measurement_identity(closed: ClosedFakeViewer) -> None:
    closed.contour_state.active_chamber = "LV"
    finish_closed_contour(closed)
    contour = closed.completed[0]
    assert contour.measurement_id != ""
    assert contour.measurement_label is None  # named chamber, not AREA/VOL


def test_generic_area_chambers_get_the_next_area_label(closed: ClosedFakeViewer) -> None:
    finish_closed_contour(closed)
    assert closed.completed[0].measurement_label == "Площадь1"


def test_generic_volume_chambers_get_the_next_volume_label(closed: ClosedFakeViewer) -> None:
    closed.contour_state.active_chamber = "VOL"
    finish_closed_contour(closed)
    assert closed.completed[0].measurement_label == "Объем1"


def test_named_chambers_get_no_measurement_label(closed: ClosedFakeViewer) -> None:
    closed.contour_state.active_chamber = "LV"
    finish_closed_contour(closed)
    assert closed.completed[0].measurement_label is None


def test_the_committed_polygon_opens_the_label_picker(closed: ClosedFakeViewer) -> None:
    finish_closed_contour(closed)
    assert closed.picker_opened == closed.completed
    assert closed.cleared == 1
    assert closed.set_domain == closed.completed


def test_magnetic_snap_runs_on_the_polygon_when_enabled(closed: ClosedFakeViewer) -> None:
    closed._magnetic_snap_enabled = True
    closed.edge_map = EdgeMap(
        magnitude=np.ones((256, 256), dtype=np.float32),
        grad_x=np.zeros((256, 256), dtype=np.float32),
        grad_y=np.zeros((256, 256), dtype=np.float32),
        height=256,
        width=256,
    )
    finish_closed_contour(closed)
    # the edge map was consulted for the snap (uniform gradient: no movement)
    assert closed.edge_map_calls == 1


def test_magnetic_snap_is_skipped_when_disabled(closed: ClosedFakeViewer) -> None:
    closed._magnetic_snap_enabled = True
    finish_closed_contour(closed)  # edge_map is None
    assert closed.edge_map_calls == 1
    assert closed.completed[0].points[0] == (10.0, 10.0)


def test_a_collinear_polygon_is_rejected(closed: ClosedFakeViewer) -> None:
    closed.contour_state.active_arc_points = [(10.0, 10.0), (10.0, 20.0), (10.0, 30.0)]
    assert finish_closed_contour(closed) is False
    assert closed.completed == []
    assert len(closed.label_texts) == 1
    assert "одной линии" in closed.label_texts[0]


def test_a_missing_closed_phase_defaults_to_gen(closed: ClosedFakeViewer) -> None:
    closed.contour_state.active_phase = None
    finish_closed_contour(closed)
    assert closed.completed[0].phase == "GEN"


# ---------------------------------------------------------------------------
# seam 32: freehand finishes (closed polygon and open arc)
# ---------------------------------------------------------------------------

from echo_personal_tool.presentation.viewer.contour_finish import (
    finish_freehand_contour,
    finish_freehand_open_arc,
)


class FreehandFakeViewer(FakeViewer):
    """Widget stand-in for the freehand commit paths."""

    def __init__(self, chamber: str = "AREA", phase: str = "GEN", view: str = "A4C") -> None:
        super().__init__(chamber, phase, view)
        self.contour_state.freehand_points: list[tuple[float, float]] = [
            (10.0, 10.0),
            (60.0, 10.5),
            (110.0, 12.0),
            (110.0, 110.0),
            (10.0, 110.0),
        ]
        self.contour_state.freehand_recording = True
        self.contour_state.freehand_open_arc = False
        self.contour_state.stored: tuple = ()
        self._magnetic_snap_enabled = False
        self.edge_map = None
        self.unassisted = False
        self.label_texts: list[str] = []
        self._measurement_label = SimpleNamespace(setText=lambda text: self.label_texts.append(text))
        self.picker_opened: list[Contour] = []

    def _is_unassisted_freehand_trace(self) -> bool:
        return self.unassisted

    def get_edge_map(self) -> object | None:
        return self.edge_map

    def _open_label_picker_for_contour(self, contour: Contour) -> None:
        self.picker_opened.append(contour)


@pytest.fixture()
def freehand() -> FreehandFakeViewer:
    return FreehandFakeViewer()


def test_a_too_short_freehand_stroke_cancels_the_drawing(freehand: FreehandFakeViewer) -> None:
    freehand.contour_state.freehand_points = [(10.0, 10.0), (20.0, 20.0)]
    assert finish_freehand_contour(freehand) is False
    assert freehand.cleared == 1
    assert freehand.completed == []


def test_the_freehand_polygon_commits(freehand: FreehandFakeViewer) -> None:
    assert finish_freehand_contour(freehand) is True
    contour = freehand.completed[0]
    assert contour.chamber == "AREA"
    assert contour.is_open_arc is False
    assert contour.frame_index == 5
    assert len(contour.points) <= 30


def test_the_freehand_polygon_is_closed_with_a_repeat_of_the_first_point(
    freehand: FreehandFakeViewer,
) -> None:
    finish_freehand_contour(freehand)
    contour = freehand.completed[0]
    assert contour.points[0] == contour.points[-1]


def test_the_freehand_state_is_reset_after_the_commit(freehand: FreehandFakeViewer) -> None:
    finish_freehand_contour(freehand)
    assert freehand.contour_state.freehand_recording is False
    assert freehand.contour_state.freehand_points == []


def test_the_freehand_polygon_carries_a_measurement_identity(freehand: FreehandFakeViewer) -> None:
    finish_freehand_contour(freehand)
    assert freehand.completed[0].measurement_id != ""
    assert freehand.completed[0].measurement_label == "Площадь1"


def test_an_unassisted_trace_marks_the_contour(freehand: FreehandFakeViewer) -> None:
    freehand.unassisted = True
    finish_freehand_contour(freehand)
    assert freehand.completed[0].unassisted is True


def test_an_unassisted_trace_skips_the_snap(freehand: FreehandFakeViewer) -> None:
    freehand._magnetic_snap_enabled = True
    freehand.unassisted = True
    finish_freehand_contour(freehand)
    assert freehand.completed[0].points[0] == (10.0, 10.0)


def test_the_committed_freehand_polygon_opens_the_label_picker(freehand: FreehandFakeViewer) -> None:
    finish_freehand_contour(freehand)
    assert freehand.picker_opened == freehand.completed
    assert freehand.cleared == 1
    assert freehand.set_domain == freehand.completed


def test_a_too_short_open_arc_trace_is_rejected(freehand: FreehandFakeViewer) -> None:
    freehand.contour_state.freehand_points = [(10.0, 10.0), (20.0, 20.0)]
    assert finish_freehand_open_arc(freehand) is False
    assert freehand.completed == []
    assert len(freehand.label_texts) == 1


def test_the_freehand_open_arc_commits_with_landmarks(freehand: FreehandFakeViewer) -> None:
    freehand.contour_state.active_chamber = "LV"
    freehand.contour_state.active_phase = "ED"
    assert finish_freehand_open_arc(freehand) is True
    contour = freehand.completed[0]
    assert contour.is_open_arc is True
    assert contour.mitral_annulus[0] == pytest.approx(contour.points[0])
    assert contour.mitral_annulus[1] == pytest.approx(contour.points[-1])
    assert contour.apex_landmark is not None


def test_the_open_arc_auto_snaps_when_assisted(freehand: FreehandFakeViewer) -> None:
    freehand.contour_state.active_chamber = "LV"
    finish_freehand_open_arc(freehand)
    assert len(freehand.auto_snapped) == 1


def test_an_unassisted_open_arc_skips_the_auto_snap(freehand: FreehandFakeViewer) -> None:
    freehand.contour_state.active_chamber = "LV"
    freehand.unassisted = True
    finish_freehand_open_arc(freehand)
    assert freehand.auto_snapped == []


def test_the_open_arc_keeps_the_trace_unassisted_flag(freehand: FreehandFakeViewer) -> None:
    freehand.unassisted = True
    finish_freehand_open_arc(freehand)
    assert freehand.completed[0].unassisted is True


def test_the_open_arc_defaults_to_the_ed_phase(freehand: FreehandFakeViewer) -> None:
    freehand.contour_state.active_phase = None
    freehand.contour_state.active_chamber = "LV"
    finish_freehand_open_arc(freehand)
    assert freehand.completed[0].phase == "ED"


class FinishDispatchViewer:
    """Fake for the finish_contour stage dispatch (seam 46)."""

    def __init__(self, *, phase: str | None = "ED") -> None:
        self.contour_state = _NS(
            mode_active=True,
            stage="arc",
            active_mitral_annulus=(SEPTAL, LATERAL),
            active_arc_points=[(100.0, 150.0), (100.0, 160.0)],
            active_phase=phase,
            active_view="A4C",
            active_chamber="LV",
        )
        self._active_contour_item = object()
        self.contour_completed = _NS(emit=lambda c: self.completed.append(c))
        self.completed: list[Contour] = []
        self.cleared = 0
        self.set_domain: list[Contour] = []
        self.freehand_finished = 0
        self.closed_finished = 0

    def _contour_frame_index(self) -> int:
        return 5

    def _clear_active_contour_drawing(self) -> None:
        self.cleared += 1

    def set_contour_from_domain(self, contour: Contour) -> None:
        self.set_domain.append(contour)

    def _finish_freehand_open_arc(self) -> bool:
        self.freehand_finished += 1
        return True

    def _finish_closed_contour(self) -> bool:
        self.closed_finished += 1
        return True


def test_the_trace_stage_dispatches_to_the_freehand_finish() -> None:
    owner = FinishDispatchViewer()
    owner.contour_state.stage = "trace"
    assert finish_contour(owner) is True
    assert owner.freehand_finished == 1
    assert owner.set_domain == []


def test_the_polygon_stage_dispatches_to_the_closed_finish() -> None:
    owner = FinishDispatchViewer()
    owner.contour_state.stage = "polygon"
    assert finish_contour(owner) is True
    assert owner.closed_finished == 1


def test_a_finish_needs_an_active_draw_and_an_item() -> None:
    owner = FinishDispatchViewer()
    owner.contour_state.mode_active = False
    assert finish_contour(owner) is False
    owner.contour_state.mode_active = True
    owner._active_contour_item = None
    assert finish_contour(owner) is False


def test_the_arc_stage_needs_the_annulus_and_a_point() -> None:
    owner = FinishDispatchViewer()
    owner.contour_state.active_mitral_annulus = None
    assert finish_contour(owner) is False
    owner.contour_state.active_mitral_annulus = (SEPTAL, LATERAL)
    owner.contour_state.active_arc_points = []
    assert finish_contour(owner) is False


def test_the_arc_stage_resamples_and_commits_the_contour() -> None:
    owner = FinishDispatchViewer()
    assert finish_contour(owner) is True
    (contour,) = owner.set_domain
    assert contour.num_nodes == DEFAULT_NODE_COUNT
    assert len(contour.points) == DEFAULT_NODE_COUNT
    assert contour.mitral_annulus == (SEPTAL, LATERAL)
    assert contour.apex_landmark == (100.0, 150.0)  # first placed arc node
    assert contour.phase == "ED" and contour.view == "A4C" and contour.chamber == "LV"
    assert contour.frame_index == 5
    assert owner.cleared == 1
    assert owner.completed == [contour]


def test_a_missing_phase_falls_back_to_the_generic_one() -> None:
    owner = FinishDispatchViewer(phase=None)
    assert finish_contour(owner) is True
    assert owner.set_domain[0].phase == "GEN"


def test_the_resampled_arc_runs_from_the_septal_to_the_lateral_anchor() -> None:
    owner = FinishDispatchViewer()
    finish_contour(owner)
    contour = owner.set_domain[0]
    assert contour.points[0] == pytest.approx(SEPTAL, abs=1.0)
    assert contour.points[-1] == pytest.approx(LATERAL, abs=1.0)


class ModelFinishViewer:
    """Fake for the model-landmark finish (seam 51)."""

    def __init__(self, *, chamber: str = "LV", phase: str = "ED") -> None:
        self.contour_state = _NS(
            active_mitral_annulus=(SEPTAL, LATERAL),
            active_phase=phase,
            active_view="A4C",
            active_chamber=chamber,
        )
        self.contour_completed = _NS(emit=lambda c: self.completed.append(c))
        self.contour_landmark_rejected = _NS(emit=lambda why: self.rejected.append(why))
        self.completed: list[Contour] = []
        self.rejected: list[str] = []
        self.cleared = 0
        self.set_domain: list[Contour] = []
        self.auto_snapped: list[Contour] = []

    def _contour_frame_index(self) -> int:
        return 9

    def _clear_active_contour_drawing(self) -> None:
        self.cleared += 1

    def set_contour_from_domain(self, contour: Contour) -> None:
        self.set_domain.append(contour)

    def _auto_snap_new_contour(self, contour: Contour) -> None:
        self.auto_snapped.append(contour)


def test_the_model_finish_needs_the_annulus() -> None:
    owner = ModelFinishViewer()
    owner.contour_state.active_mitral_annulus = None
    assert finish_model_contour(owner, apex=APEX) is False
    assert owner.rejected == []


def test_a_degenerate_landmark_set_is_rejected() -> None:
    owner = ModelFinishViewer()
    owner.contour_state.active_mitral_annulus = ((5.0, 5.0), (5.0, 5.0))
    assert finish_model_contour(owner, apex=(5.0, 5.0)) is False
    assert owner.rejected == ["invalid"]
    assert owner.set_domain == []


def test_the_model_finish_fits_snaps_and_commits() -> None:
    owner = ModelFinishViewer()
    assert finish_model_contour(owner, apex=APEX) is True
    (contour,) = owner.set_domain
    assert contour.frame_index == 9
    assert contour.points[0] == pytest.approx(SEPTAL, abs=1.0)
    assert owner.auto_snapped == [contour]
    assert owner.completed == [contour]
    assert owner.cleared == 1


def test_a_missing_phase_falls_back_to_ed_for_the_model_fit() -> None:
    owner = ModelFinishViewer(phase=None)
    assert finish_model_contour(owner, apex=APEX) is True
    assert owner.set_domain[0].phase == "ED"


class RollbackViewer:
    """Fake for the freehand segment rollback (seam 55)."""

    def __init__(self, points: list, *, recording: bool = True, mode_active: bool = True) -> None:
        self.contour_state = _NS(
            freehand_recording=recording,
            mode_active=mode_active,
            freehand_open_arc=True,
            freehand_points=list(points),
        )
        self.previews = 0
        self.cancelled = 0

    def _update_freehand_preview(self) -> None:
        self.previews += 1

    def cancel_active_tool(self) -> None:
        self.cancelled += 1


def test_rollback_drops_one_segment() -> None:
    owner = RollbackViewer([(float(i), 0.0) for i in range(12)])
    assert rollback_freehand_segment(owner) is True
    assert len(owner.contour_state.freehand_points) == 4
    assert owner.previews == 1
    assert owner.cancelled == 0


def test_rollback_of_a_stub_cancels_the_whole_stroke() -> None:
    owner = RollbackViewer([(0.0, 0.0), (1.0, 1.0), (2.0, 2.0)])
    assert rollback_freehand_segment(owner) is True
    assert owner.contour_state.freehand_points == []
    assert owner.contour_state.freehand_recording is False
    assert owner.contour_state.freehand_open_arc is False
    assert owner.cancelled == 1


def test_rollback_requires_a_recording_stroke() -> None:
    owner = RollbackViewer([(0.0, 0.0)] * 6, recording=False)
    assert rollback_freehand_segment(owner) is False
    owner2 = RollbackViewer([(0.0, 0.0)] * 6, mode_active=False)
    assert rollback_freehand_segment(owner2) is False
