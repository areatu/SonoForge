"""Starting a contour draw (extracted from ViewerWidget).

Arming a contour tool resets the drawing state, arms the matching stage
(freehand trace / mitral-annulus landmarks / closed polygon), creates the
in-progress plot item and shows the tool's prompt.  The thin ``start_*``
wrappers pick the mode kind, pen and chamber and, for the generic
planimeter chambers, arm freehand recording when the area tool says so.
"""

from __future__ import annotations

from typing import Any, Literal

import pyqtgraph as pg

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.calculations.planimeter import (
    GENERIC_AREA_CHAMBER,
    GENERIC_VOLUME_CHAMBER,
)
from echo_personal_tool.keyboard_shortcuts import shortcut_label

#: Prompt keys of the freehand trace per chamber (fallback: atria).
TRACE_PROMPT_KEYS = {
    "LV": "viewer.lv_trace_prompt",
    "LA": "viewer.la_trace_prompt",
    "RA": "viewer.ra_trace_prompt",
    "RV": "viewer.rv_trace_prompt",
}


def start_trace_contour(
    v: Any,
    *,
    phase: str | None = None,
    view: str = "A4C",
    chamber: str = "LV",
) -> bool:
    """Freehand manual contour: line-only stroke, release pauses, Enter finishes."""
    if v._current_frame is None:
        return False
    if v._active_contour_item is not None:
        return False

    v.cancel_active_tool()
    v.contour_state.active_view = view
    v.contour_state.active_phase = phase or v._resolve_contour_phase()
    v.contour_state.active_chamber = chamber
    v.contour_state.mode_active = True
    v.contour_state.reset_clicks()
    v.contour_state.mode_kind = "manual"
    v.contour_state.stage = "trace"
    v.contour_state.active_mitral_septal = None
    v.contour_state.active_mitral_annulus = None
    v.contour_state.active_apex_landmark = None
    v.contour_state.active_arc_points = []
    v.contour_state.freehand_points = []
    v.contour_state.freehand_recording = True
    v.contour_state.freehand_open_arc = True
    pen = v._contour_pen_manual
    # No per-sample marker: a continuous stroke reads as one line while
    # tracing; only the finished, decimated nodes become draggable handles.
    v._active_contour_item = pg.PlotDataItem(pen=pen)
    v._active_contour_item.setZValue(20)
    v._view.addItem(v._active_contour_item)
    v._clear_contour_hover()
    v._set_contour_nodes_pickable(False)
    prompt_key = TRACE_PROMPT_KEYS.get(chamber.upper(), "viewer.atrial_trace_prompt")
    v._measurement_label.setText(tr(prompt_key, finish_key=shortcut_label("finish_tool")))
    return True


def start_contour_drawing(
    v: Any,
    *,
    mode_kind: Literal["manual", "model", "closed"],
    pen: Any,
    phase: str | None = None,
    view: str = "A4C",
    chamber: str = "LV",
) -> bool:
    """Arm a landmark/polygon draw: state reset, stage, plot item, no prompt."""
    if v._current_frame is None:
        return False
    if v._active_contour_item is not None:
        return False

    v.cancel_active_tool()
    v.contour_state.active_view = view
    v.contour_state.active_phase = phase or v._resolve_contour_phase()
    v.contour_state.active_chamber = chamber
    v.contour_state.mode_active = True
    v.contour_state.reset_clicks()
    v.contour_state.mode_kind = mode_kind
    v.contour_state.freehand_open_arc = False
    v.contour_state.stage = "polygon" if mode_kind == "closed" else "ma_septal"
    v.contour_state.active_mitral_septal = None
    v.contour_state.active_mitral_annulus = None
    v.contour_state.active_apex_landmark = None
    v.contour_state.active_arc_points = []
    active_pen = v._contour_pen_manual
    v._active_contour_item = pg.PlotDataItem(
        pen=active_pen,
        symbol="o",
        symbolSize=6,
        symbolBrush=active_pen.color(),
    )
    v._active_contour_item.setZValue(20)
    v._view.addItem(v._active_contour_item)
    v._clear_contour_hover()
    v._set_contour_nodes_pickable(False)
    return True


def start_model_contour(
    v: Any,
    *,
    phase: str | None = None,
    view: str = "A4C",
    chamber: str = "LV",
) -> bool:
    """Start the model-reconstruction draw (manual pen, landmark stage)."""
    return start_contour_drawing(
        v,
        mode_kind="model",
        pen=v._contour_pen_model,
        phase=phase,
        view=view,
        chamber=chamber,
    )


def start_closed_contour(
    v: Any,
    *,
    chamber: str = "LA",
    phase: str | None = None,
    view: str = "A4C",
) -> bool:
    """Start a closed polygon draw (manual pen, polygon stage)."""
    return start_contour_drawing(
        v,
        mode_kind="closed",
        pen=v._contour_pen_manual,
        phase=phase,
        view=view,
        chamber=chamber,
    )


def start_generic_area_contour(v: Any) -> bool:
    """Closed polygon planimeter (Площадь1, Площадь2, …)."""
    if not start_contour_drawing(
        v,
        mode_kind="closed",
        pen=v._contour_pen_manual,
        phase="GEN",
        view="A4C",
        chamber=GENERIC_AREA_CHAMBER,
    ):
        return False
    if v.contour_state.area_tool_mode == "freehand":
        v.contour_state.freehand_recording = True
        v.contour_state.freehand_points = []
        v._measurement_label.setText(tr("viewer.area_freehand_prompt"))
    else:
        v._measurement_label.setText(tr("viewer.area_contour_prompt"))
    return True


def start_generic_volume_contour(v: Any) -> bool:
    """Closed polygon → Simpson volume (Объем1, Объем2, …)."""
    if not start_contour_drawing(
        v,
        mode_kind="closed",
        pen=v._contour_pen_manual,
        phase="GEN",
        view="A4C",
        chamber=GENERIC_VOLUME_CHAMBER,
    ):
        return False
    if v.contour_state.area_tool_mode == "freehand":
        v.contour_state.freehand_recording = True
        v.contour_state.freehand_points = []
        v._measurement_label.setText(tr("viewer.volume_freehand_prompt"))
    else:
        v._measurement_label.setText(tr("viewer.volume_contour_prompt"))
    return True


def start_contour(
    v: Any,
    *,
    phase: str | None = None,
    view: str = "A4C",
    chamber: str = "LV",
    force_landmarks: bool = False,
) -> bool:
    """Start a manual draw: freehand trace when enabled, landmarks otherwise."""
    if not force_landmarks and v._trace_enabled_for(chamber):
        return start_trace_contour(v, phase=phase, view=view, chamber=chamber)
    return start_contour_drawing(
        v,
        mode_kind="manual",
        pen=v._contour_pen_manual,
        phase=phase,
        view=view,
        chamber=chamber,
    )


def start_atrial_area_length_contour(
    v: Any,
    *,
    chamber: str,
    view: str = "A4C",
    phase: str = "ES",
) -> bool:
    """Closed polygon for an atrial area, then the length caliper prompt."""
    if not start_contour_drawing(
        v,
        mode_kind="closed",
        pen=v._contour_pen_manual,
        phase=phase,
        view=view,
        chamber=chamber,
    ):
        return False
    length_label = "LAL" if chamber.upper() == "LA" else "RA"
    v.append_frame_overlay(f"{chamber} area-length {view}: closed contour, then {length_label} caliper")
    return True
