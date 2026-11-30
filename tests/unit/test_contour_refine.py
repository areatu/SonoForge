"""Unit tests for the open-arc contour refinement (seam 34).

``presentation.viewer.contour_refine`` owns the «R»-key synchronous MBS-lite
refinement (first matching manual/model/ai open arc of the current frame)
and the background optical-flow path (worker launch guards + folding the
refined points back when they arrive).  The fake viewer runs the real
``refine_open_arc_contour`` against a synthetic frame and records the rest.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer.contour_refine import (
    apply_optical_flow_refinement,
    on_optical_flow_refined,
    refine_active_open_contour,
)


def _arc(chamber: str = "LV", *, source: str = "manual", uid: str | None = None, frame: int = 5) -> Contour:
    return Contour(
        phase="ED",
        view="A4C",
        chamber=chamber,
        points=[(50.0, 60.0), (70.0, 120.0), (90.0, 130.0), (110.0, 60.0)],
        source=source,
        mitral_annulus=((50.0, 60.0), (110.0, 60.0)),
        frame_index=frame,
        sop_instance_uid=uid,
    )


class FakeViewer:
    def __init__(self) -> None:
        self.contour_state = SimpleNamespace(visible=[_arc()], upsert=lambda c: self.upserted.append(c))
        self.upserted: list[Contour] = []
        self._current_frame = np.zeros((64, 64), dtype=np.uint8)
        self._current_state = SimpleNamespace(
            instance=SimpleNamespace(
                path="/tmp/clip.dcm",
                media_format="dicom",
                number_of_frames=10,
                frame_time_ms=33.3,
            ),
            current_frame_index=5,
        )
        self.frame_index = 5
        self.instance_uid: str | None = "uid-1"
        self._syncing_state = False
        self.display = SimpleNamespace(effective_levels=lambda: (0.0, 255.0))
        self.contours_changed = SimpleNamespace(emit=lambda cs: self.emitted.append(cs))
        self.emitted: list = []
        self.rendered = 0
        self.overlays_refreshed = 0
        self.started: list[object] = []

    def _contour_frame_index(self) -> int:
        return self.frame_index

    def current_instance_uid(self) -> str | None:
        return self.instance_uid

    def _render_contours_for_current_frame(self) -> None:
        self.rendered += 1

    def _refresh_frame_overlays(self) -> None:
        self.overlays_refreshed += 1

    def _on_optical_flow_refined(self, contour_index: int, refined_points: list) -> None:
        on_optical_flow_refined(self, contour_index, refined_points)

    def contours(self) -> list[Contour]:
        return list(self.contour_state.visible)


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_refine_without_a_frame_is_a_no_op(owner: FakeViewer) -> None:
    owner._current_frame = None
    assert refine_active_open_contour(owner) == (False, "")


def test_refine_matches_the_manual_open_arc_of_the_current_frame(owner: FakeViewer) -> None:
    done, mode = refine_active_open_contour(owner)
    assert done is True
    assert mode == "spline" or mode == "edges" or mode != ""  # a real mode string
    assert len(owner.upserted) == 1
    assert owner.rendered == 1
    assert owner.overlays_refreshed == 1


def test_the_refined_contour_keeps_the_manual_provenance_clean(owner: FakeViewer) -> None:
    refine_active_open_contour(owner)
    refined = owner.upserted[0]
    assert refined.source == "manual"
    assert refined.auto_edited is False


def test_a_model_source_marks_the_refined_contour_as_auto_edited(owner: FakeViewer) -> None:
    owner.contour_state.visible = [_arc(source="model")]
    refine_active_open_contour(owner)
    assert owner.upserted[0].auto_edited is True


def test_an_ai_source_marks_the_refined_contour_as_auto_edited(owner: FakeViewer) -> None:
    owner.contour_state.visible = [_arc(source="ai")]
    refine_active_open_contour(owner)
    assert owner.upserted[0].auto_edited is True


def test_refine_skips_other_frames(owner: FakeViewer) -> None:
    owner.contour_state.visible = [_arc(frame=9)]
    assert refine_active_open_contour(owner) == (False, "")
    assert owner.upserted == []


def test_refine_skips_another_clip(owner: FakeViewer) -> None:
    owner.contour_state.visible = [_arc(uid="uid-other")]
    assert refine_active_open_contour(owner) == (False, "")


def test_refine_skips_a_missing_uid_guard(owner: FakeViewer) -> None:
    owner.instance_uid = None
    owner.contour_state.visible = [_arc(uid="uid-other")]
    done, _ = refine_active_open_contour(owner)
    assert done is True  # no session clip: the guard is skipped


def test_refine_skips_closed_or_foreign_contours(owner: FakeViewer) -> None:
    closed = Contour(
        phase="GEN",
        view="A4C",
        chamber="AREA",
        points=[(10.0, 10.0), (110.0, 10.0), (110.0, 110.0)],
        source="manual",
        frame_index=5,
    )
    assistant = _arc(source="ste_auto")
    owner.contour_state.visible = [closed, assistant]
    assert refine_active_open_contour(owner) == (False, "")


def test_a_state_sync_suppresses_the_change_event(owner: FakeViewer) -> None:
    owner._syncing_state = True
    refine_active_open_contour(owner)
    assert owner.emitted == []


def test_an_active_sync_emits_the_new_contours(owner: FakeViewer) -> None:
    refine_active_open_contour(owner)
    assert len(owner.emitted) == 1
    assert owner.emitted[0][0] is owner.upserted[0]


def test_optical_flow_needs_a_valid_index(owner: FakeViewer) -> None:
    apply_optical_flow_refinement(owner, 9)
    assert owner.started == []


def test_optical_flow_skips_unassisted_contours(owner: FakeViewer) -> None:
    owner.contour_state.visible = [replace(_arc(), unassisted=True)]
    apply_optical_flow_refinement(owner, 0)
    assert owner.started == []


def test_optical_flow_needs_a_clip_path(owner: FakeViewer) -> None:
    owner._current_state.instance.path = None
    apply_optical_flow_refinement(owner, 0)
    assert owner.started == []


def test_optical_flow_needs_a_state(owner: FakeViewer) -> None:
    owner._current_state = None
    apply_optical_flow_refinement(owner, 0)
    assert owner.started == []


def test_optical_flow_only_refines_real_arcs(owner: FakeViewer) -> None:
    owner.contour_state.visible = [replace(_arc(), points=[(50.0, 60.0), (110.0, 60.0)])]
    apply_optical_flow_refinement(owner, 0)
    assert owner.started == []


def test_refined_points_with_a_matching_count_are_applied(owner: FakeViewer) -> None:
    contour = owner.contour_state.visible[0]
    refined = [(p[0] + 1.0, p[1]) for p in contour.points]
    on_optical_flow_refined(owner, 0, refined)
    assert contour.points[:] == refined
    assert owner.upserted == [contour]
    assert owner.rendered == 1
    assert len(owner.emitted) == 1


def test_refined_points_with_a_mismatched_count_are_dropped(owner: FakeViewer) -> None:
    contour = owner.contour_state.visible[0]
    before = list(contour.points)
    on_optical_flow_refined(owner, 0, [(0.0, 0.0)])
    assert contour.points[:] == before
    assert owner.upserted == []
    assert owner.rendered == 0
