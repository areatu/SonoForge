"""Unit tests for the LA AI-assist flow (seam 36).

``presentation.viewer.la_assist`` owns the provider wiring, the request with
the operator's landmarks, the assisted-contour replacement (stale-frame and
unassisted guards) and the pending AI review contour lookup/discard.  The
fake viewer stores real domain contours and records every step.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.presentation.viewer.la_assist import (
    discard_pending_ai_contour,
    on_la_assist_contour_ready,
    pending_ai_review_contour,
    request_la_assist_for_manual,
    set_la_assist_provider,
)


def _la(
    phase: str = "ES",
    view: str = "A4C",
    *,
    frame: int | None = 5,
    unassisted: bool = False,
    source: str = "ai",
    uid: str | None = None,
) -> Contour:
    return Contour(
        phase=phase,
        view=view,
        chamber="LA",
        points=[(40.0, 70.0), (60.0, 120.0), (100.0, 70.0)],
        source=source,
        mitral_annulus=((40.0, 70.0), (100.0, 70.0)),
        frame_index=frame,
        sop_instance_uid=uid,
        unassisted=unassisted,
        review_pending=source == "ai",
    )


class FakeSignal:
    def __init__(self, owner: FakeViewer) -> None:
        self._owner = owner
        self.connected_to: list = []

    def connect(self, slot: object) -> None:
        self.connected_to.append(slot)


class FakeViewer:
    def __init__(self) -> None:
        self.contour_state = SimpleNamespace(
            visible=[_la(source="manual")],
            stored=[_la()],
            upsert=lambda c: self.upserted.append(c),
        )
        self.upserted: list[Contour] = []
        self.contours_changed = SimpleNamespace(emit=lambda cs: self.emitted.append(cs))
        self.emitted: list = []
        self.rendered = 0
        self.snap_calls: list[tuple] = []
        self.flow_calls: list[int] = []
        self.frame_index = 5
        self.instance_uid: str | None = "uid-1"
        self._la_assist_request = None
        self._la_assist_ready_signal = None
        self._la_assist_connected = False
        self.provider_calls: list[dict] = []

    def _contour_frame_index(self) -> int:
        return self.frame_index

    def current_instance_uid(self) -> str | None:
        return self.instance_uid

    def _render_contours_for_current_frame(self) -> None:
        self.rendered += 1

    def _apply_magnetic_snap_to_contour(
        self, contour_index: int, weights: object, *, grab_index: int | None = None
    ) -> None:
        self.snap_calls.append((contour_index, grab_index))

    def _apply_optical_flow_refinement(self, contour_index: int) -> None:
        self.flow_calls.append(contour_index)

    def contours(self) -> list[Contour]:
        return list(self.contour_state.visible)

    def _on_la_assist_contour_ready(self, contour: Contour) -> None:
        on_la_assist_contour_ready(self, contour)


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_the_provider_wiring_resets_the_connection_state(owner: FakeViewer) -> None:
    owner._la_assist_connected = True
    set_la_assist_provider(owner, lambda **kw: None, FakeSignal(owner))
    assert owner._la_assist_request is not None
    assert owner._la_assist_ready_signal is not None
    assert owner._la_assist_connected is False


def test_a_request_without_a_provider_is_a_no_op(owner: FakeViewer) -> None:
    request_la_assist_for_manual(owner, septal=(0, 0), lateral=(1, 0), apex=(1, 1), frame_index=5)
    assert owner.provider_calls == []


def test_the_request_reaches_the_provider(owner: FakeViewer) -> None:
    owner._la_assist_request = lambda **kw: owner.provider_calls.append(kw)
    request_la_assist_for_manual(owner, septal=(10, 20), lateral=(30, 20), apex=(20, 80), frame_index=5)
    assert owner.provider_calls == [
        {
            "frame_index": 5,
            "user_septal": (10, 20),
            "user_lateral": (30, 20),
            "user_apex": (20, 80),
        }
    ]


def test_the_ready_signal_is_connected_once(owner: FakeViewer) -> None:
    signal = FakeSignal(owner)
    owner._la_assist_request = lambda **kw: owner.provider_calls.append(kw)
    owner._la_assist_ready_signal = signal
    request_la_assist_for_manual(owner, septal=(0, 0), lateral=(1, 0), apex=(1, 1), frame_index=5)
    request_la_assist_for_manual(owner, septal=(0, 0), lateral=(1, 0), apex=(1, 1), frame_index=5)
    assert signal.connected_to == [owner._on_la_assist_contour_ready]
    assert owner._la_assist_connected is True


def test_a_provider_without_a_signal_never_connects(owner: FakeViewer) -> None:
    owner._la_assist_request = lambda **kw: None
    request_la_assist_for_manual(owner, septal=(0, 0), lateral=(1, 0), apex=(1, 1), frame_index=5)
    assert owner._la_assist_connected is False


def test_a_non_la_result_is_ignored(owner: FakeViewer) -> None:
    on_la_assist_contour_ready(owner, Contour(phase="ED", chamber="LV", points=[(0, 0), (1, 1)]))
    assert owner.upserted == []
    assert owner.rendered == 0


def test_a_stale_result_from_another_frame_is_ignored(owner: FakeViewer) -> None:
    on_la_assist_contour_ready(owner, _la(frame=9))
    assert owner.upserted == []


def test_a_frameless_result_is_always_current(owner: FakeViewer) -> None:
    on_la_assist_contour_ready(owner, _la(frame=None))
    assert len(owner.upserted) == 1


def test_the_assisted_contour_replaces_the_manual_one(owner: FakeViewer) -> None:
    assisted = _la()
    on_la_assist_contour_ready(owner, assisted)
    assert owner.contour_state.visible[0] is assisted
    assert owner.upserted == [assisted]
    assert owner.rendered == 1
    assert owner.snap_calls == [(0, None)]
    assert owner.flow_calls == [0]
    assert owner.emitted == [owner.contours()]


def test_an_unassisted_operator_trace_is_never_replaced(owner: FakeViewer) -> None:
    owner.contour_state.visible = [_la(unassisted=True, source="manual")]
    on_la_assist_contour_ready(owner, _la())
    assert owner.contour_state.visible[0].unassisted is True
    assert owner.upserted == []
    assert owner.rendered == 0


def test_a_different_view_or_phase_is_left_alone(owner: FakeViewer) -> None:
    on_la_assist_contour_ready(owner, _la(phase="ED"))
    assert owner.upserted == []


def test_pending_review_needs_a_frame(owner: FakeViewer) -> None:
    owner.frame_index = None
    assert pending_ai_review_contour(owner) is None


def test_the_pending_ai_contour_of_the_current_frame_is_found(owner: FakeViewer) -> None:
    assert pending_ai_review_contour(owner) is owner.contour_state.stored[0]


def test_reviewed_or_foreign_contours_are_not_pending(owner: FakeViewer) -> None:
    owner.contour_state.stored = [_la(source="manual"), _la(frame=9)]
    assert pending_ai_review_contour(owner) is None


def test_another_clip_release_the_pending_lookup(owner: FakeViewer) -> None:
    owner.contour_state.stored = [_la(uid="uid-1")]
    owner.instance_uid = "uid-2"
    assert pending_ai_review_contour(owner) is None


def test_a_missing_clip_uid_accepts_any_contour_uid(owner: FakeViewer) -> None:
    owner.instance_uid = None
    assert pending_ai_review_contour(owner) is owner.contour_state.stored[0]


def test_discard_without_a_pending_contour_is_a_no_op(owner: FakeViewer) -> None:
    owner.contour_state.stored = [_la(source="manual")]
    assert discard_pending_ai_contour(owner) is False
    assert owner.rendered == 0


def test_discard_removes_the_pending_contour_and_rerenders(owner: FakeViewer) -> None:
    owner.contour_state.stored = [_la(uid="uid-1")]
    assert discard_pending_ai_contour(owner) is True
    assert owner.contour_state.stored == []
    assert owner.rendered == 1


def test_discard_keeps_other_ai_contours_of_other_frames(owner: FakeViewer) -> None:
    other_frame = _la(frame=9, uid="uid-1")
    owner.contour_state.stored = [_la(uid="uid-1"), other_frame]
    assert discard_pending_ai_contour(owner) is True
    assert owner.contour_state.stored == [other_frame]
