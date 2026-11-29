"""Recomputation of the derived comparison measurements.

Seam of the ViewerWidget decomposition: after the user drags a caliper
node or corrects a planimeter contour, the derived entries in the
measurement store (``%D``, ``%S`` and the paired ``D1/D2`` / ``S1/S2``
widths) are recomputed from what is actually stored — the cached areas
on the comparison state go stale the moment a node moves.

The functions here are pure bookkeeping over the measurement store and
the stored contours: they mutate ``stored`` in place and return the
recomputed areas (for the caller to refresh its own state).  The ratio
directions and labels come from :mod:`viewer.compare_tools`, the scale
from :func:`~echo_personal_tool.application.contour_calibration.spacing_for_points`.
"""

from __future__ import annotations

from collections.abc import Iterable

from echo_personal_tool.application.contour_calibration import spacing_for_points
from echo_personal_tool.domain.calculations.planimeter import (
    GENERIC_AREA_CHAMBER,
    GENERIC_VOLUME_CHAMBER,
    closed_polygon_area_cm2,
)
from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.presentation.viewer.compare_tools import (
    compare_labels,
    percent_d,
    percent_s,
    stored_widths,
)

#: A stored measurement entry is keyed by ``(label, frame_index)`` with
#: ``-1`` standing in for «no frame».
_PCT_KEY_FRAMES = -1

#: Chambers whose stored polygons take part in the area-pair comparison.
_PAIR_CHAMBERS = {GENERIC_AREA_CHAMBER, GENERIC_VOLUME_CHAMBER}


def stenosis_diameter_pct(d1: float | None, d2: float | None) -> float | None:
    """Percent diameter stenosis; ``None`` until both diameters exist."""
    if d1 is None or d2 is None:
        return None
    bigger = max(d1, d2)
    if bigger == 0:
        return None
    return (1.0 - min(d1, d2) / bigger) * 100.0


def stenosis_area_pct(s_total: float | None, s_lumen: float | None) -> float | None:
    """Percent area stenosis; ``None`` until both areas exist."""
    if s_total is None or s_lumen is None:
        return None
    if s_total <= 0:
        return None
    return (s_total - s_lumen) / s_total * 100.0


def recalculate_percent_d(kind: str, stored: dict[tuple[str, int], LinearMeasurement]) -> None:
    """Refresh the ``%D`` entry from the stored ``D1``/``D2`` widths."""
    if kind not in {"diameter", "ar_jet_diameter"}:
        return
    first_label, second_label, pct_label = compare_labels(kind)
    d1_mm, d2_mm, frame, instance_uid = stored_widths(stored, first_label, second_label)
    pct_d = percent_d(kind, d1_mm, d2_mm)
    pct_key = (pct_label, frame if frame is not None else _PCT_KEY_FRAMES)
    if pct_d is not None:
        stored[pct_key] = LinearMeasurement(
            label=pct_label,
            pixel_length=0.0,
            millimeter_length=pct_d,
            frame_index=frame,
            sop_instance_uid=instance_uid,
        )
    elif pct_key in stored:
        del stored[pct_key]


def recalculate_stenosis_diameter(kind: str, stored: dict[tuple[str, int], LinearMeasurement]) -> None:
    """Refresh the ``%D`` stenosis entry from the stored ``D1``/``D2`` widths."""
    if kind != "stenosis_diameter":
        return
    d1_mm: float | None = None
    d2_mm: float | None = None
    frame: int | None = None
    instance_uid = ""
    for key, measurement in stored.items():
        if isinstance(key, tuple) and key[0] in ("D1", "D2"):
            if measurement.label == "D1":
                d1_mm = measurement.millimeter_length
                frame = measurement.frame_index
                instance_uid = measurement.sop_instance_uid
            elif measurement.label == "D2":
                d2_mm = measurement.millimeter_length
                frame = measurement.frame_index
                instance_uid = measurement.sop_instance_uid
    stenosis = stenosis_diameter_pct(d1_mm, d2_mm)
    pct_key = ("%D", frame if frame is not None else _PCT_KEY_FRAMES)
    if stenosis is not None:
        stored[pct_key] = LinearMeasurement(
            label="%D",
            pixel_length=0.0,
            millimeter_length=stenosis,
            frame_index=frame,
            sop_instance_uid=instance_uid,
        )
    elif pct_key in stored:
        del stored[pct_key]


def recalculate_area_pair(
    kind: str,
    stored: dict[tuple[str, int], LinearMeasurement],
    contours: Iterable[Contour],
    current_state: ViewerState | None,
    frame: int | None,
    instance_uid: str,
) -> tuple[float | None, float | None]:
    """Refresh the paired-area entries for *kind* and return the recomputed areas.

    Dispatches to the generic ``%S`` ratio or the stenosis ``%S`` recomputation;
    ``kind`` selects exactly one, so the caller can call this unconditionally
    and assign the returned pair to its cached areas.
    """
    if kind in {"area", "ar_jet_area"}:
        return recalculate_percent_s(kind, stored, contours, current_state, frame, instance_uid)
    if kind == "stenosis_area":
        return recalculate_stenosis_area(kind, stored, contours, current_state, frame, instance_uid)
    return None, None


def recalculate_percent_s(
    kind: str,
    stored: dict[tuple[str, int], LinearMeasurement],
    contours: Iterable[Contour],
    current_state: ViewerState | None,
    frame: int | None,
    instance_uid: str,
) -> tuple[float | None, float | None]:
    """Refresh the ``S1``/``S2``/``%S`` entries from the stored contours.

    Reads the *actual* stored polygons, not the cached areas: the cache
    goes stale as soon as a contour node is dragged.  Returns the two
    recomputed areas so the caller can refresh its comparison state.
    """
    if kind not in {"area", "ar_jet_area"}:
        return None, None
    first_label, second_label, pct_label = compare_labels(kind)
    area1, area2 = _stored_area_pair(stored, contours, current_state, frame, instance_uid, first_label, second_label)
    pct_s = percent_s(kind, area1, area2)
    _store_pct_entry(stored, pct_label, pct_s, frame, instance_uid)
    return area1, area2


def recalculate_stenosis_area(
    kind: str,
    stored: dict[tuple[str, int], LinearMeasurement],
    contours: Iterable[Contour],
    current_state: ViewerState | None,
    frame: int | None,
    instance_uid: str,
) -> tuple[float | None, float | None]:
    """Refresh the ``S1``/``S2``/``%S`` stenosis entries from the stored contours."""
    if kind != "stenosis_area":
        return None, None
    area1, area2 = _stored_area_pair(stored, contours, current_state, frame, instance_uid, "S1", "S2")
    stenosis = stenosis_area_pct(area1, area2)
    _store_pct_entry(stored, "%S", stenosis, frame, instance_uid)
    return area1, area2


# ── shared bookkeeping ───────────────────────────────────────────────


def _stored_area_pair(
    stored: dict[tuple[str, int], LinearMeasurement],
    contours: Iterable[Contour],
    current_state: ViewerState | None,
    frame: int | None,
    instance_uid: str,
    first_label: str,
    second_label: str,
) -> tuple[float | None, float | None]:
    """Recompute the first two calibrated generic areas on *frame* and store them."""
    area1: float | None = None
    area2: float | None = None
    for contour in contours:
        if contour.chamber.upper() not in _PAIR_CHAMBERS:
            continue
        if contour.frame_index != frame:
            continue
        contour_spacing, contour_calibrated = spacing_for_points(current_state, contour.points)
        if contour_spacing is None or not contour_calibrated:
            continue
        area = closed_polygon_area_cm2(contour, contour_spacing)
        if area is None or area <= 0:
            continue
        if area1 is None:
            area1 = area
            stored[(first_label, frame if frame is not None else _PCT_KEY_FRAMES)] = LinearMeasurement(
                label=first_label,
                pixel_length=0.0,
                millimeter_length=area,
                frame_index=frame,
                sop_instance_uid=instance_uid,
            )
        elif area2 is None:
            area2 = area
            stored[(second_label, frame if frame is not None else _PCT_KEY_FRAMES)] = LinearMeasurement(
                label=second_label,
                pixel_length=0.0,
                millimeter_length=area,
                frame_index=frame,
                sop_instance_uid=instance_uid,
            )
    return area1, area2


def _store_pct_entry(
    stored: dict[tuple[str, int], LinearMeasurement],
    pct_label: str,
    pct: float | None,
    frame: int | None,
    instance_uid: str,
) -> None:
    """Write the derived-percentage entry, or drop a stale one."""
    pct_key = (pct_label, frame if frame is not None else _PCT_KEY_FRAMES)
    if pct is not None:
        stored[pct_key] = LinearMeasurement(
            label=pct_label,
            pixel_length=0.0,
            millimeter_length=pct,
            frame_index=frame,
            sop_instance_uid=instance_uid,
        )
    elif pct_key in stored:
        del stored[pct_key]
