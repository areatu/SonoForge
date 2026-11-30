"""The caliper line pen refresh (extracted from ViewerWidget).

Theme changes and calibration-state changes re-paint every caliper line:
the active linear caliper line and its marker use the base caliper color,
while the persistent measurements and the calibration line/marker use the
Doppler variant.  Missing optional items (no active caliper, no
calibration run) are skipped.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.presentation import dark_theme


def refresh_caliper_line_pens(v: Any) -> None:
    if v._linear_caliper_line_item is not None:
        v._linear_caliper_line_item.setPen(v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper"]))
    if v._linear_caliper_marker_item is not None:
        v._linear_caliper_marker_item.setPen(v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper"]))
    for item in v._persistent_linear_graphics:
        line_item, start_node, end_node = item[0], item[1], item[2]
        pen = v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper.doppler"])
        line_item.setPen(pen)
        start_node.setPen(pen)
        end_node.setPen(pen)
    if v._calibration_line_item is not None:
        v._calibration_line_item.setPen(v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper.doppler"]))
    if v._calibration_marker_item is not None:
        v._calibration_marker_item.setPen(v._caliper_pen(dark_theme.get_theme_tokens()["overlay.caliper.doppler"]))
