"""Linear-measurement construction and commit for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: turning two picked endpoints
into a :class:`LinearMeasurement` and committing it into the
``(label, frame)``-keyed store.  The spacing resolution honours the
panel geometry (a line crossing a region boundary has no single
physical scale; a spectral zone never takes B-mode geometry), the
M-mode axes give vertical millimetres and horizontal time directly,
and the Doppler caliper wins unless spatial-only is forced.  The
commit is the scanner-like state machine: store, render/emit, then
either chain the next sequence segment, finish a multi-segment
sequence, re-arm in repeat mode with the next ``DistN`` label, or
disarm; a free generic caliper additionally offers the label picker.

These are free functions over the viewer: the store, the sequence
state and the serial counter stay on the widget, every step calls back
into the viewer, so ``patch.object(viewer, ...)`` seams keep
intercepting.
"""

from __future__ import annotations

import math
from typing import Any, cast

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.linear_measurement import (
    LinearMeasurement,
    pixel_to_mm_length,
)

_GENERIC_DIST_LABEL_PREFIX = "Dist"


def _is_generic_dist_label(label: str) -> bool:
    """True for the generic caliper (DistN), which adapts to the Doppler ROI."""
    return label.startswith(_GENERIC_DIST_LABEL_PREFIX)


def pixel_spacing_for_linear_label(
    v: Any,
    label: str,
    start: tuple[float, float],
    end: tuple[float, float],
) -> tuple[float, float] | None:
    if label in v._vertical_caliper_labels:
        return None
    state = v._current_state
    if state is not None and state.instance is not None and state.instance.calibrations:
        # A line crossing a region boundary has no single physical scale.
        bbox = (min(start[0], end[0]), min(start[1], end[1]), max(start[0], end[0]), max(start[1], end[1]))
        selected = state.calibration_for_geometry(bbox).context
        return cast("tuple[float, float] | None", selected.spacing if selected is not None else None)
    panels = v._resolve_frame_panels()
    mid_x = (start[0] + end[0]) / 2.0
    mid_y = (start[1] + end[1]) / 2.0
    # Never take B-mode geometry inside a spectral zone: that region carries
    # ms / cm·s⁻¹ axes, not millimetres per pixel.
    b_panel = panels.b_mode_panel_at(mid_x, mid_y) if panels is not None else None
    if b_panel is not None:
        row = b_panel.vertical_mm_per_pixel
        col = b_panel.horizontal_mm_per_pixel
        if row is not None and col is not None:
            return (row, col)
        if row is not None:
            return (row, row)
    if v._current_state is not None:
        return cast("tuple[float, float]", v._current_state.effective_pixel_spacing)
    return None


def linear_measurement_from_endpoints(
    v: Any,
    start: tuple[float, float],
    end: tuple[float, float],
    label: str,
    *,
    spatial_only: bool | None = None,
) -> LinearMeasurement:
    if not (v._vessel_measurement_mode if spatial_only is None else spatial_only):
        doppler_measurement = v.doppler.caliper_measurement(start, end, label)
        if doppler_measurement is not None:
            return cast(LinearMeasurement, doppler_measurement)
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    pixel_length = math.hypot(dx, dy)
    angle_degrees = math.degrees(math.atan2(dy, dx))
    millimeter_length: float | None = None
    time_ms: float | None = None
    if (
        label in v._vertical_caliper_labels
        and v.mmode.calibration_state is not None
        and v.mmode.calibration_state.vertical_mm_per_pixel is not None
    ):
        millimeter_length = abs(dy) * v.mmode.calibration_state.vertical_mm_per_pixel
    elif (
        label in v._horizontal_time_caliper_labels
        and v.mmode.calibration_state is not None
        and v.mmode.calibration_state.horizontal_ms_per_pixel is not None
    ):
        time_ms = abs(dx) * v.mmode.calibration_state.horizontal_ms_per_pixel
    else:
        pixel_spacing = pixel_spacing_for_linear_label(v, label, start, end)
        millimeter_length = (
            pixel_to_mm_length(pixel_length, angle_degrees, pixel_spacing) if pixel_spacing is not None else None
        )
    instance_uid = v.current_instance_uid() or ""
    return LinearMeasurement(
        label=label,
        pixel_length=pixel_length,
        millimeter_length=millimeter_length,
        frame_index=v._contour_frame_index(),
        start=start,
        end=end,
        sop_instance_uid=instance_uid,
        time_ms=time_ms,
        submillimeter=v._vessel_measurement_mode or v._tenth_mm_precision,
    )


def commit_linear_measurement_from_endpoints(v: Any, start: tuple[float, float], end: tuple[float, float]) -> None:
    measurement = linear_measurement_from_endpoints(
        v,
        start,
        end,
        v._current_caliper_label(),
    )
    committed_key = v._linear_measurement_key(measurement)
    was_free_caliper = (
        _is_generic_dist_label(measurement.label) and not v._caliper_sequence and v._caliper_sequence_size <= 1
    )
    v._stored_linear_measurements[committed_key] = measurement
    v._measurement_label.setText(measurement.display_text(length_unit=v._length_display_unit))
    v._emit_stored_linear_measurements()
    v._render_persistent_linear_calipers()
    v._refresh_frame_overlays()
    v._linear_caliper_start = None
    v._clear_linear_caliper_graphics()
    if v._caliper_sequence:
        next_label = v._caliper_sequence.pop(0)
        # Anatomical sequences chain the next segment to this end («МЖП» →
        # «КДР» → «ЗСЛЖ» is one continuous slice).  Independent dimensions are
        # whole lengths of an organ: their second segment is a fresh two-click
        # caliper, not a line starting inside the first one.
        chained = not v._caliper_unchained_sequence
        v._linear_caliper_start = end if chained else None
        v._set_caliper_label(next_label)
        v._linear_caliper_active = True
        if chained:
            v._update_linear_caliper_preview(end, end)
        v._measurement_label.setText(
            tr("viewer.linear_caliper_click_end" if chained else "viewer.linear_caliper_click_start", label=next_label)
        )
    elif v._caliper_sequence_size > 1:
        v._linear_caliper_active = False
        v._caliper_sequence_size = 0
        v._caliper_unchained_sequence = False
        if not v._syncing_state:
            v.linear_caliper_sequence_completed.emit()
    elif v._caliper_repeat_mode:
        # Scanner-like behavior: the caliper stays armed, so the next two
        # clicks start a fresh measurement with the next Dist label.
        next_label = f"Dist{v._dist_serial}"
        v._dist_serial += 1
        v._set_caliper_label(next_label)
        v._linear_caliper_active = True
        v._linear_caliper_start = None
        v._update_linear_caliper_label_preview_from_state()
    else:
        v._linear_caliper_active = False
    v._sync_persistent_loupe()
    refresh_cursor = getattr(v, "_apply_viewport_cursor", None)
    if refresh_cursor is not None:
        refresh_cursor()
    if was_free_caliper:
        v._open_label_picker_for_caliper(committed_key, measurement)


def add_linear_measurements(v: Any, measurements: Any) -> None:
    """Insert calipers measured outside the click-click flow (e.g. M-mode).

    The viewer is the authoritative list of a clip's calipers, so anything
    measured elsewhere has to enter through here: writing straight into the
    study session would make the next viewer report look like a deletion.
    """
    added = False
    for measurement in measurements:
        v._stored_linear_measurements[v._linear_measurement_key(measurement)] = measurement
        added = True
    if not added:
        return
    v._emit_stored_linear_measurements()
    v._render_persistent_linear_calipers()
    v._refresh_frame_overlays()
