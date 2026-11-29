"""Caliper node drag and selection for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: grabbing one endpoint of a
stored persistent caliper and moving it.  The endpoint is re-constrained
to the M-mode axes, re-measured through the viewer's construction path
(Doppler excluded via ``spatial_only``), written back into the store
keyed by ``(label, frame)``, and the comparison recalculation and the
results overlay follow.  Finishing restores the original on cancel;
selection highlights the persistent nodes; deletion pushes the
measurement onto the undo/redo stack.

The drag state (``_caliper_drag_*``), the selected key and the
``UndoRedoManager`` stay on the widget; these are free functions over
the viewer, so the graphics_items hooks, the keyboard bindings and the
contract adapter keep calling the widget delegates.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from PySide6.QtCore import Qt

from echo_personal_tool.application.measurement_undo_redo import UndoEntry
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation import dark_theme
from echo_personal_tool.presentation.viewer.compare_recalc import (
    recalculate_percent_d,
    recalculate_stenosis_diameter,
)
from echo_personal_tool.presentation.viewer_measurement_helpers import derived_volume_lines


def caliper_node_edit_allowed(v: Any) -> bool:
    """Endpoint nodes are draggable only while an armed caliper is idle.

    A pending placement click (first/second endpoint, diameter or
    stenosis comparison) must keep winning over node dragging,
    otherwise clicking an existing endpoint would start a new segment
    instead of moving the node.
    """
    if not v._linear_caliper_active:
        return True
    if v._linear_caliper_start is not None:
        return False
    state = v._comparison_state
    if state.kind in ("diameter", "stenosis_diameter") and state.segment2_end is None:
        return False
    return True


def begin_caliper_node_drag(
    v: Any,
    caliper_key: tuple[str, int],
    endpoint_index: int,
    x: float,
    y: float,
) -> None:
    if not caliper_node_edit_allowed(v):
        return
    measurement = v._stored_linear_measurements.get(caliper_key)
    if measurement is None:
        return
    v._caliper_drag_active = True
    v._caliper_drag_key = caliper_key
    v._caliper_drag_node = endpoint_index
    v._caliper_drag_original = measurement
    v._caliper_drag_persistent_items = None
    for item in v._persistent_linear_graphics:
        if len(item) >= 4 and item[3] == caliper_key:
            v._caliper_drag_persistent_items = item
            line_item, start_node, end_node, _ = item
            line_item.setPen(v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper"]))
            start_node.setPen(v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper"]))
            end_node.setPen(v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper"]))
            break


def apply_caliper_node_drag(v: Any, x: float, y: float) -> None:
    if not v._caliper_drag_active or v._caliper_drag_key is None:
        return
    measurement = v._stored_linear_measurements.get(v._caliper_drag_key)
    if measurement is None:
        return
    if v._caliper_drag_node == 0:
        new_end = measurement.end
        new_start = v._constrain_linear_endpoint(
            new_end,
            (x, y),
            label=measurement.label,
        )
    else:
        new_start = measurement.start
        new_end = v._constrain_linear_endpoint(
            measurement.start,
            (x, y),
            label=measurement.label,
        )
    updated = v._linear_measurement_from_endpoints(
        new_start,
        new_end,
        measurement.label,
        spatial_only=not measurement.doppler,
    )
    updated = replace(updated, submillimeter=measurement.submillimeter)
    v._stored_linear_measurements[v._caliper_drag_key] = updated
    if v._caliper_drag_persistent_items is not None:
        line_item, start_node, end_node, _ = v._caliper_drag_persistent_items
        line_item.setData(
            [new_start[0], new_end[0]],
            [new_start[1], new_end[1]],
        )
        start_node.setData([new_start[0]], [new_start[1]])
        end_node.setData([new_end[0]], [new_end[1]])
    v._update_caliper_label_graphics(
        new_start,
        new_end,
        color=dark_theme.get_theme_tokens()["overlay.caliper"],
        is_preview=True,
        measurement=updated,
    )
    v._measurement_label.setText(updated.display_text(length_unit=v._length_display_unit))
    recalculate_percent_d(v._comparison_state.kind, v._stored_linear_measurements)
    recalculate_stenosis_diameter(v._comparison_state.kind, v._stored_linear_measurements)
    update_results_overlay_for_caliper_drag(v, updated)


def finish_caliper_node_drag(v: Any, *, cancel: bool = False) -> None:
    if not v._caliper_drag_active:
        return
    if cancel and v._caliper_drag_original is not None and v._caliper_drag_key is not None:
        v._stored_linear_measurements[v._caliper_drag_key] = v._caliper_drag_original
    if v._caliper_drag_persistent_items is not None:
        line_item, start_node, end_node, _ = v._caliper_drag_persistent_items
        line_item.show()
        start_node.show()
        end_node.show()
    v._caliper_drag_active = False
    v._caliper_drag_key = None
    v._caliper_drag_node = None
    v._caliper_drag_original = None
    v._caliper_drag_persistent_items = None
    v._clear_linear_caliper_graphics()
    v._emit_stored_linear_measurements()
    v._render_persistent_linear_calipers()
    v._refresh_frame_overlays()


def update_results_overlay_for_caliper_drag(v: Any, measurement: LinearMeasurement) -> None:
    if v._results_overlay_label is None:
        return
    # Deduplicate by label — keep the most recent measurement per label.
    deduped: dict[str, LinearMeasurement] = {}
    for m in v._stored_linear_measurements.values():
        deduped[m.label] = m
    lines: list[str] = []
    for m in deduped.values():
        lines.append(m.display_text(length_unit=v._length_display_unit))
    lines.extend(derived_volume_lines(deduped))
    html = "<br>".join(lines)
    v._results_overlay_label.setText(html)
    v._results_overlay_label.adjustSize()
    v._results_overlay_label.show()
    v._results_overlay_label.raise_()


def handle_caliper_drag_release(v: Any, ev: Any) -> bool:
    if not v._caliper_drag_active:
        return False
    if ev.button() == Qt.MouseButton.LeftButton:
        finish_caliper_node_drag(v)
        return True
    return False


def select_caliper(v: Any, caliper_key: tuple[str, int] | None) -> None:
    old_key = v._selected_caliper_key
    if old_key == caliper_key:
        return
    v._selected_caliper_key = caliper_key
    for item in v._persistent_linear_graphics:
        if len(item) >= 4:
            is_selected = item[3] == caliper_key
            item[1].set_selected(is_selected)
            item[2].set_selected(is_selected)


def delete_selected_caliper(v: Any) -> bool:
    if v._selected_caliper_key is None:
        return False
    key = v._selected_caliper_key
    deleted = v._stored_linear_measurements.pop(key, None)
    v._selected_caliper_key = None
    if deleted is not None:
        v._undo_redo.push(
            UndoEntry(
                kind="linear_measurement",
                payload={"key": key, "measurement": deleted},
            )
        )
    v._emit_stored_linear_measurements()
    v._render_persistent_linear_calipers()
    v._refresh_frame_overlays()
    return True
