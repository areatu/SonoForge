"""Unit tests for the armed-next viewer entry points (seam 23).

``presentation.viewer.armed_next_actions`` is the viewer-facing glue over the
``ArmedNextChain`` state machine: arming caliper/contour steps, reporting the
pending step, the «scroll to another frame» hint and the dispatch into the
tool-start helpers.  The fake viewer carries a real ``ArmedNextChain`` (the
state machine itself is covered by ``test_armed_next_chain.py``) plus recorders
for the tool starts and hints.
"""

from __future__ import annotations

from typing import Any

import pytest

from echo_personal_tool.presentation.viewer.armed_next import ArmedNextChain
from echo_personal_tool.presentation.viewer.armed_next_actions import (
    arm_next_caliper,
    arm_next_contour,
    armed_next,
    armed_next_waits_for_another_frame,
    clear_armed_next,
    hint_armed_next_needs_another_frame,
    start_armed_next,
)


class FakeViewer:
    """Widget stand-in: real chain, scripted position, recorded starts."""

    def __init__(self, frame: int | None = 3, uid: str | None = "uid-1") -> None:
        self._armed_next_chain = ArmedNextChain()
        self._frame = frame
        self._uid = uid
        self.started: list[tuple] = []
        self.hints: list[str] = []

    def _current_frame_index(self) -> int | None:
        return self._frame

    def current_instance_uid(self) -> str | None:
        return self._uid

    def start_linear_caliper_for(self, label: str) -> bool:
        self.started.append(("caliper", label))
        return True

    def start_contour(self, *, chamber: str, view: str, phase: str) -> bool:
        self.started.append(("contour", chamber, view, phase))
        return True

    def start_model_contour(self, *, chamber: str, view: str, phase: str) -> bool:
        self.started.append(("model_contour", chamber, view, phase))
        return True

    def set_hint(self, text: str) -> None:
        self.hints.append(text)


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_armed_next_is_none_when_nothing_is_armed(owner: FakeViewer) -> None:
    assert armed_next(owner) is None


def test_arm_next_caliper_stores_the_label_step(owner: FakeViewer) -> None:
    arm_next_caliper(owner, "LVESD")
    assert armed_next(owner) == ("caliper", "LVESD")


def test_arm_next_caliper_coerces_the_label_to_str(owner: FakeViewer) -> None:
    arm_next_caliper(owner, 42)
    assert armed_next(owner) == ("caliper", "42")


def test_arm_next_contour_uppercases_and_defaults_model_off(owner: FakeViewer) -> None:
    arm_next_contour(owner, chamber="lv", view="a4c", phase="es")
    assert armed_next(owner) == ("contour", "LV", "A4C", "ES", False)


def test_arm_next_contour_propagates_model_flag(owner: FakeViewer) -> None:
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES", model=True)
    assert armed_next(owner) == ("contour", "LV", "A4C", "ES", True)


def test_clear_armed_next_forgets_the_step(owner: FakeViewer) -> None:
    arm_next_caliper(owner, "LVESD")
    clear_armed_next(owner)
    assert armed_next(owner) is None


def test_waits_for_another_frame_is_false_when_nothing_is_armed(owner: FakeViewer) -> None:
    assert armed_next_waits_for_another_frame(owner) is False


def test_waits_on_the_arming_frame(owner: FakeViewer) -> None:
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES")
    assert armed_next_waits_for_another_frame(owner) is True


def test_does_not_wait_after_scrolling_to_another_frame(owner: FakeViewer) -> None:
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES")
    owner._frame = 9
    assert armed_next_waits_for_another_frame(owner) is False


def test_a_still_image_never_waits(owner: FakeViewer) -> None:
    owner._frame = None
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES")
    assert armed_next_waits_for_another_frame(owner) is False


def test_another_clip_releases_the_gate(owner: FakeViewer) -> None:
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES")
    owner._frame = 9
    owner._uid = "uid-2"
    assert armed_next_waits_for_another_frame(owner) is False


def test_hint_names_the_phase_for_a_gated_contour(owner: FakeViewer) -> None:
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES")
    hint_armed_next_needs_another_frame(owner)
    assert len(owner.hints) == 1
    assert "ES" in owner.hints[0]


def test_hint_is_generic_when_nothing_is_armed(owner: FakeViewer) -> None:
    hint_armed_next_needs_another_frame(owner)
    assert len(owner.hints) == 1


def test_start_returns_false_when_nothing_is_armed(owner: FakeViewer) -> None:
    assert start_armed_next(owner) is False
    assert owner.started == []


def test_start_is_gated_on_the_arming_frame(owner: FakeViewer) -> None:
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES")
    assert start_armed_next(owner) is False
    assert owner.started == []
    assert armed_next(owner) == ("contour", "LV", "A4C", "ES", False)


def test_start_launches_the_caliper_after_scrolling(owner: FakeViewer) -> None:
    arm_next_caliper(owner, "LVESD")
    owner._frame = 9
    assert start_armed_next(owner) is True
    assert owner.started == [("caliper", "LVESD")]
    assert armed_next(owner) is None


def test_start_force_bypasses_the_frame_gate(owner: FakeViewer) -> None:
    arm_next_caliper(owner, "LVESD")
    assert start_armed_next(owner, force=True) is True
    assert owner.started == [("caliper", "LVESD")]


def test_start_launches_the_plain_contour(owner: FakeViewer) -> None:
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES")
    owner._frame = 9
    assert start_armed_next(owner) is True
    assert owner.started == [("contour", "LV", "A4C", "ES")]


def test_start_force_launches_the_plain_contour(owner: FakeViewer) -> None:
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES")
    assert start_armed_next(owner, force=True) is True
    assert owner.started == [("contour", "LV", "A4C", "ES")]


def test_start_routes_the_model_contour(owner: FakeViewer) -> None:
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES", model=True)
    owner._frame = 9
    assert start_armed_next(owner) is True
    assert owner.started == [("model_contour", "LV", "A4C", "ES")]


def test_start_leaves_nothing_pending_after_a_gated_second_try(
    owner: Any,
) -> None:
    arm_next_contour(owner, chamber="LV", view="A4C", phase="ES")
    assert start_armed_next(owner) is False
    owner._frame = 9
    assert start_armed_next(owner) is True
    assert start_armed_next(owner) is False
    assert owner.started == [("contour", "LV", "A4C", "ES")]
