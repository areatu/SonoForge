"""History application and measurement-store plumbing for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: applying an undo/redo entry to
the stores (the contour list or the ``(label, frame)``-keyed linear
measurement store) with the render/emit follow-through, the LIFO
contour deletion that feeds the stack, and the small store accessors
every workflow shares (the pure key, the per-frame view, the change
notification).

These are free functions over the viewer: the ``UndoRedoManager`` stays
on the widget (its lifetime is the tab's — S2-04, no PHI beyond tab
life), every step calls back into the viewer, so ``patch.object(viewer,
...)`` seams keep intercepting.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.measurement_undo_redo import UndoEntry
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement

# ── store plumbing ───────────────────────────────────────────────────


def linear_measurement_key(measurement: LinearMeasurement) -> tuple[str, int]:
    frame_key = measurement.frame_index if measurement.frame_index is not None else -1
    return measurement.label, frame_key


def measurements_for_frame(v: Any, frame_index: int) -> list[LinearMeasurement]:
    measurements: list[LinearMeasurement] = []
    for measurement in v._stored_linear_measurements.values():
        if measurement.frame_index is None or measurement.frame_index == frame_index:
            measurements.append(measurement)
    return measurements


def emit_stored_linear_measurements(v: Any) -> None:
    measurements = list(v._stored_linear_measurements.values())
    v.linear_measurements_changed.emit(measurements)


# ── contour deletion (feeds the stack) ───────────────────────────────


def delete_contour_for_current_phase(v: Any, view: str = "A4C") -> bool:
    """Remove the last contour for the current frame and view (one at a time).

    The deleted contour is pushed onto the undo/redo stack (S2-04) so it
    can be restored with :func:`undo`.
    """
    if v._current_state is None:
        return False
    frame_index = v._current_state.current_frame_index
    # Find the last matching contour (LIFO — most recently added)
    last_idx: int | None = None
    for idx in reversed(range(len(v.contour_state.stored))):
        c = v.contour_state.stored[idx]
        if c.view.casefold() == view.casefold() and c.frame_index == frame_index:
            last_idx = idx
            break
    if last_idx is None:
        return False
    deleted = v.contour_state.stored[last_idx]
    del v.contour_state.stored[last_idx]
    v._undo_redo.push(
        UndoEntry(
            kind="contour",
            payload={"contour": deleted, "index": last_idx},
        )
    )
    v._render_contours_for_current_frame()
    if not v._syncing_state:
        v.contours_changed.emit(v.contours())
    return True


# ── undo / redo application ──────────────────────────────────────────


def undo(v: Any) -> bool:
    """Undo the last measurement deletion.

    Restores the deleted contour or linear measurement.  Returns ``True``
    when an undo was performed, ``False`` when the stack is empty.
    """
    entry = v._undo_redo.undo()
    if entry is None:
        return False
    if entry.kind == "contour":
        contour = entry.payload["contour"]
        idx = entry.payload.get("index")
        if idx is not None and 0 <= idx <= len(v.contour_state.stored):
            v.contour_state.stored.insert(idx, contour)
        else:
            v.contour_state.stored.append(contour)
        v._render_contours_for_current_frame()
        if not v._syncing_state:
            v.contours_changed.emit(v.contours())
    elif entry.kind == "linear_measurement":
        key = entry.payload["key"]
        measurement = entry.payload["measurement"]
        v._stored_linear_measurements[key] = measurement
        v._emit_stored_linear_measurements()
        v._render_persistent_linear_calipers()
        v._refresh_frame_overlays()
    return True


def redo(v: Any) -> bool:
    """Re-apply the last undone measurement deletion.

    Deletes the contour or linear measurement again.  Returns ``True``
    when a redo was performed, ``False`` when the redo stack is empty.
    """
    entry = v._undo_redo.redo()
    if entry is None:
        return False
    if entry.kind == "contour":
        contour = entry.payload["contour"]
        # Remove the first matching contour (same identity by points/view/frame).
        for i, c in enumerate(v.contour_state.stored):
            if (
                c.points == contour.points
                and c.view == contour.view
                and c.frame_index == contour.frame_index
                and c.phase == contour.phase
            ):
                del v.contour_state.stored[i]
                break
        v._render_contours_for_current_frame()
        if not v._syncing_state:
            v.contours_changed.emit(v.contours())
    elif entry.kind == "linear_measurement":
        key = entry.payload["key"]
        v._stored_linear_measurements.pop(key, None)
        v._emit_stored_linear_measurements()
        v._render_persistent_linear_calipers()
        v._refresh_frame_overlays()
    return True
