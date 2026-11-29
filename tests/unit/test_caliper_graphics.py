"""Unit tests for the linear-caliper graphics seam.

``linear_caliper_graphics`` draws everything the linear caliper shows:
the active preview line with its ``+`` marker, the persistent per-frame
caliper lines with draggable end nodes, the inline labels (preview item
reused, persistent items accumulated) and the measurement-label prompt
previews.  These tests use a recording fake owner with real pyqtgraph
items on a stub view, so the reuse/accumulate behaviour, the label
layout call-through and the prompt branches stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pyqtgraph as pg
import pytest

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.viewer.linear_caliper_graphics import (
    clear_linear_caliper_graphics,
    clear_persistent_linear_calipers,
    create_linear_graphics_items,
    ensure_linear_caliper_graphics,
    render_persistent_linear_calipers,
    update_caliper_label_graphics,
    update_linear_caliper_label_preview,
    update_linear_caliper_label_preview_from_state,
    update_linear_caliper_preview,
)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def qapp() -> Any:
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class FakeView:
    def __init__(self) -> None:
        self.added: list[Any] = []
        self.removed: list[Any] = []

    def addItem(self, item: Any) -> None:
        self.added.append(item)

    def removeItem(self, item: Any) -> None:
        self.removed.append(item)


class FakeSignal:
    def __init__(self) -> None:
        self.connected: list[Any] = []

    def connect(self, slot: Any) -> None:
        self.connected.append(slot)


class FakeLabel:
    def __init__(self) -> None:
        self.text = ""

    def setText(self, text: str) -> None:
        self.text = text


class FakeViewer:
    """Recording stand-in for every hook the graphics seam touches."""

    def __init__(self) -> None:
        self._view = FakeView()
        self._linear_caliper_line_item: Any = None
        self._linear_caliper_marker_item: Any = None
        self._active_caliper_label_item: Any = None
        self._persistent_linear_graphics: list[Any] = []
        self._persistent_caliper_label_items: list[Any] = []
        self._comparison_state = SimpleNamespace(kind="diameter", first_segment_done=False)
        self._vertical_caliper_labels: set[str] = set()
        self._show_caliper_inline_labels = True
        self._length_display_unit = "mm"
        self._current_caliper_label_value = "Dist1"
        self._linear_caliper_active = True
        self._linear_caliper_start: Any = None
        self._measurement_label = FakeLabel()
        self.frame_index: Any = 3
        self.measurements_for_frame: list[LinearMeasurement] = []
        self.measurement_result: Any = None
        self.calls: list[str] = []
        self.selected: list[Any] = []

    def _contour_frame_index(self) -> Any:
        return self.frame_index

    def _linear_measurements_for_frame(self, frame_index: int) -> list[LinearMeasurement]:
        self.calls.append(f"for_frame:{frame_index}")
        return self.measurements_for_frame

    def _caliper_pen(self, color: Any) -> Any:
        return pg.mkPen("white")

    def _select_caliper(self, key: Any) -> None:
        self.selected.append(key)

    def _linear_measurement_from_endpoints(self, start: Any, end: Any, label: str, *, spatial_only: Any = None) -> Any:
        if self.measurement_result is not None:
            return self.measurement_result
        return LinearMeasurement(label=label, pixel_length=10.0, millimeter_length=1.0, frame_index=self.frame_index)

    def _current_caliper_label(self) -> str:
        return self._current_caliper_label_value


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


# ── active graphics ──────────────────────────────────────────────────


def test_ensure_creates_line_and_marker_once(owner: FakeViewer) -> None:
    ensure_linear_caliper_graphics(owner)
    assert owner._linear_caliper_line_item is not None
    assert owner._linear_caliper_marker_item is not None
    assert len(owner._view.added) == 2
    ensure_linear_caliper_graphics(owner)
    assert len(owner._view.added) == 2


def test_clear_removes_active_items(owner: FakeViewer) -> None:
    ensure_linear_caliper_graphics(owner)
    line = owner._linear_caliper_line_item
    marker = owner._linear_caliper_marker_item
    label = pg.TextItem(color="white")
    owner._active_caliper_label_item = label
    clear_linear_caliper_graphics(owner)
    assert owner._view.removed == [line, marker, label]
    assert owner._linear_caliper_line_item is None
    assert owner._linear_caliper_marker_item is None
    assert owner._active_caliper_label_item is None


def test_clear_without_items_is_noop(owner: FakeViewer) -> None:
    clear_linear_caliper_graphics(owner)
    assert owner._view.removed == []


def test_preview_sets_line_and_marker_data(owner: FakeViewer) -> None:
    ensure_linear_caliper_graphics(owner)
    update_linear_caliper_preview(owner, (1.0, 2.0), (8.0, 6.0))
    line = owner._linear_caliper_line_item
    marker = owner._linear_caliper_marker_item
    assert list(line.xData) == [1.0, 8.0]
    assert list(line.yData) == [2.0, 6.0]
    mx, my = marker.getData()
    assert list(mx) == [1.0, 8.0]
    assert list(my) == [2.0, 6.0]


# ── inline labels ────────────────────────────────────────────────────


def test_label_preview_item_is_reused(owner: FakeViewer) -> None:
    ensure_linear_caliper_graphics(owner)
    update_caliper_label_graphics(owner, (1.0, 1.0), (5.0, 5.0), color="white", is_preview=True, label="Dist1")
    first = owner._active_caliper_label_item
    assert first is not None
    update_caliper_label_graphics(owner, (2.0, 2.0), (6.0, 6.0), color="white", is_preview=True, label="Dist1")
    assert owner._active_caliper_label_item is first
    assert len(owner._view.added) == 3  # line + marker + one label


def test_persistent_label_item_accumulates(owner: FakeViewer) -> None:
    update_caliper_label_graphics(owner, (1.0, 1.0), (5.0, 5.0), color="white", is_preview=False)
    update_caliper_label_graphics(owner, (2.0, 2.0), (6.0, 6.0), color="white", is_preview=False)
    assert len(owner._persistent_caliper_label_items) == 2
    assert len(owner._view.added) == 2


def test_label_text_and_rotation_from_layout(owner: FakeViewer) -> None:
    m = LinearMeasurement(label="Dist1", pixel_length=10.0, millimeter_length=2.5, frame_index=3)
    update_caliper_label_graphics(owner, (0.0, 0.0), (10.0, 0.0), color="white", is_preview=False, measurement=m)
    item = owner._persistent_caliper_label_items[0]
    assert item.toPlainText() != ""
    assert item.angle == pytest.approx(0.0, abs=1e-6)


def test_label_preview_uses_live_label(owner: FakeViewer) -> None:
    owner.measurement_result = LinearMeasurement(label="D1", pixel_length=5.0, millimeter_length=0.5, frame_index=3)
    update_linear_caliper_label_preview(owner, (1.0, 1.0), (6.0, 6.0))
    # comparison_state.kind == "diameter", first segment not done -> live label "D1"
    assert owner.measurement_result.label == "D1"
    assert owner._measurement_label.text == owner.measurement_result.display_text(length_unit="mm")


def test_label_preview_falls_back_to_current(owner: FakeViewer) -> None:
    owner._comparison_state = SimpleNamespace(kind=None, first_segment_done=False)
    update_linear_caliper_label_preview(owner, (1.0, 1.0), (6.0, 6.0))
    assert owner._current_caliper_label_value == "Dist1"
    assert owner._measurement_label.text != ""


# ── prompt from state ────────────────────────────────────────────────


def test_prompt_from_state_inactive_is_noop(owner: FakeViewer) -> None:
    owner._linear_caliper_active = False
    update_linear_caliper_label_preview_from_state(owner)
    assert owner._measurement_label.text == ""


def test_prompt_from_state_without_start_shows_click_start(owner: FakeViewer) -> None:
    owner._linear_caliper_start = None
    update_linear_caliper_label_preview_from_state(owner)
    assert owner._measurement_label.text == tr("viewer.linear_caliper_click_start", label="Dist1")


def test_prompt_from_state_with_start_previews(owner: FakeViewer) -> None:
    owner._linear_caliper_start = (2.0, 3.0)
    update_linear_caliper_label_preview_from_state(owner)
    assert owner._measurement_label.text != ""


# ── persistent render ────────────────────────────────────────────────


def test_render_persistent_creates_line_and_nodes(owner: FakeViewer) -> None:
    m = LinearMeasurement(
        label="Dist1",
        pixel_length=10.0,
        millimeter_length=1.0,
        frame_index=3,
        start=(1.0, 1.0),
        end=(9.0, 5.0),
    )
    owner.measurements_for_frame = [m]
    render_persistent_linear_calipers(owner)
    assert owner.calls == ["for_frame:3"]
    assert len(owner._persistent_linear_graphics) == 1
    line_item, start_node, end_node, key = owner._persistent_linear_graphics[0]
    assert key == ("Dist1", 3)
    assert list(line_item.xData) == [1.0, 9.0]
    assert start_node is not None and end_node is not None
    assert len(owner._persistent_caliper_label_items) == 1  # inline labels on


def test_render_persistent_without_inline_labels(owner: FakeViewer) -> None:
    owner._show_caliper_inline_labels = False
    m = LinearMeasurement(
        label="Dist1", pixel_length=10.0, millimeter_length=1.0, frame_index=3, start=(1.0, 1.0), end=(9.0, 5.0)
    )
    owner.measurements_for_frame = [m]
    render_persistent_linear_calipers(owner)
    assert owner._persistent_caliper_label_items == []


def test_render_persistent_clears_first(owner: FakeViewer) -> None:
    stale_line = pg.PlotDataItem()
    stale_node = pg.PlotDataItem()
    stale_label = pg.TextItem(color="white")
    owner._persistent_linear_graphics = [(stale_line, stale_node, stale_node, ("old", 1))]
    owner._persistent_caliper_label_items = [stale_label]
    render_persistent_linear_calipers(owner)
    assert stale_line in owner._view.removed
    assert stale_label in owner._view.removed
    assert owner._persistent_linear_graphics == []
    assert owner._persistent_caliper_label_items == []


def test_render_persistent_without_frame_is_clear_only(owner: FakeViewer) -> None:
    owner.frame_index = None
    render_persistent_linear_calipers(owner)
    assert owner.calls == []


def test_render_persistent_skips_pointless_measurements(owner: FakeViewer) -> None:
    m = LinearMeasurement(label="Dist1", pixel_length=10.0, millimeter_length=1.0, frame_index=3)
    owner.measurements_for_frame = [m]
    render_persistent_linear_calipers(owner)
    assert owner._persistent_linear_graphics == []


# ── create items ─────────────────────────────────────────────────────


def test_create_items_wires_click_to_select(owner: FakeViewer) -> None:
    line, start_node, end_node = create_linear_graphics_items(owner, (1.0, 1.0), (9.0, 5.0), ("Dist1", 3))
    assert list(line.xData) == [1.0, 9.0]
    assert len(owner._view.added) == 3
    # pyqtgraph emits sigClicked(item, ev); the historical lambda takes
    # (item, k) positionally and forwards the *event* to _select_caliper —
    # the key default only fires for single-arg emitters.  Kept verbatim.
    line.sigClicked.emit(line, None)
    assert owner.selected == [None]
    assert start_node is not None and end_node is not None


# ── persistent clear ─────────────────────────────────────────────────


def test_clear_persistent_removes_triples_and_labels(owner: FakeViewer) -> None:
    a, b, c = pg.PlotDataItem(), pg.PlotDataItem(), pg.PlotDataItem()
    label = pg.TextItem(color="white")
    owner._persistent_linear_graphics = [(a, b, c, ("Dist1", 3))]
    owner._persistent_caliper_label_items = [label]
    clear_persistent_linear_calipers(owner)
    assert owner._view.removed == [a, b, c, label]
    assert owner._persistent_linear_graphics == []
    assert owner._persistent_caliper_label_items == []
