"""Unit tests for the viewer history seam.

``history`` applies undo/redo entries to the contour list and the
``(label, frame)``-keyed linear measurement store, deletes contours
LIFO into the stack, and owns the small store accessors.  These tests
use a recording fake viewer with the real ``UndoEntry`` model, so the
restore index handling, the identity matching, the LIFO selection and
the syncing guard stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from echo_personal_tool.application.measurement_undo_redo import UndoEntry
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.viewer.history import (
    delete_contour_for_current_phase,
    emit_stored_linear_measurements,
    linear_measurement_key,
    measurements_for_frame,
    redo,
    undo,
)


class FakeSignal:
    def __init__(self) -> None:
        self.emitted: list[Any] = []

    def emit(self, *args: Any) -> None:
        self.emitted.append(args)


class FakeManager:
    """Scriptable stand-in for ``UndoRedoManager``."""

    def __init__(self) -> None:
        self.undo_result: Any = None
        self.redo_result: Any = None
        self.pushed: list[UndoEntry] = []

    def undo(self) -> Any:
        return self.undo_result

    def redo(self) -> Any:
        return self.redo_result

    def push(self, entry: UndoEntry) -> None:
        self.pushed.append(entry)


class FakeViewer:
    """Recording stand-in for every hook the module touches."""

    def __init__(self) -> None:
        self._current_state: Any = None
        self.contour_state: Any = SimpleState()
        self.contours_changed = FakeSignal()
        self.linear_measurements_changed = FakeSignal()
        self._stored_linear_measurements: dict[tuple[str, int], LinearMeasurement] = {}
        self._syncing_state = False
        self._undo_redo = FakeManager()
        self.calls: list[str] = []

    def contours(self) -> list[Contour]:
        return list(self.contour_state.stored)

    def _render_contours_for_current_frame(self) -> None:
        self.calls.append("render_contours")

    def _emit_stored_linear_measurements(self) -> None:
        self.calls.append("emit")

    def _render_persistent_linear_calipers(self) -> None:
        self.calls.append("render_calipers")

    def _refresh_frame_overlays(self) -> None:
        self.calls.append("overlays")


class SimpleState:
    def __init__(self) -> None:
        self.stored: list[Contour] = []


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


# ── store plumbing ───────────────────────────────────────────────────


def test_linear_measurement_key_variants() -> None:
    assert linear_measurement_key(
        LinearMeasurement(label="Dist1", pixel_length=1.0, millimeter_length=1.0, frame_index=4)
    ) == ("Dist1", 4)
    assert linear_measurement_key(LinearMeasurement(label="Dist2", pixel_length=1.0, millimeter_length=1.0)) == (
        "Dist2",
        -1,
    )


def test_measurements_for_frame_matches_exact_and_wildcards(owner: FakeViewer) -> None:
    m_frame = LinearMeasurement(label="A", pixel_length=1.0, millimeter_length=1.0, frame_index=2)
    m_wild = LinearMeasurement(label="B", pixel_length=1.0, millimeter_length=1.0)
    m_other = LinearMeasurement(label="C", pixel_length=1.0, millimeter_length=1.0, frame_index=9)
    owner._stored_linear_measurements = {("A", 2): m_frame, ("B", -1): m_wild, ("C", 9): m_other}
    result = measurements_for_frame(owner, 2)
    assert m_frame in result and m_wild in result and m_other not in result


def test_emit_stored_linear_measurements_emits_copy(owner: FakeViewer) -> None:
    m = LinearMeasurement(label="A", pixel_length=1.0, millimeter_length=1.0, frame_index=2)
    owner._stored_linear_measurements[("A", 2)] = m
    emit_stored_linear_measurements(owner)
    assert owner.linear_measurements_changed.emitted == [([m],)]


# ── delete_contour_for_current_phase ─────────────────────────────────


def test_delete_without_state_is_noop(owner: FakeViewer) -> None:
    assert delete_contour_for_current_phase(owner) is False
    assert owner.calls == []


def test_delete_picks_lifo_match_casefolded(owner: FakeViewer) -> None:
    owner._current_state = SimpleNamespace(current_frame_index=3)
    first = Contour(phase="ED", view="a4c", frame_index=3)
    second = Contour(phase="ES", view="A4C", frame_index=3)
    other_frame = Contour(phase="ED", view="A4C", frame_index=8)
    owner.contour_state.stored = [first, other_frame, second]
    assert delete_contour_for_current_phase(owner) is True
    assert owner.contour_state.stored == [first, other_frame]
    assert len(owner._undo_redo.pushed) == 1
    entry = owner._undo_redo.pushed[0]
    assert entry.kind == "contour"
    assert entry.payload == {"contour": second, "index": 2}
    assert owner.calls == ["render_contours"]
    assert owner.contours_changed.emitted == [([first, other_frame],)]


def test_delete_respects_view_filter(owner: FakeViewer) -> None:
    owner._current_state = SimpleNamespace(current_frame_index=3)
    owner.contour_state.stored = [Contour(phase="ED", view="A2C", frame_index=3)]
    assert delete_contour_for_current_phase(owner, view="A4C") is False
    assert len(owner.contour_state.stored) == 1
    assert delete_contour_for_current_phase(owner, view="a2c") is True
    assert owner.contour_state.stored == []


def test_delete_suppressed_signal_while_syncing(owner: FakeViewer) -> None:
    owner._current_state = SimpleNamespace(current_frame_index=3)
    owner.contour_state.stored = [Contour(phase="ED", view="A4C", frame_index=3)]
    owner._syncing_state = True
    assert delete_contour_for_current_phase(owner) is True
    assert owner.contours_changed.emitted == []
    assert owner.calls == ["render_contours"]


# ── undo ─────────────────────────────────────────────────────────────


def test_undo_empty_stack(owner: FakeViewer) -> None:
    assert undo(owner) is False
    assert owner.calls == []


def test_undo_restores_contour_at_index(owner: FakeViewer) -> None:
    restored = Contour(phase="ED", view="A4C", frame_index=3)
    owner._undo_redo.undo_result = UndoEntry(kind="contour", payload={"contour": restored, "index": 1})
    keep = Contour(phase="ES", view="A4C", frame_index=3)
    owner.contour_state.stored = [keep]
    assert undo(owner) is True
    assert owner.contour_state.stored == [keep, restored]
    assert owner.calls == ["render_contours"]
    assert owner.contours_changed.emitted == [([keep, restored],)]


def test_undo_appends_when_index_out_of_range(owner: FakeViewer) -> None:
    restored = Contour(phase="ED", view="A4C")
    owner._undo_redo.undo_result = UndoEntry(kind="contour", payload={"contour": restored, "index": 9})
    keep = Contour(phase="ES", view="A4C")
    owner.contour_state.stored = [keep]
    assert undo(owner) is True
    assert owner.contour_state.stored == [keep, restored]


def test_undo_restores_linear_measurement(owner: FakeViewer) -> None:
    m = LinearMeasurement(label="Dist1", pixel_length=10.0, millimeter_length=1.0, frame_index=2)
    owner._undo_redo.undo_result = UndoEntry(kind="linear_measurement", payload={"key": ("Dist1", 2), "measurement": m})
    assert undo(owner) is True
    assert owner._stored_linear_measurements == {("Dist1", 2): m}
    assert owner.calls == ["emit", "render_calipers", "overlays"]


def test_undo_suppressed_signal_while_syncing(owner: FakeViewer) -> None:
    owner._undo_redo.undo_result = UndoEntry(kind="contour", payload={"contour": Contour(phase="ED"), "index": None})
    owner._syncing_state = True
    assert undo(owner) is True
    assert owner.contours_changed.emitted == []


# ── redo ─────────────────────────────────────────────────────────────


def test_redo_empty_stack(owner: FakeViewer) -> None:
    assert redo(owner) is False
    assert owner.calls == []


def test_redo_deletes_first_identity_match(owner: FakeViewer) -> None:
    twin_a = Contour(phase="ED", view="A4C", frame_index=3, points=[(1.0, 1.0)])
    twin_b = Contour(phase="ED", view="A4C", frame_index=3, points=[(1.0, 1.0)])
    other = Contour(phase="ES", view="A4C", frame_index=3, points=[(2.0, 2.0)])
    owner.contour_state.stored = [other, twin_a, twin_b]
    owner._undo_redo.redo_result = UndoEntry(
        kind="contour", payload={"contour": Contour(phase="ED", view="A4C", frame_index=3, points=[(1.0, 1.0)])}
    )
    assert redo(owner) is True
    assert owner.contour_state.stored == [other, twin_b]
    assert owner.calls == ["render_contours"]


def test_redo_without_match_only_renders(owner: FakeViewer) -> None:
    owner._undo_redo.redo_result = UndoEntry(
        kind="contour", payload={"contour": Contour(phase="ED", view="A4C", frame_index=7, points=[(5.0, 5.0)])}
    )
    keep = Contour(phase="ED", view="A4C", frame_index=3, points=[(1.0, 1.0)])
    owner.contour_state.stored = [keep]
    assert redo(owner) is True
    assert owner.contour_state.stored == [keep]
    assert owner.calls == ["render_contours"]
    assert owner.contours_changed.emitted == [([keep],)]


def test_redo_pops_linear_measurement(owner: FakeViewer) -> None:
    m = LinearMeasurement(label="Dist1", pixel_length=10.0, millimeter_length=1.0, frame_index=2)
    owner._stored_linear_measurements[("Dist1", 2)] = m
    owner._undo_redo.redo_result = UndoEntry(kind="linear_measurement", payload={"key": ("Dist1", 2)})
    assert redo(owner) is True
    assert owner._stored_linear_measurements == {}
    assert owner.calls == ["emit", "render_calipers", "overlays"]
