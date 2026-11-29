"""Assembling the per-frame overlay text (extracted from ViewerWidget).

One rebuild produces every single-line banner the viewer paints over the
frame: the calibration prompt/success notice, one line per contour on the
current frame (planimeter areas, open-arc LV geometry with its finish
shortcut), the caliper measurements of that frame (ratios and planimeter
areas are excluded — the comparison lines below report them, and printing
each number twice would be wrong), the four comparison lines driven by the
active comparison kind and finally any caller-supplied extra lines.  The
overlay itself is cleared first: this is a full rebuild, not an append.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.contour_calibration import spacing_for_points
from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.calculations.lvef_simpson import format_contour_overlay
from echo_personal_tool.domain.calculations.planimeter import (
    GENERIC_AREA_CHAMBER,
    GENERIC_VOLUME_CHAMBER,
)
from echo_personal_tool.domain.models.linear_measurement import AREA_LABELS, PERCENT_LABELS
from echo_personal_tool.domain.services.planimeter_formatter import format_planimeter_overlay_line
from echo_personal_tool.keyboard_shortcuts import shortcut_label
from echo_personal_tool.presentation.viewer.frame_overlay import (
    CALIBRATION_PROMPT_OVERLAY_KEY,
    CALIBRATION_SUCCESS_OVERLAY_KEY,
)


def refresh_frame_overlays(v: Any, *, extra_lines: tuple[str, ...] = ()) -> None:
    """Rebuild every frame-overlay line from the current viewer state."""
    v.clear_frame_overlay()
    if v._needs_calibration_prompt():
        v.append_frame_overlay(tr(CALIBRATION_PROMPT_OVERLAY_KEY))
    elif v._auto_calibration_ok():
        v.append_frame_overlay(tr(CALIBRATION_SUCCESS_OVERLAY_KEY))
    frame_index = v._contour_frame_index()
    if frame_index is not None:
        for contour in v.contour_state.stored:
            if contour.frame_index != frame_index:
                continue
            chamber = contour.chamber.upper()
            if chamber in {GENERIC_AREA_CHAMBER, GENERIC_VOLUME_CHAMBER}:
                if v._comparison_state.kind in {"area", "ar_jet_area"}:
                    continue
                contour_spacing, contour_calibrated = spacing_for_points(v._current_state, contour.points)
                line = format_planimeter_overlay_line(
                    contour,
                    contour_spacing,
                    spacing_calibrated=contour_calibrated,
                )
                if line:
                    v.append_frame_overlay(line)
                continue
            if contour.is_open_arc:
                contour_spacing, contour_calibrated = spacing_for_points(v._current_state, contour.points)
                v.append_frame_overlay(
                    format_contour_overlay(
                        contour,
                        contour_spacing,
                        spacing_calibrated=contour_calibrated,
                        finish_key=shortcut_label("finish_tool"),
                    )
                )
        for measurement in v._linear_measurements_for_frame(frame_index):
            # Ratios and planimeter areas get their own comparison line
            # below; listing them as calipers would print each number twice.
            if measurement.label in PERCENT_LABELS or measurement.label in AREA_LABELS:
                continue
            v.append_frame_overlay(measurement.display_text())
    if v._comparison_state.kind in {"diameter", "ar_jet_diameter"} and v._comparison_state.first_segment_done:
        cmp_line = v._build_comparison_d_overlay()
        if cmp_line:
            v.append_frame_overlay(cmp_line)
    if v._comparison_state.kind in {"area", "ar_jet_area"} and v._comparison_state.first_contour_done:
        cmp_line = v._build_comparison_s_overlay()
        if cmp_line:
            v.append_frame_overlay(cmp_line)
    if v._comparison_state.kind == "stenosis_diameter" and v._comparison_state.first_segment_done:
        cmp_line = v._build_stenosis_diameter_overlay()
        if cmp_line:
            v.append_frame_overlay(cmp_line)
    if v._comparison_state.kind == "stenosis_area" and v._comparison_state.first_contour_done:
        cmp_line = v._build_stenosis_area_overlay()
        if cmp_line:
            v.append_frame_overlay(cmp_line)
    for line in extra_lines:
        v.append_frame_overlay(line)
