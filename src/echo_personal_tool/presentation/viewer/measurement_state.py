"""Per-viewer measurement and undo state bootstrap (extracted from ViewerWidget).

The measurement/undo state lives outside the long constructor: stored
persistent linear measurements keyed by ``(label, frame)``, the graphics
pairs and label items backing them, the running caliper sequence, the
undo/redo manager and the active caliper-node drag slots.  Re-running it
resets every slot, so a disposed or re-armed viewer starts clean.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.measurement_undo_redo import UndoRedoManager


def initialize_measurement_state(v: Any) -> None:
    """Initialize per-viewer measurement and undo state outside the long constructor."""
    v._stored_linear_measurements = {}
    v._persistent_linear_graphics = []
    v._active_caliper_label_item = None
    v._persistent_caliper_label_items = []
    v._caliper_sequence = []
    v._caliper_sequence_size = 0
    #: Anatomical sequences chain the next segment to the previous end;
    #: independent ones (organ-volume dimensions) start at the first click.
    v._caliper_unchained_sequence = False
    # Labels of the last started sequence.  The completion signal carries
    # no payload, and the window has to know whether the finished chain
    # was the LV diastole or the general organ-volume triplet.
    v._last_caliper_sequence_labels = ()
    v._undo_redo = UndoRedoManager()
    v._caliper_drag_active = False
    v._caliper_drag_key = None
    v._caliper_drag_node = None
    v._caliper_drag_original = None
    v._caliper_drag_persistent_items = None
    v._selected_caliper_key = None
