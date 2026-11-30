"""The in-progress drawing preview and provisional planimeter text (extracted from ViewerWidget).

While a contour is being placed the widget paints the provisional geometry
on the active plot item: the freehand stroke as-is, landmark stages as
markers, arcs as a sampled spline through the placed points, polygons as
their raw outline.  For the generic planimeter chambers the provisional
area/volume is printed while the polygon is still open — the operator needs
the number *before* the contour is closed and can no longer be corrected
cheaply.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.contour_calibration import spacing_for_points
from echo_personal_tool.application.localization import tr_plural
from echo_personal_tool.domain.calculations.planimeter import (
    GENERIC_AREA_CHAMBER,
    GENERIC_VOLUME_CHAMBER,
)
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.services.contour_geometry import sample_spline
from echo_personal_tool.domain.services.mbs_lite_service import fit_contour_from_landmarks
from echo_personal_tool.domain.services.planimeter_formatter import planimeter_progress_text

#: A closed contour needs at least this many distinct points (mirror of
#: viewer.contour_finish.MIN_POINTS_TO_CLOSE, which owns the committed path).
MIN_POINTS_TO_CLOSE = 3


def preview_open_arc_points(
    v: Any,
    septal: tuple[float, float],
    lateral: tuple[float, float],
    apex: tuple[float, float],
) -> list[tuple[float, float]]:
    """The provisional open arc for the placed landmarks; empty when invalid."""
    try:
        contour = fit_contour_from_landmarks(
            septal=septal,
            lateral=lateral,
            apex=apex,
            phase=v.contour_state.active_phase or "ED",
            view=v.contour_state.active_view,
            chamber=v.contour_state.active_chamber,
        )
    except ValueError:
        return []
    return list(contour.points)


def update_active_contour_item(v: Any) -> None:
    """Redraw the in-progress geometry for the current drawing stage."""
    if v._active_contour_item is None:
        return
    markers: list[tuple[float, float]] = []
    spline_points: list[tuple[float, float]] = []
    if v.contour_state.stage == "ma_septal" and v.contour_state.active_mitral_septal is not None:
        markers = [v.contour_state.active_mitral_septal]
    elif v.contour_state.stage == "ma_lateral":
        if v.contour_state.active_mitral_septal is not None:
            markers = [v.contour_state.active_mitral_septal]
    elif v.contour_state.stage == "apex" and v.contour_state.active_mitral_annulus is not None:
        septal, lateral = v.contour_state.active_mitral_annulus
        markers = [septal, lateral]
        if v.contour_state.active_apex_landmark is not None:
            markers.append(v.contour_state.active_apex_landmark)
            spline_points = preview_open_arc_points(
                v,
                septal,
                lateral,
                v.contour_state.active_apex_landmark,
            )
    elif v.contour_state.stage == "arc" and v.contour_state.active_mitral_annulus is not None:
        septal, lateral = v.contour_state.active_mitral_annulus
        markers = [septal, *v.contour_state.active_arc_points, lateral]
        if len(markers) >= 2:
            spline_points = sample_spline(markers, num_samples=64) if len(markers) >= 3 else markers
    elif v.contour_state.stage == "polygon" and v.contour_state.active_arc_points:
        markers = list(v.contour_state.active_arc_points)
        spline_points = markers
    if spline_points:
        x_values = [point[0] for point in spline_points]
        y_values = [point[1] for point in spline_points]
        v._active_contour_item.setData(x_values, y_values)
    elif markers:
        x_values = [point[0] for point in markers]
        y_values = [point[1] for point in markers]
        v._active_contour_item.setData(x_values, y_values)
    else:
        v._active_contour_item.setData([], [])
    v._update_planimeter_progress_label()


def update_freehand_preview(v: Any) -> None:
    """Show the freehand stroke as drawn (no resampling while tracing)."""
    if v._active_contour_item is None or not v.contour_state.freehand_points:
        return
    xs = [p[0] for p in v.contour_state.freehand_points]
    ys = [p[1] for p in v.contour_state.freehand_points]
    v._active_contour_item.setData(xs, ys)


def update_planimeter_progress_label(v: Any) -> None:
    """Show the provisional area/volume while the polygon is still open."""
    if v.contour_state.stage != "polygon" or not v.contour_state.active_arc_points:
        return
    chamber = (v.contour_state.active_chamber or "").upper()
    if chamber not in {GENERIC_AREA_CHAMBER, GENERIC_VOLUME_CHAMBER}:
        return
    if len(v.contour_state.active_arc_points) < MIN_POINTS_TO_CLOSE:
        v._measurement_label.setText(tr_plural("viewer.area_points_needed", MIN_POINTS_TO_CLOSE))
        return
    spacing, calibrated = spacing_for_points(v._current_state, v.contour_state.active_arc_points)
    probe = Contour(
        phase=v.contour_state.active_phase or "GEN",
        view=v.contour_state.active_view,
        chamber=chamber,
        points=list(v.contour_state.active_arc_points),
        frame_index=v._contour_frame_index(),
    )
    text = planimeter_progress_text(probe, spacing, spacing_calibrated=calibrated)
    if text is not None:
        v._measurement_label.setText(text)
