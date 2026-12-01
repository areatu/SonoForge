"""Linear-caliper graphics and label rendering for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: everything the linear caliper
draws — the active preview line and its ``+`` marker, the persistent
per-frame caliper lines with their draggable end nodes, and the inline
caliper labels (positioned by the shared layout helper, preview item
reused, persistent items appended to the widget's list) — plus the
measurement-label prompt previews.  The pyqtgraph items stay on the
widget (the caliper node drag reaches into them); these are free
functions over the viewer, every step calls back into the viewer, so
``patch.object(viewer, ...)`` seams keep intercepting.
"""

from __future__ import annotations

from typing import Any

import pyqtgraph as pg
from PySide6.QtCore import Qt

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.linear_measurement import (
    LinearMeasurement,
    inline_caliper_text,
)
from echo_personal_tool.presentation import dark_theme
from echo_personal_tool.presentation.caliper_label_item import compute_caliper_label_layout
from echo_personal_tool.presentation.viewer.compare_tools import live_caliper_label
from echo_personal_tool.presentation.viewer.graphics_items import _CaliperNodeItem


def clear_linear_caliper_graphics(v: Any) -> None:
    if v._linear_caliper_line_item is not None:
        v._view.removeItem(v._linear_caliper_line_item)
        v._linear_caliper_line_item = None
    if v._linear_caliper_marker_item is not None:
        v._view.removeItem(v._linear_caliper_marker_item)
        v._linear_caliper_marker_item = None
    if v._active_caliper_label_item is not None:
        v._view.removeItem(v._active_caliper_label_item)
        v._active_caliper_label_item = None


def clear_persistent_linear_calipers(v: Any) -> None:
    for item in v._persistent_linear_graphics:
        v._view.removeItem(item[0])
        v._view.removeItem(item[1])
        v._view.removeItem(item[2])
    v._persistent_linear_graphics.clear()
    for item in v._persistent_caliper_label_items:
        v._view.removeItem(item)
    v._persistent_caliper_label_items.clear()


def render_persistent_linear_calipers(v: Any) -> None:
    clear_persistent_linear_calipers(v)
    frame_index = v._contour_frame_index()
    if frame_index is None:
        return
    for measurement in v._linear_measurements_for_frame(frame_index):
        if measurement.start is None or measurement.end is None:
            continue
        key = (measurement.label, measurement.frame_index if measurement.frame_index is not None else -1)
        line_item, start_node, end_node = create_linear_graphics_items(
            v,
            measurement.start,
            measurement.end,
            key,
        )
        if getattr(v, "_selected_caliper_key", None) == key:
            start_node.set_selected(True)
            end_node.set_selected(True)
        v._persistent_linear_graphics.append((line_item, start_node, end_node, key))
        if v._show_caliper_inline_labels:
            update_caliper_label_graphics(
                v,
                measurement.start,
                measurement.end,
                color=dark_theme.get_theme_tokens()["overlay.caliper.doppler"],
                is_preview=False,
                measurement=measurement,
            )


def create_linear_graphics_items(
    v: Any,
    start: tuple[float, float],
    end: tuple[float, float],
    caliper_key: tuple[str, int],
) -> tuple[pg.PlotDataItem, _CaliperNodeItem, _CaliperNodeItem]:
    pen = v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper.doppler"])
    line_item = pg.PlotDataItem(pen=pen)
    line_item.setZValue(24)
    line_item.setAcceptedMouseButtons(Qt.MouseButton.LeftButton)
    line_item.setAcceptHoverEvents(True)
    line_item.setData([start[0], end[0]], [start[1], end[1]])
    line_item.sigClicked.connect(lambda _, k=caliper_key: v._select_caliper(k))
    orig_line_press = line_item.mousePressEvent
    orig_curve_click = line_item.curve.mouseClickEvent

    def _guarded_line_press(ev: Any) -> None:
        can_edit = getattr(v, "_caliper_node_edit_allowed", None)
        if callable(can_edit) and not can_edit():
            ev.ignore()
            return
        orig_line_press(ev)

    def _guarded_curve_click(ev: Any) -> None:
        can_edit = getattr(v, "_caliper_node_edit_allowed", None)
        if callable(can_edit) and not can_edit():
            ev.ignore()
            return
        orig_curve_click(ev)

    line_item.mousePressEvent = _guarded_line_press
    line_item.curve.mouseClickEvent = _guarded_curve_click
    v._view.addItem(line_item)
    start_node = _CaliperNodeItem(
        v,
        caliper_key,
        0,
        start,
        pen,
    )
    start_node.setZValue(30)
    v._view.addItem(start_node)
    end_node = _CaliperNodeItem(
        v,
        caliper_key,
        1,
        end,
        pen,
    )
    end_node.setZValue(30)
    v._view.addItem(end_node)
    return line_item, start_node, end_node


def ensure_linear_caliper_graphics(v: Any) -> None:
    if v._linear_caliper_line_item is None:
        pen = v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper"])
        v._linear_caliper_line_item = pg.PlotDataItem(pen=pen)
        v._linear_caliper_line_item.setZValue(25)
        v._linear_caliper_line_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        v._linear_caliper_line_item.setAcceptHoverEvents(False)
        v._view.addItem(v._linear_caliper_line_item)
    if v._linear_caliper_marker_item is None:
        marker_pen = v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper"])
        v._linear_caliper_marker_item = pg.ScatterPlotItem(
            symbol="+",
            size=14,
            pen=marker_pen,
            brush=pg.mkBrush(0, 0, 0, 0),
        )
        v._linear_caliper_marker_item.setZValue(26)
        v._linear_caliper_marker_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        v._linear_caliper_marker_item.setAcceptHoverEvents(False)
        v._view.addItem(v._linear_caliper_marker_item)


def update_linear_caliper_preview(v: Any, start: tuple[float, float], end: tuple[float, float]) -> None:
    ensure_linear_caliper_graphics(v)
    assert v._linear_caliper_line_item is not None
    assert v._linear_caliper_marker_item is not None
    v._linear_caliper_line_item.setData(
        [start[0], end[0]],
        [start[1], end[1]],
    )
    v._linear_caliper_marker_item.setData(
        [start[0], end[0]],
        [start[1], end[1]],
    )
    state = v._comparison_state
    label = live_caliper_label(state.kind, state.first_segment_done)
    update_caliper_label_graphics(
        v, start, end, color=dark_theme.get_theme_tokens()["overlay.caliper"], is_preview=True, label=label
    )


def update_caliper_label_graphics(
    v: Any,
    start: tuple[float, float],
    end: tuple[float, float],
    *,
    color: str,
    is_preview: bool,
    label: str | None = None,
    measurement: LinearMeasurement | None = None,
) -> None:
    if measurement is None:
        measurement = v._linear_measurement_from_endpoints(start, end, label or v._current_caliper_label())
    text = inline_caliper_text(measurement, length_unit=v._length_display_unit)
    layout = compute_caliper_label_layout(
        start,
        end,
        vertical_labels=v._vertical_caliper_labels,
        label=measurement.label,
    )
    if is_preview:
        if v._active_caliper_label_item is None:
            v._active_caliper_label_item = pg.TextItem(color=color, anchor=(0.5, 0.5))
            v._active_caliper_label_item.setZValue(27)
            v._active_caliper_label_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            v._active_caliper_label_item.setAcceptHoverEvents(False)
            v._view.addItem(v._active_caliper_label_item)
        item = v._active_caliper_label_item
    else:
        item = pg.TextItem(color=color, anchor=(0.5, 0.5))
        item.setZValue(27)
        item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        item.setAcceptHoverEvents(False)
        v._view.addItem(item)
        v._persistent_caliper_label_items.append(item)
    item.setText(text)
    item.setPos(layout.anchor_x + layout.offset_x, layout.anchor_y + layout.offset_y)
    item.setRotation(layout.angle_deg)


def update_linear_caliper_label_preview(v: Any, start: tuple[float, float], end: tuple[float, float]) -> None:
    state = v._comparison_state
    label = live_caliper_label(state.kind, state.first_segment_done) or v._current_caliper_label()
    measurement = v._linear_measurement_from_endpoints(start, end, label)
    v._measurement_label.setText(measurement.display_text(length_unit=v._length_display_unit))


def update_linear_caliper_label_preview_from_state(v: Any) -> None:
    if not v._linear_caliper_active:
        return
    if v._linear_caliper_start is None:
        label = v._current_caliper_label()
        v._measurement_label.setText(tr("viewer.linear_caliper_click_start", label=label))
        return
    update_linear_caliper_label_preview(
        v,
        v._linear_caliper_start,
        v._linear_caliper_start,
    )
