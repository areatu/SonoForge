"""Unit tests for the caliper node drag seam.

``caliper_drag`` moves one endpoint of a stored persistent caliper:
re-constrain, re-measure, write back into the ``(label, frame)`` key,
follow with the comparison recalculation and the results overlay;
cancel restores the original, selection highlights the nodes, deletion
pushes onto the undo/redo stack.  These tests use a recording fake
owner with stub graphics triples, so the drag state machine, the node
geometry hand-off and the guards stay pinned.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import Qt

from echo_personal_tool.application.measurement_undo_redo import UndoEntry
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.viewer.caliper_drag import (
    apply_caliper_node_drag,
    begin_caliper_node_drag,
    caliper_node_edit_allowed,
    delete_selected_caliper,
    finish_caliper_node_drag,
    handle_caliper_drag_release,
    select_caliper,
    update_results_overlay_for_caliper_drag,
)


class FakeSignal:
    def __init__(self) -> None:
        self.emitted: list[Any] = []

    def emit(self, *args: Any) -> None:
        self.emitted.append(args)


class FakeLabel:
    def __init__(self) -> None:
        self.text = ""

    def setText(self, text: str) -> None:
        self.text = text


class FakeOverlayLabel:
    def __init__(self) -> None:
        self.html = ""
        self.sized = 0
        self.shown = 0
        self.raised = 0

    def setText(self, html: str) -> None:
        self.html = html

    def adjustSize(self) -> None:
        self.sized += 1

    def show(self) -> None:
        self.shown += 1

    def raise_(self) -> None:
        self.raised += 1


class FakeOverlayController:
    """The overlay box owner: decides whether the text may be shown at all."""

    def __init__(self, label: FakeOverlayLabel, *, hidden: bool = False) -> None:
        self.label = label
        self.hidden = hidden
        self.texts: list[str] = []

    def set_text(self, html: str) -> None:
        self.texts.append(html)
        self.label.setText(html)
        self.label.adjustSize()
        if not self.hidden:
            self.label.show()
        self.label.raise_()


class FakeNode:
    def __init__(self) -> None:
        self.pens: list[Any] = []
        self.data: list[Any] = []
        self.selected: list[bool] = []
        self.shown = 0

    def setPen(self, pen: Any) -> None:
        self.pens.append(pen)

    def setData(self, *args: Any) -> None:
        self.data.append(args)

    def set_selected(self, value: bool) -> None:
        self.selected.append(value)

    def show(self) -> None:
        self.shown += 1


class FakeLine:
    def __init__(self) -> None:
        self.pens: list[Any] = []
        self.data: list[Any] = []
        self.shown = 0

    def setPen(self, pen: Any) -> None:
        self.pens.append(pen)

    def setData(self, *args: Any) -> None:
        self.data.append(args)

    def show(self) -> None:
        self.shown += 1


class FakeManager:
    def __init__(self) -> None:
        self.pushed: list[UndoEntry] = []

    def push(self, entry: UndoEntry) -> None:
        self.pushed.append(entry)


class FakeViewer:
    """Recording stand-in for every hook the drag functions touch."""

    def __init__(self) -> None:
        self._linear_caliper_active = False
        self._linear_caliper_start: Any = None
        self._comparison_state = SimpleNamespace(kind=None, segment2_end=None)
        self._stored_linear_measurements: dict[tuple[str, int], LinearMeasurement] = {}
        self._persistent_linear_graphics: list[Any] = []
        self._caliper_drag_active = False
        self._caliper_drag_key: Any = None
        self._caliper_drag_node: Any = None
        self._caliper_drag_original: Any = None
        self._caliper_drag_persistent_items: Any = None
        self._selected_caliper_key: Any = None
        self._length_display_unit = "mm"
        self._measurement_label = FakeLabel()
        self._results_overlay_label: Any = None
        self._results_overlay_controller: Any = None
        self._undo_redo = FakeManager()
        self.constrain_result: Any = None
        self.remeasured: list[tuple[Any, Any, str, bool]] = []
        self.measure_result: Any = None
        self.label_graphics: list[dict[str, Any]] = []
        self.derived_lines: list[str] = []
        self.calls: list[str] = []

    def _caliper_pen(self, color: Any) -> Any:
        return f"pen:{color}"

    def _constrain_linear_endpoint(self, start: Any, end: Any, label: Any = None) -> Any:
        return self.constrain_result if self.constrain_result is not None else end

    def _linear_measurement_from_endpoints(
        self, start: Any, end: Any, label: str, *, spatial_only: bool = False
    ) -> LinearMeasurement:
        self.remeasured.append((start, end, label, spatial_only))
        if self.measure_result is not None:
            return self.measure_result
        return LinearMeasurement(label=label, pixel_length=10.0, millimeter_length=1.0, frame_index=3)

    def _update_caliper_label_graphics(self, start: Any, end: Any, **kw: Any) -> None:
        self.label_graphics.append({"start": start, "end": end, **kw})

    def _clear_linear_caliper_graphics(self) -> None:
        self.calls.append("clear_graphics")

    def _emit_stored_linear_measurements(self) -> None:
        self.calls.append("emit")

    def _render_persistent_linear_calipers(self) -> None:
        self.calls.append("render")

    def _refresh_frame_overlays(self) -> None:
        self.calls.append("overlays")


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def _m(label: str = "Dist1", start: Any = (0.0, 0.0), end: Any = (10.0, 0.0)) -> LinearMeasurement:
    return LinearMeasurement(label=label, pixel_length=10.0, millimeter_length=1.0, frame_index=3, start=start, end=end)


def _graphics(key: tuple[str, int]) -> tuple[FakeLine, FakeNode, FakeNode, tuple[str, int]]:
    return (FakeLine(), FakeNode(), FakeNode(), key)


# ── edit allowed ─────────────────────────────────────────────────────


def test_edit_allowed_when_caliper_inactive(owner: FakeViewer) -> None:
    assert caliper_node_edit_allowed(owner) is True


def test_edit_blocked_while_first_point_pending(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    owner._linear_caliper_start = None  # armed but no point yet
    assert caliper_node_edit_allowed(owner) is True
    owner._linear_caliper_start = (5.0, 5.0)
    assert caliper_node_edit_allowed(owner) is False


def test_edit_blocked_while_comparison_second_segment_pending(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    owner._comparison_state = SimpleNamespace(kind="diameter", segment2_end=None)
    assert caliper_node_edit_allowed(owner) is False
    owner._comparison_state = SimpleNamespace(kind="diameter", segment2_end=(1.0, 1.0))
    assert caliper_node_edit_allowed(owner) is True


# ── begin ────────────────────────────────────────────────────────────


def test_begin_sets_drag_state_and_highlights(owner: FakeViewer) -> None:
    key = ("Dist1", 3)
    owner._stored_linear_measurements[key] = _m()
    g = _graphics(key)
    owner._persistent_linear_graphics = [g]
    begin_caliper_node_drag(owner, key, 1, 4.0, 5.0)
    assert owner._caliper_drag_active is True
    assert owner._caliper_drag_key == key
    assert owner._caliper_drag_node == 1
    assert owner._caliper_drag_original is owner._stored_linear_measurements[key]
    assert owner._caliper_drag_persistent_items is g
    assert g[0].pens == ["pen:#ffb300"]  # the resolved overlay.caliper token
    assert g[1].pens == ["pen:#ffb300"]
    assert g[2].pens == ["pen:#ffb300"]


def test_begin_blocked_when_edit_not_allowed(owner: FakeViewer) -> None:
    owner._linear_caliper_active = True
    owner._linear_caliper_start = (1.0, 1.0)
    begin_caliper_node_drag(owner, ("Dist1", 3), 0, 0.0, 0.0)
    assert owner._caliper_drag_active is False


def test_begin_blocked_without_measurement(owner: FakeViewer) -> None:
    begin_caliper_node_drag(owner, ("Ghost", 9), 0, 0.0, 0.0)
    assert owner._caliper_drag_active is False


# ── apply ────────────────────────────────────────────────────────────


def test_apply_moves_end_node_and_updates_store(owner: FakeViewer) -> None:
    key = ("Dist1", 3)
    m = _m()
    owner._stored_linear_measurements[key] = m
    g = _graphics(key)
    owner._persistent_linear_graphics = [g]
    begin_caliper_node_drag(owner, key, 1, 0.0, 0.0)
    owner.constrain_result = (0.0, 7.0)
    owner.measure_result = _m(start=(0.0, 0.0), end=(0.0, 7.0))
    apply_caliper_node_drag(owner, 3.0, 7.0)
    assert owner.remeasured == [((0.0, 0.0), (0.0, 7.0), "Dist1", True)]
    updated = owner._stored_linear_measurements[key]
    assert updated.start == (0.0, 0.0)
    assert updated.end == (0.0, 7.0)
    assert g[0].data[-1] == ([0.0, 0.0], [0.0, 7.0])
    assert owner.label_graphics[0]["is_preview"] is True
    assert owner._measurement_label.text == updated.display_text(length_unit="mm")


def test_apply_moves_start_node_around_end(owner: FakeViewer) -> None:
    key = ("Dist1", 3)
    owner._stored_linear_measurements[key] = _m()
    begin_caliper_node_drag(owner, key, 0, 0.0, 0.0)
    owner.constrain_result = (2.0, 2.0)
    apply_caliper_node_drag(owner, 2.0, 2.0)
    # node 0: the fixed end becomes the constraint origin
    assert owner.remeasured[0][0] == (2.0, 2.0)
    assert owner.remeasured[0][1] == (10.0, 0.0)


def test_apply_updates_comparison_recalcs(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []
    monkeypatch.setattr(
        "echo_personal_tool.presentation.viewer.caliper_drag.recalculate_percent_d",
        lambda kind, store: calls.append(("pct", kind)),
    )
    monkeypatch.setattr(
        "echo_personal_tool.presentation.viewer.caliper_drag.recalculate_stenosis_diameter",
        lambda kind, store: calls.append(("sten", kind)),
    )
    key = ("Dist1", 3)
    owner._stored_linear_measurements[key] = _m()
    owner._comparison_state = SimpleNamespace(kind="diameter", segment2_end=None)
    begin_caliper_node_drag(owner, key, 1, 0.0, 0.0)
    apply_caliper_node_drag(owner, 1.0, 1.0)
    assert ("pct", "diameter") in calls and ("sten", "diameter") in calls


def test_apply_guards(owner: FakeViewer) -> None:
    apply_caliper_node_drag(owner, 1.0, 1.0)  # inactive
    assert owner.remeasured == []
    owner._caliper_drag_active = True
    owner._caliper_drag_key = ("Ghost", 9)
    apply_caliper_node_drag(owner, 1.0, 1.0)  # measurement gone
    assert owner.remeasured == []


def test_apply_keeps_submillimeter_flag(owner: FakeViewer) -> None:
    key = ("Dist1", 3)
    owner._stored_linear_measurements[key] = replace(_m(), submillimeter=True)
    owner.measure_result = _m()
    begin_caliper_node_drag(owner, key, 1, 0.0, 0.0)
    apply_caliper_node_drag(owner, 1.0, 2.0)
    assert owner._stored_linear_measurements[key].submillimeter is True


# ── finish ───────────────────────────────────────────────────────────


def test_finish_resets_and_renders(owner: FakeViewer) -> None:
    key = ("Dist1", 3)
    owner._stored_linear_measurements[key] = _m()
    g = _graphics(key)
    owner._persistent_linear_graphics = [g]
    begin_caliper_node_drag(owner, key, 1, 0.0, 0.0)
    finish_caliper_node_drag(owner)
    assert owner._caliper_drag_active is False
    assert owner._caliper_drag_key is None
    assert g[0].shown == 1 and g[1].shown == 1 and g[2].shown == 1
    assert owner.calls == ["clear_graphics", "emit", "render", "overlays"]


def test_finish_cancel_restores_original(owner: FakeViewer) -> None:
    key = ("Dist1", 3)
    m = _m()
    owner._stored_linear_measurements[key] = m
    begin_caliper_node_drag(owner, key, 1, 0.0, 0.0)
    owner._stored_linear_measurements[key] = replace(m, pixel_length=99.0)
    finish_caliper_node_drag(owner, cancel=True)
    assert owner._stored_linear_measurements[key] is m


def test_finish_without_drag_is_noop(owner: FakeViewer) -> None:
    finish_caliper_node_drag(owner)
    assert owner.calls == []


# ── results overlay ──────────────────────────────────────────────────


def test_results_overlay_dedupes_by_label_and_appends_derived(
    owner: FakeViewer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "echo_personal_tool.presentation.viewer.caliper_drag.derived_volume_lines",
        lambda deduped: ["derived-line"],
    )
    owner._results_overlay_label = FakeOverlayLabel()
    owner._results_overlay_controller = FakeOverlayController(owner._results_overlay_label)
    owner._stored_linear_measurements = {
        ("Dist1", 3): _m("Dist1"),
        ("Dist1", 5): replace(_m("Dist1"), pixel_length=7.0),
        ("Dist2", 3): _m("Dist2"),
    }
    update_results_overlay_for_caliper_drag(owner, _m())
    lines = owner._results_overlay_label.html.split("<br>")
    assert len(lines) == 3  # two labels + one derived
    assert "derived-line" in lines
    assert owner._results_overlay_label.sized == 1
    assert owner._results_overlay_label.shown == 1


def test_a_hidden_results_box_stays_hidden_while_a_caliper_is_dragged(
    owner: FakeViewer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """«Скрыть» is a decision of the operator — dragging must not undo it."""
    monkeypatch.setattr(
        "echo_personal_tool.presentation.viewer.caliper_drag.derived_volume_lines",
        lambda deduped: ["derived-line"],
    )
    label = FakeOverlayLabel()
    owner._results_overlay_label = label
    owner._results_overlay_controller = FakeOverlayController(label, hidden=True)
    owner._stored_linear_measurements = {("Dist1", 3): _m("Dist1")}
    update_results_overlay_for_caliper_drag(owner, _m())
    assert owner._results_overlay_controller.texts == [label.html]  # the text is kept up to date
    assert label.shown == 0


def test_results_overlay_without_label_is_noop(owner: FakeViewer) -> None:
    update_results_overlay_for_caliper_drag(owner, _m())
    assert owner._results_overlay_label is None


# ── release / selection / delete ─────────────────────────────────────


def test_release_left_button_finishes(owner: FakeViewer) -> None:
    key = ("Dist1", 3)
    owner._stored_linear_measurements[key] = _m()
    begin_caliper_node_drag(owner, key, 1, 0.0, 0.0)
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.LeftButton)
    assert handle_caliper_drag_release(owner, ev) is True
    assert owner._caliper_drag_active is False


def test_release_inactive_is_false(owner: FakeViewer) -> None:
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.LeftButton)
    assert handle_caliper_drag_release(owner, ev) is False


def test_select_highlights_matching_nodes(owner: FakeViewer) -> None:
    g1 = _graphics(("Dist1", 3))
    g2 = _graphics(("Dist2", 3))
    owner._persistent_linear_graphics = [g1, g2]
    select_caliper(owner, ("Dist1", 3))
    assert g1[1].selected == [True] and g1[2].selected == [True]
    assert g2[1].selected == [False] and g2[2].selected == [False]
    assert owner._selected_caliper_key == ("Dist1", 3)
    select_caliper(owner, ("Dist1", 3))  # same key: no-op
    assert g1[1].selected == [True]


def test_delete_selected_pushes_undo_and_renders(owner: FakeViewer) -> None:
    key = ("Dist1", 3)
    m = _m()
    owner._stored_linear_measurements[key] = m
    owner._selected_caliper_key = key
    assert delete_selected_caliper(owner) is True
    assert key not in owner._stored_linear_measurements
    assert owner._selected_caliper_key is None
    assert len(owner._undo_redo.pushed) == 1
    assert owner._undo_redo.pushed[0].payload == {"key": key, "measurement": m}
    assert owner.calls == ["emit", "render", "overlays"]


def test_delete_without_selection_is_false(owner: FakeViewer) -> None:
    assert delete_selected_caliper(owner) is False
