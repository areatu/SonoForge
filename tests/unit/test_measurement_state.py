"""Unit tests for the per-viewer measurement and undo state bootstrap (seam 65).

``presentation.viewer.measurement_state`` initializes (and resets) the
persistent measurement slots outside the long constructor: the stored
linear measurements keyed by ``(label, frame)``, the persistent graphics
pairs and label items, the caliper sequence bookkeeping, the undo/redo
manager and the active caliper-node drag slots.
"""

from __future__ import annotations

import pytest

from echo_personal_tool.application.measurement_undo_redo import UndoRedoManager
from echo_personal_tool.presentation.viewer import measurement_state

pytestmark = pytest.mark.gui


def test_initializing_the_measurement_state_starts_with_empty_slots() -> None:
    v = _viewer()
    assert v._stored_linear_measurements == {}
    assert v._persistent_linear_graphics == []
    assert v._active_caliper_label_item is None
    assert v._persistent_caliper_label_items == []
    assert v._caliper_sequence == []


def test_initializing_the_measurement_state_resets_the_sequence_bookkeeping() -> None:
    v = _viewer()
    assert v._caliper_sequence_size == 0
    assert v._last_caliper_sequence_labels == ()


def test_initializing_the_measurement_state_builds_an_undo_redo_manager() -> None:
    v = _viewer()
    assert isinstance(v._undo_redo, UndoRedoManager)


def test_initializing_the_measurement_state_clears_the_caliper_drag_slots() -> None:
    v = _viewer()
    assert v._caliper_drag_active is False
    assert v._caliper_drag_key is None
    assert v._caliper_drag_node is None
    assert v._caliper_drag_original is None
    assert v._caliper_drag_persistent_items is None
    assert v._selected_caliper_key is None


def test_reinitializing_the_measurement_state_resets_dirty_slots() -> None:
    v = _viewer()
    v._stored_linear_measurements[("LV", 3)] = object()
    v._caliper_sequence.append("LV")
    v._caliper_sequence_size = 3
    v._caliper_drag_active = True
    v._selected_caliper_key = ("LV", 3)

    measurement_state.initialize_measurement_state(v)

    assert v._stored_linear_measurements == {}
    assert v._caliper_sequence == []
    assert v._caliper_sequence_size == 0
    assert v._caliper_drag_active is False
    assert v._selected_caliper_key is None


def _viewer() -> object:
    class Viewer:
        pass

    v = Viewer()
    measurement_state.initialize_measurement_state(v)
    return v
