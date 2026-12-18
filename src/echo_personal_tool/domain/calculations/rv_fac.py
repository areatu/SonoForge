"""Right ventricular fractional area change (FAC)."""

from __future__ import annotations

from math import isfinite

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.services.contour_geometry import polygon_area_mm2
from echo_personal_tool.domain.translation import tr


def rv_area_mm2(
    contour: Contour,
    pixel_spacing: tuple[float, float],
) -> float | None:
    """Closed RV cavity area from open-arc contour and TV annulus chord."""
    points = contour.closed_polygon_points()
    if len(points) < 3:
        return None
    area = polygon_area_mm2(points, pixel_spacing)
    return area if area > 0.0 else None


def format_rv_area_overlay_line(
    contour: Contour,
    pixel_spacing: tuple[float, float] | None,
    *,
    spacing_calibrated: bool = True,
) -> str:
    """Frame overlay for RV FAC contour: phase and area only."""
    phase = contour.phase.upper()
    if pixel_spacing is None:
        return tr("domain.rv_fac.no_area", phase=phase)
    area = rv_area_mm2(contour, pixel_spacing)
    if area is None:
        return tr("domain.rv_fac.no_area", phase=phase)
    unit = "mm²" if spacing_calibrated else "px²"
    return f"RV FAC {phase}: {area:.1f} {unit}"


def fac_percent(
    ed_area_mm2: float,
    es_area_mm2: float,
) -> float | None:
    """FAC = (ED area − ES area) / ED area × 100%."""
    if not (isfinite(ed_area_mm2) and isfinite(es_area_mm2) and 0.0 < es_area_mm2 <= ed_area_mm2):
        return None
    return (ed_area_mm2 - es_area_mm2) / ed_area_mm2 * 100.0


def from_rv_contours(
    contours: tuple[Contour, ...],
    pixel_spacing: tuple[float, float],
) -> float | None:
    """Require an unambiguous, operator-selected A4C ED/ES pair in one clip.

    Frame identity guards against cross-clip and same-frame pairing, but is
    not a cardiac-cycle identifier: the operator still selects the phases of
    the same beat. Do not guess a pair if several candidates remain.
    """
    by_clip: dict[str, dict[str, list[tuple[int, float]]]] = {}
    for contour in contours:
        phase = contour.phase.upper()
        if (
            contour.chamber.upper() != "RV"
            or contour.view.upper() != "A4C"
            or contour.review_pending
            or phase not in {"ED", "ES"}
            or not contour.sop_instance_uid
            or contour.frame_index is None
        ):
            continue
        area = rv_area_mm2(contour, pixel_spacing)
        if area is not None and isfinite(area):
            by_clip.setdefault(contour.sop_instance_uid, {}).setdefault(phase, []).append((contour.frame_index, area))
    pairs = [phases for phases in by_clip.values() if "ED" in phases and "ES" in phases]
    if len(pairs) != 1 or len(pairs[0]["ED"]) != 1 or len(pairs[0]["ES"]) != 1:
        return None
    (ed_frame, ed_area), (es_frame, es_area) = pairs[0]["ED"][0], pairs[0]["ES"][0]
    return fac_percent(ed_area, es_area) if ed_frame != es_frame else None
