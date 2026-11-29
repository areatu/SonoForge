"""Unit tests for the linear-caliper press seam.

``linear_caliper_press`` drives the two-click linear caliper: arm with
a label, first click places the preview, second click constrains the
endpoint to the M-mode axes and commits.  The press dismisses the
label picker, routes comparison kinds to the compare-press handler,
blocks during calibration and notifies the magnifier.  These tests use
a recording fake owner, so the click sequence, the constraint maths
and the lifecycle paths stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import Qt

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.viewer.linear_caliper_press import (
    begin_linear_caliper,
    clear_linear_caliper,
    constrain_linear_endpoint,
    cycle_caliper_label,
    handle_linear_caliper_mouse_press,
)


class FakeLabel:
    def __init__(self) -> None:
        self.text = ""

    def setText(self, text: str) -> None:
        self.text = text


class FakePicker:
    def __init__(self) -> None:
        self.visible = False
        self.cycle_selection_calls = 0
        self.cycle_selection_result = False
        self.cycle_labels: list[str] = []

    def cycle_visible_selection(self, *, emit_tab: bool) -> bool:
        self.cycle_selection_calls += 1
        return self.cycle_selection_result

    def cycle_label(self) -> str:
        label = f"Dist{len(self.cycle_labels) + 1}"
        self.cycle_labels.append(label)
        return label


class FakeView:
    def __init__(self) -> None:
        self.result: Any = None

    def mapSceneToView(self, point: Any) -> Any:
        from PySide6.QtCore import QPointF

        return QPointF(self.result[0], self.result[1]) if self.result is not None else None


class FakeRoi:
    def __init__(self) -> None:
        self.x0, self.y0, self.x1, self.y1 = 10.0, 20.0, 200.0, 180.0

    def contains(self, x: float, y: float) -> bool:
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1


class FakeComparisonState:
    def __init__(self) -> None:
        self.kind: Any = None
        self.resets = 0

    def reset(self) -> None:
        self.resets += 1
        self.kind = None


class FakeMagnifier:
    def __init__(self, sink: list[int]) -> None:
        self._sink = sink

    def notify_point_placed(self) -> None:
        self._sink.append(1)


class FakeViewer:
    """Recording stand-in for every hook the module touches."""

    def __init__(self) -> None:
        self._comparison_state = FakeComparisonState()
        self._current_frame: Any = object()
        self._linear_caliper_active = False
        self._linear_caliper_start: Any = None
        self._caliper_repeat_mode = False
        self._calibration_active = False
        self._caliper_sequence: list[str] = []
        self._caliper_sequence_size = 0
        self._syncing_state = False
        self._vertical_caliper_labels: set[str] = set()
        self._horizontal_time_caliper_labels: set[str] = set()
        self._current_caliper_label_value = "Dist1"
        self._measurement_label = FakeLabel()
        self.label_picker_owner = FakePicker()
        self.mmode = SimpleNamespace(
            reset_session_vertical_labels=lambda: self.calls.append("mmode_reset"),
            calibration_state=None,
        )
        self.view_point: Any = None
        self.map_event_result: Any = None
        self.constrained: Any = None
        self.commits: list[tuple[Any, Any]] = []
        self.compare_press_calls: list[Any] = []
        self.compare_press_result = False
        self.magnifier_sink: list[int] = []
        self._magnifier_controller = FakeMagnifier(self.magnifier_sink)
        self._view = FakeView()
        self.calls: list[str] = []
        self.set_labels: list[str] = []

    def is_label_picker_visible(self) -> bool:
        return self.label_picker_owner.visible

    def dismiss_label_picker(self) -> bool:
        self.calls.append("dismiss")
        return True

    def _handle_diameter_compare_press(self, ev: Any, *, stenosis: bool = False) -> bool:
        self.compare_press_calls.append((ev, stenosis))
        return self.compare_press_result

    def _map_view_event(self, ev: Any) -> Any:
        return self.map_event_result

    def _current_caliper_label(self) -> str:
        return self._current_caliper_label_value

    def _set_caliper_label(self, label: str) -> None:
        self.set_labels.append(label)
        self._current_caliper_label_value = label

    def _clear_linear_caliper_graphics(self) -> None:
        self.calls.append("clear_graphics")

    def _clear_calibration_caliper(self) -> None:
        self.calls.append("clear_calibration")

    def _update_linear_caliper_preview(self, start: Any, end: Any) -> None:
        self.calls.append(f"preview:{start},{end}")

    def _sync_persistent_loupe(self) -> None:
        self.calls.append("loupe")

    def _emit_stored_linear_measurements(self) -> None:
        self.calls.append("emit")

    def _constrain_linear_endpoint(self, start: Any, end: Any, label: Any = None) -> Any:
        return self.constrained if self.constrained is not None else end

    def _commit_linear_measurement_from_endpoints(self, start: Any, end: Any) -> None:
        self.commits.append((start, end))


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def _press(owner: FakeViewer, x: float, y: float, *, scene: bool = True) -> bool:
    from PySide6.QtCore import QPointF

    if scene:
        ev = SimpleNamespace(button=lambda: Qt.MouseButton.LeftButton, scenePos=lambda: QPointF(x, y))
        owner._view.result = (x, y)
    else:
        ev = SimpleNamespace(button=lambda: Qt.MouseButton.LeftButton)
        owner._view.result = None
    return handle_linear_caliper_mouse_press(owner, ev)


# ── begin ────────────────────────────────────────────────────────────


def test_begin_resets_comparison_and_arms(owner: FakeViewer) -> None:
    owner._comparison_state.kind = "diameter"
    assert begin_linear_caliper(owner, "Dist5") is True
    assert owner._comparison_state.kind is None
    assert "clear_graphics" in owner.calls
    assert "clear_calibration" in owner.calls
    assert owner.set_labels == ["Dist5"]
    assert owner._linear_caliper_active is True
    assert owner._linear_caliper_start is None
    assert owner._measurement_label.text == tr("viewer.linear_caliper_click_start", label="Dist5")
    assert "loupe" in owner.calls


def test_begin_without_frame_fails(owner: FakeViewer) -> None:
    owner._current_frame = None
    assert begin_linear_caliper(owner, "Dist1") is False


# ── cycle ────────────────────────────────────────────────────────────


def test_cycle_prefers_visible_selection(owner: FakeViewer) -> None:
    owner.label_picker_owner.cycle_selection_result = True
    cycle_caliper_label(owner)
    assert owner.label_picker_owner.cycle_labels == []
    assert owner._measurement_label.text == ""


def test_cycle_inactive_shows_label_dash(owner: FakeViewer) -> None:
    cycle_caliper_label(owner)
    assert owner._measurement_label.text == "Dist1: —"
    assert owner._linear_caliper_start is None


def test_cycle_active_resets_start(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    owner._linear_caliper_start = (5.0, 5.0)
    cycle_caliper_label(owner)
    assert owner._linear_caliper_start is None
    assert "clear_graphics" in owner.calls
    assert owner._measurement_label.text == tr("viewer.linear_caliper_click_start", label="Dist1")


# ── clear ────────────────────────────────────────────────────────────


def test_clear_resets_everything(owner: FakeViewer) -> None:
    owner._comparison_state.kind = "area"
    owner._linear_caliper_active = True
    owner._caliper_repeat_mode = True
    owner._caliper_sequence = ["Dist7"]
    owner._caliper_sequence_size = 2
    clear_linear_caliper(owner)
    assert owner._comparison_state.kind is None
    assert owner._linear_caliper_active is False
    assert owner._caliper_repeat_mode is False
    assert owner._caliper_sequence == []
    assert owner._caliper_sequence_size == 0
    assert "mmode_reset" in owner.calls
    assert owner._measurement_label.text == "Dist1: —"
    assert "emit" in owner.calls


def test_clear_suppressed_emit_while_syncing(owner: FakeViewer) -> None:
    owner._syncing_state = True
    clear_linear_caliper(owner)
    assert "emit" not in owner.calls


# ── press routing ────────────────────────────────────────────────────


def test_press_dismisses_picker_first(owner: FakeViewer) -> None:
    owner.label_picker_owner.visible = True
    owner._linear_caliper_active = False
    assert handle_linear_caliper_mouse_press(owner, SimpleNamespace()) is False
    assert "dismiss" in owner.calls


def test_press_routes_comparison_kinds(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    owner._comparison_state.kind = "diameter"
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.LeftButton)
    assert handle_linear_caliper_mouse_press(owner, ev) is False
    assert owner.compare_press_calls == [(ev, False)]
    owner._comparison_state.kind = "stenosis_diameter"
    assert handle_linear_caliper_mouse_press(owner, ev) is False
    assert owner.compare_press_calls[-1] == (ev, True)


def test_press_ignores_right_button(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.RightButton, scenePos=lambda: None)
    assert handle_linear_caliper_mouse_press(owner, ev) is False


def test_press_blocked_during_calibration(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    owner._calibration_active = True
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.LeftButton, scenePos=lambda: None)
    assert handle_linear_caliper_mouse_press(owner, ev) is False
    assert owner.magnifier_sink == []


def test_press_maps_scene_then_view_event(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    assert _press(owner, 12.0, 30.0) is True
    assert owner._linear_caliper_start == (12.0, 30.0)
    assert "preview:(12.0, 30.0),(12.0, 30.0)" in owner.calls
    assert owner._measurement_label.text == tr("viewer.linear_caliper_click_end", label="Dist1")
    assert owner.magnifier_sink == [1]


def test_press_falls_back_to_view_event_mapping(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    owner.map_event_result = (7.0, 9.0)
    assert _press(owner, 0.0, 0.0, scene=False) is True
    assert owner._linear_caliper_start == (7.0, 9.0)


def test_press_without_any_mapping_fails(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    assert _press(owner, 0.0, 0.0, scene=False) is False


def test_second_click_constrains_and_commits(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    owner._linear_caliper_start = (10.0, 10.0)
    owner.constrained = (10.0, 55.0)
    assert _press(owner, 60.0, 55.0) is True
    assert owner.commits == [((10.0, 10.0), (10.0, 55.0))]


def test_press_outside_mmode_roi_prompts(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    owner._vertical_caliper_labels = {"M1"}
    owner._current_caliper_label_value = "M1"
    owner.mmode = SimpleNamespace(
        reset_session_vertical_labels=lambda: None,
        calibration_state=SimpleNamespace(roi=FakeRoi()),
    )
    owner.map_event_result = (300.0, 40.0)  # outside roi x-range
    assert _press(owner, 0.0, 0.0, scene=False) is True
    assert owner._measurement_label.text == tr("viewer.tapse_click_in_mmode")
    assert owner._linear_caliper_start is None


def test_press_inside_mmode_roi_places_point(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    owner._vertical_caliper_labels = {"M1"}
    owner._current_caliper_label_value = "M1"
    owner.mmode = SimpleNamespace(
        reset_session_vertical_labels=lambda: None,
        calibration_state=SimpleNamespace(roi=FakeRoi()),
    )
    owner.map_event_result = (100.0, 40.0)
    assert _press(owner, 0.0, 0.0, scene=False) is True
    assert owner._linear_caliper_start == (100.0, 40.0)


# ── constrain ────────────────────────────────────────────────────────


def test_constrain_vertical_clamps_to_roi_y(owner: FakeViewer) -> None:
    owner._vertical_caliper_labels = {"M1"}
    owner.mmode = SimpleNamespace(calibration_state=SimpleNamespace(roi=FakeRoi()))
    result = constrain_linear_endpoint(owner, (50.0, 30.0), (80.0, 400.0), "M1")
    assert result == (50.0, 180.0)  # x pinned to start, y clamped


def test_constrain_horizontal_clamps_to_roi_x(owner: FakeViewer) -> None:
    owner._horizontal_time_caliper_labels = {"T1"}
    owner.mmode = SimpleNamespace(calibration_state=SimpleNamespace(roi=FakeRoi()))
    result = constrain_linear_endpoint(owner, (50.0, 30.0), (400.0, 80.0), "T1")
    assert result == (200.0, 30.0)  # y pinned to start, x clamped


def test_constrain_uses_current_label_by_default(owner: FakeViewer) -> None:
    owner._vertical_caliper_labels = {"Dist1"}
    result = constrain_linear_endpoint(owner, (50.0, 30.0), (80.0, 400.0))
    assert result == (50.0, 400.0)  # no calibration state -> no clamp


def test_constrain_unconstrained_label(owner: FakeViewer) -> None:
    result = constrain_linear_endpoint(owner, (50.0, 30.0), (80.0, 400.0), "Dist1")
    assert result == (80.0, 400.0)
