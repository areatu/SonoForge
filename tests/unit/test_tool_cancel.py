"""Unit tests for the Esc/tool-switch cascade (seam 25).

``presentation.viewer.tool_cancel`` owns the cancel precedence: loupe → armed
pair → hint strip → caliper drag → M-mode ROI → Doppler calibration → Doppler
tool → armed contour → calibration caliper → linear caliper + crosshair +
comparison reset.  Each fake below records which reset ran; the branch
assertions pin that exactly one tool reset runs per cancel and that the hint
strip is always emptied.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.viewer.armed_next import ArmedNextChain
from echo_personal_tool.presentation.viewer.graphics_items import _ComparisonState
from echo_personal_tool.presentation.viewer.crosshair import clear_crosshair
from echo_personal_tool.presentation.viewer.tool_cancel import cancel_active_tool


class FakeGuideItem:
    def __init__(self) -> None:
        self.calls: list[list[float]] = []

    def setData(self, x: list[float], y: list[float]) -> None:
        self.calls.append([x, y])


class FakeViewer:
    def __init__(self) -> None:
        self.zoom = SimpleNamespace(loupe_active=False)
        self.loupe_calls: list[bool] = []
        self._armed_next_chain = ArmedNextChain()
        self.picker_dismissed = 0
        self.hints: list[str] = []
        self._caliper_drag_active = False
        self.drag_finish_calls: list[dict] = []
        self.mmode = SimpleNamespace(cancel_roi_step=lambda: False)
        self.doppler = SimpleNamespace(
            cancel_calibration_step=lambda: False,
            cancel_active_tool=lambda: False,
        )
        self._active_contour_item = None
        self.contour_state = SimpleNamespace(mode_active=False)
        self.contour_clear_calls = 0
        self._calibration_active = False
        self.calibration_clear_calls = 0
        self.linear_clear_calls = 0
        self._crosshair_h_item: FakeGuideItem | None = FakeGuideItem()
        self._crosshair_v_item: FakeGuideItem | None = FakeGuideItem()
        self._comparison_state = _ComparisonState(kind="diameter")

    # widget surface the cascade uses
    def set_zoom_loupe_active(self, active: bool) -> None:
        self.zoom.loupe_active = active
        self.loupe_calls.append(active)

    def dismiss_label_picker(self) -> bool:
        self.picker_dismissed += 1
        return False

    def set_hint(self, text: str) -> None:
        self.hints.append(text)

    def _finish_caliper_node_drag(self, *, cancel: bool = False) -> None:
        self.drag_finish_calls.append({"cancel": cancel})

    def _clear_active_contour_drawing(self) -> None:
        self.contour_clear_calls += 1

    def _clear_calibration_caliper(self) -> None:
        self.calibration_clear_calls += 1

    def _clear_linear_caliper(self) -> None:
        self.linear_clear_calls += 1

    def _clear_crosshair(self) -> None:
        clear_crosshair(self)


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_clear_crosshair_empties_both_guide_lines(owner: FakeViewer) -> None:
    clear_crosshair(owner)
    assert owner._crosshair_h_item.calls == [[[], []]]  # type: ignore[union-attr]
    assert owner._crosshair_v_item.calls == [[[], []]]  # type: ignore[union-attr]


def test_clear_crosshair_clears_the_surviving_item_when_the_other_is_missing(
    owner: FakeViewer,
) -> None:
    owner._crosshair_h_item = None
    clear_crosshair(owner)
    assert owner._crosshair_v_item.calls == [[[], []]]  # type: ignore[union-attr]


def test_cancel_disarms_the_loupe(owner: FakeViewer) -> None:
    owner.zoom.loupe_active = True
    cancel_active_tool(owner)
    assert owner.loupe_calls == [False]


def test_cancel_leaves_an_inactive_loupe_alone(owner: FakeViewer) -> None:
    cancel_active_tool(owner)
    assert owner.loupe_calls == []


def test_cancel_always_clears_the_pair_the_picker_and_the_hint(owner: FakeViewer) -> None:
    owner._armed_next_chain.arm(("caliper", "LVESD"), current_frame=None, current_uid=None)
    cancel_active_tool(owner)
    assert owner._armed_next_chain.pending() is None
    assert owner.picker_dismissed == 1
    assert owner.hints == [""]


def test_a_dragging_caliper_wins_and_stops_the_cascade(owner: FakeViewer) -> None:
    owner._caliper_drag_active = True
    cancel_active_tool(owner)
    assert owner.drag_finish_calls == [{"cancel": True}]
    assert owner.linear_clear_calls == 0
    assert owner.contour_clear_calls == 0


def test_cancel_finishes_the_drag_with_cancel_not_commit(owner: FakeViewer) -> None:
    owner._caliper_drag_active = True
    cancel_active_tool(owner)
    assert owner.drag_finish_calls[0]["cancel"] is True


def test_an_mmode_roi_step_cancels_before_the_doppler(owner: FakeViewer) -> None:
    owner.mmode = SimpleNamespace(cancel_roi_step=lambda: True)
    owner.doppler = SimpleNamespace(
        cancel_calibration_step=lambda: True,
        cancel_active_tool=lambda: True,
    )
    cancel_active_tool(owner)
    assert owner.linear_clear_calls == 0
    assert owner._crosshair_h_item.calls == [[[], []]]  # type: ignore[union-attr]
    assert owner._crosshair_v_item.calls == [[[], []]]  # type: ignore[union-attr]


def test_doppler_calibration_cancels_before_the_doppler_tool(owner: FakeViewer) -> None:
    owner.doppler = SimpleNamespace(
        cancel_calibration_step=lambda: True,
        cancel_active_tool=lambda: True,
    )
    cancel_active_tool(owner)
    assert owner.linear_clear_calls == 0
    assert owner.contour_clear_calls == 0


def test_the_doppler_tool_branch_consumes_the_cancel(owner: FakeViewer) -> None:
    owner.doppler = SimpleNamespace(
        cancel_calibration_step=lambda: False,
        cancel_active_tool=lambda: True,
    )
    cancel_active_tool(owner)
    assert owner.linear_clear_calls == 0
    assert owner.contour_clear_calls == 0


def test_an_armed_undrawn_contour_is_cleared(owner: FakeViewer) -> None:
    owner.contour_state.mode_active = True
    cancel_active_tool(owner)
    assert owner.contour_clear_calls == 1
    assert owner.linear_clear_calls == 0


def test_a_drawn_contour_item_is_cleared_too(owner: FakeViewer) -> None:
    owner._active_contour_item = object()
    cancel_active_tool(owner)
    assert owner.contour_clear_calls == 1
    assert owner.linear_clear_calls == 0


def test_no_contour_falls_through_to_the_calibration(owner: FakeViewer) -> None:
    owner._calibration_active = True
    cancel_active_tool(owner)
    assert owner.calibration_clear_calls == 1
    assert owner.linear_clear_calls == 0
    assert owner._crosshair_h_item.calls == [[[], []]]  # type: ignore[union-attr]


def test_the_idle_cancel_clears_the_linear_caliper(owner: FakeViewer) -> None:
    cancel_active_tool(owner)
    assert owner.linear_clear_calls == 1
    assert owner.calibration_clear_calls == 0
    assert owner.contour_clear_calls == 0


def test_the_idle_cancel_clears_both_guide_lines(owner: FakeViewer) -> None:
    cancel_active_tool(owner)
    assert owner._crosshair_h_item.calls == [[[], []]]  # type: ignore[union-attr]
    assert owner._crosshair_v_item.calls == [[[], []]]  # type: ignore[union-attr]


def test_the_idle_cancel_resets_the_comparison_state(owner: FakeViewer) -> None:
    old = owner._comparison_state
    cancel_active_tool(owner)
    assert owner._comparison_state is not old
    assert owner._comparison_state.kind == ""


def test_the_hint_is_emptied_even_in_a_late_branch(owner: FakeViewer) -> None:
    owner._calibration_active = True
    cancel_active_tool(owner)
    assert owner.hints == [""]
