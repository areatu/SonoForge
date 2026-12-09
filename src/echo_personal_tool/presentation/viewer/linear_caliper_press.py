"""Linear-caliper press and lifecycle workflows for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: the two-click linear caliper
interaction — arm with a label, first click places the preview point,
second click constrains the endpoint to the M-mode axes (vertical
labels stay on the ROI's y-range, horizontal time labels on its
x-range) and commits via :mod:`viewer.linear_measure`; the press also
dismisses the label picker, routes the comparison kinds to
``_handle_diameter_compare_press`` and notifies the magnifier.  The
lifecycle paths (clear, label cycling) live here too.

Free functions over the viewer: the caliper state, the label owner and
the sequence stay on the widget, every step calls back into the viewer,
so the graphics_items press hook, the keyboard bindings and the
contract adapter keep working.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt

from echo_personal_tool.application.localization import tr


def begin_linear_caliper(v: Any, label: str) -> bool:
    if v._comparison_state.kind:
        v._comparison_state.reset()
    clear_armed = getattr(v, "clear_armed_next", None)
    if callable(clear_armed):
        clear_armed()
    set_hint = getattr(v, "set_hint", None)
    if callable(set_hint):
        set_hint("")
    v._clear_linear_caliper_graphics()
    v._clear_calibration_caliper()
    if v._current_frame is None:
        return False
    v._set_caliper_label(label)
    v._linear_caliper_active = True
    v._linear_caliper_start = None
    v._measurement_label.setText(tr("viewer.linear_caliper_click_start", label=label))
    v._sync_persistent_loupe()
    refresh_cursor = getattr(v, "_apply_viewport_cursor", None)
    if refresh_cursor is not None:
        refresh_cursor()
    return True


def cycle_caliper_label(v: Any) -> None:
    if v.label_picker_owner.cycle_visible_selection(emit_tab=False):
        return
    label = v.label_picker_owner.cycle_label()
    if not v._linear_caliper_active:
        v._measurement_label.setText(f"{label}: —")
        return
    v._linear_caliper_start = None
    v._clear_linear_caliper_graphics()
    v._measurement_label.setText(tr("viewer.linear_caliper_click_start", label=label))


def clear_linear_caliper(v: Any) -> None:
    if v._comparison_state.kind:
        v._comparison_state.reset()
    v._linear_caliper_active = False
    v._caliper_repeat_mode = False
    v._linear_caliper_start = None
    v._clear_linear_caliper_graphics()
    v._caliper_sequence = []
    v._caliper_sequence_size = 0
    v._caliper_unchained_sequence = False
    v.mmode.reset_session_vertical_labels()
    v._measurement_label.setText(f"{v._current_caliper_label()}: —")
    v._sync_persistent_loupe()
    refresh_cursor = getattr(v, "_apply_viewport_cursor", None)
    if refresh_cursor is not None:
        refresh_cursor()
    if not v._syncing_state:
        v._emit_stored_linear_measurements()


def handle_linear_caliper_mouse_press(v: Any, ev: Any) -> bool:
    if v.is_label_picker_visible():
        v.dismiss_label_picker()
    if not v._linear_caliper_active:
        return False
    if v._comparison_state.kind in {"diameter", "ar_jet_diameter"}:
        return bool(v._handle_diameter_compare_press(ev))
    if v._comparison_state.kind == "stenosis_diameter":
        return bool(v._handle_diameter_compare_press(ev, stenosis=True))
    if ev.button() != Qt.MouseButton.LeftButton:
        return False
    if v._calibration_active:
        return False
    # Point placed (click): the hold drops unless the persistent (second
    # point in a linear caliper) mode is armed — owned by the controller.
    v._magnifier_controller.notify_point_placed()

    click: tuple[float, float] | None = None
    if hasattr(ev, "scenePos"):
        point = v._view.mapSceneToView(ev.scenePos())
        if point is not None:
            click = (float(point.x()), float(point.y()))
    if click is None:
        click = v._map_view_event(ev)
    if click is None:
        return False

    if (
        v._current_caliper_label() in v._vertical_caliper_labels
        and v.mmode.calibration_state is not None
        and not v.mmode.calibration_state.roi.contains(click[0], click[1])
    ):
        v._measurement_label.setText(tr("viewer.tapse_click_in_mmode"))
        return True

    if v._linear_caliper_start is None:
        v._linear_caliper_start = click
        v._update_linear_caliper_preview(click, click)
        v._measurement_label.setText(tr("viewer.linear_caliper_click_end", label=v._current_caliper_label()))
        return True

    start = v._linear_caliper_start
    end = v._constrain_linear_endpoint(start, click)
    v._commit_linear_measurement_from_endpoints(start, end)
    return True


def constrain_linear_endpoint(
    v: Any,
    start: tuple[float, float],
    end: tuple[float, float],
    label: str | None = None,
) -> tuple[float, float]:
    effective_label = label or v._current_caliper_label()
    if effective_label in v._vertical_caliper_labels:
        end_y = end[1]
        if v.mmode.calibration_state is not None:
            roi = v.mmode.calibration_state.roi
            end_y = max(roi.y0, min(end_y, roi.y1))
        return (start[0], end_y)
    if effective_label in v._horizontal_time_caliper_labels:
        end_x = end[0]
        if v.mmode.calibration_state is not None:
            roi = v.mmode.calibration_state.roi
            end_x = max(roi.x0, min(end_x, roi.x1))
        return (end_x, start[1])
    return end
