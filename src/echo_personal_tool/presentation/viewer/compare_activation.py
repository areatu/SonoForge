"""Arming the two-step comparison and caliper tools (extracted from ViewerWidget).

The click-click diameter comparison and vessel stenosis-by-diameter tools
arm the linear caliper with a fresh :class:`_ComparisonState`; the area
comparison and stenosis-by-area tools start a generic area contour instead.
Each activator returns ``False`` without touching the viewer when there is
no frame (or, for vessel stenosis, no spatial calibration).  The generic
``DistN`` caliper keeps its serial on the widget and stays armed after each
measurement (repeat mode).

The widget keeps the public methods as thin delegates, so callers and
``patch.object`` points are unchanged; every call back into the viewer goes
through its facade (``start_generic_area_contour``, ``start_linear_caliper_for``).
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.viewer.compare_tools import start_hint
from echo_personal_tool.presentation.viewer.graphics_items import _ComparisonState


def _arm_comparison_state(v: Any, kind: str, hint: str) -> None:
    v._comparison_state = _ComparisonState(kind=kind, frame_index=v._contour_frame_index())
    v._measurement_label.setText(hint)


def _arm_linear_comparison(v: Any, kind: str, hint: str) -> bool:
    v._clear_calibration_caliper()
    v._clear_linear_caliper_graphics()
    v._linear_caliper_active = True
    v._linear_caliper_start = None
    _arm_comparison_state(v, kind, hint)
    return True


def _arm_area_comparison(v: Any, kind: str, hint: str) -> bool:
    v.cancel_active_tool()
    if not v.start_generic_area_contour():
        return False
    _arm_comparison_state(v, kind, hint)
    return True


def start_diameter_compare(v: Any, *, kind: str = "diameter") -> bool:
    """Arm the click-click diameter comparison (``kind`` picks the prompt)."""
    if v._current_frame is None:
        return False
    return _arm_linear_comparison(v, kind, tr(start_hint(kind)))


def start_area_compare(v: Any, *, kind: str = "area") -> bool:
    """Arm the area comparison through a generic area contour."""
    if v._current_frame is None:
        return False
    return _arm_area_comparison(v, kind, tr(start_hint(kind)))


def start_vessel_stenosis_diameter(v: Any) -> bool:
    """Arm stenosis by diameter; needs a frame and a spatial calibration."""
    if v._current_frame is None or not v._vessel_spatial_calibration_ready():
        return False
    return _arm_linear_comparison(v, "stenosis_diameter", tr("viewer.stenosis_d_click_start"))


def start_vessel_stenosis_area(v: Any) -> bool:
    """Arm stenosis by area; needs a frame and a spatial calibration."""
    if v._current_frame is None or not v._vessel_spatial_calibration_ready():
        return False
    return _arm_area_comparison(v, "stenosis_area", tr("viewer.stenosis_a_click_start"))


def activate_generic_dist_caliper(v: Any) -> str | None:
    """Start the click-click caliper with the next ``DistN`` label.

    Returns the label, or ``None`` when the caliper could not start.  Two
    clicks commit DistN, the next two DistN+1, and so on until the tool is
    switched off (button / L hotkey / Esc).
    """
    label = f"Dist{v._dist_serial}"
    if v.start_linear_caliper_for(label):
        v._caliper_repeat_mode = True
        v._dist_serial += 1
        return label
    return None
