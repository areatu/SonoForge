"""Magnetic edge snap for contours (extracted from ViewerWidget).

The snap pulls contour nodes toward the ultrasound edges of the current
frame: freshly placed open arcs get a soft weighted snap with the annulus
endpoints pinned, dragged contours get the same along the drag weights
(grabbed node released according to the release strength), and closed
polygons snap through the closed-polygon variant.  Assistants' unassisted
traces are never moved — the operator drew them deliberately.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import numpy as np

from echo_personal_tool.domain.services.contour_edge_snap import (
    apply_soft_magnetic_snap,
    magnetic_edge_snap_config_for_source,
)


def apply_magnetic_snap_to_contour(
    v: Any,
    contour_index: int,
    weights: Sequence[float],
    *,
    grab_index: int | None = None,
) -> None:
    """Snap one stored contour toward the edge map using *weights*."""
    if not v._magnetic_snap_enabled:
        return
    if 0 <= contour_index < len(v.contour_state.visible) and v.contour_state.visible[contour_index].unassisted:
        return
    edge_map = v.get_edge_map()
    if edge_map is None:
        return
    if contour_index < 0 or contour_index >= len(v.contour_state.visible):
        return
    contour = v.contour_state.visible[contour_index]
    if contour.is_open_arc:
        snap_cfg = magnetic_edge_snap_config_for_source(contour.source, chamber=contour.chamber)
        pinned = v._pinned_indices_for_contour(contour)
        snapped = apply_soft_magnetic_snap(
            list(contour.points),
            weights,
            edge_map,
            strength=v._magnetic_snap_release_strength,
            max_radial_px=v._magnetic_snap_release_max_radial_px,
            weight_threshold=v._magnetic_snap_weight_threshold,
            config=snap_cfg,
            pinned_indices=pinned,
            grab_index=grab_index,
        )
        contour.points[:] = snapped
        v._snap_open_arc_endpoints(contour)
    else:
        from echo_personal_tool.domain.services.contour_edge_snap import snap_closed_polygon

        snapped = snap_closed_polygon(list(contour.points), edge_map)
        contour.points[:] = snapped


def snap_open_arc_endpoints(v: Any, contour: Any) -> None:
    """Keep an open arc's first/last points glued to the annulus chord.

    While a drag session moves an endpoint, the annulus landmark follows the
    dragged node instead (the chord stays attached to the operator's grab).
    """
    if not contour.is_open_arc or contour.mitral_annulus is None:
        return
    if len(contour.points) < 2:
        return

    last_index = len(contour.points) - 1
    if v._drag_session is not None:
        contour_index, _, _, grab_index, _ = v._drag_session
        if 0 <= contour_index < len(v.contour_state.visible) and v.contour_state.visible[contour_index] is contour:
            if grab_index == 0:
                septal = (float(contour.points[0][0]), float(contour.points[0][1]))
                lateral = contour.mitral_annulus[1]
                v.contour_state.visible[contour_index] = replace(contour, mitral_annulus=(septal, lateral))
                v._refresh_mitral_annulus_line(contour_index)
                return
            if grab_index == last_index:
                septal = contour.mitral_annulus[0]
                lateral = (
                    float(contour.points[last_index][0]),
                    float(contour.points[last_index][1]),
                )
                v.contour_state.visible[contour_index] = replace(contour, mitral_annulus=(septal, lateral))
                v._refresh_mitral_annulus_line(contour_index)
                return

    septal, lateral = contour.mitral_annulus
    contour.points[0] = septal
    contour.points[last_index] = lateral


def auto_snap_new_contour(v: Any, contour: Any) -> None:
    """Apply magnetic edge snap to a freshly placed contour."""
    if contour.unassisted or v._is_unassisted_freehand_trace():
        return
    if not v._magnetic_snap_enabled:
        return
    frame_index = v._contour_frame_index()
    instance_uid = v.current_instance_uid()
    for i, c in enumerate(v.contour_state.visible):
        if c.unassisted:
            continue
        if (c is contour or (c.frame_index == frame_index and c.chamber == contour.chamber)) and (
            instance_uid is None or c.sop_instance_uid is None or c.sop_instance_uid == instance_uid
        ):
            v._apply_magnetic_snap_to_contour(
                i,
                np.ones(len(contour.points)),
                grab_index=None,
            )
            v._refresh_rendered_contour_geometry(i)
            break
