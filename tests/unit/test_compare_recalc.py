"""Unit tests for the comparison-recalculation seam.

``viewer.compare_recalc`` owns the derived measurement bookkeeping: after
a caliper node or a planimeter contour moves, the ``%D`` / ``%S`` entries
and the paired ``D1/D2`` / ``S1/S2`` widths are recomputed from what is
actually stored.  These tests drive the functions on synthetic stores
and contours (the calibration scale is scripted), so the stenosis
formulas, the frame-keying and the stale-entry cleanup stay pinned.
"""

from __future__ import annotations

import pytest

from echo_personal_tool.domain.calculations.planimeter import GENERIC_AREA_CHAMBER, GENERIC_VOLUME_CHAMBER
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.viewer import compare_recalc as cr


def width(label: str, mm: float, frame: int | None, uid: str = "uid") -> LinearMeasurement:
    return LinearMeasurement(
        label=label,
        pixel_length=10.0,
        millimeter_length=mm,
        frame_index=frame,
        start=(0.0, 0.0),
        end=(10.0, 0.0),
        sop_instance_uid=uid,
    )


def pct(label: str, mm: float, frame: int | None, uid: str = "uid") -> LinearMeasurement:
    return LinearMeasurement(
        label=label,
        pixel_length=0.0,
        millimeter_length=mm,
        frame_index=frame,
        sop_instance_uid=uid,
    )


def area_contour(chamber: str, frame: int | None, side_px: float = 100.0) -> Contour:
    """A square polygon; at the scripted 0.1 mm/px scale side_px=100 -> 1.0 cm²."""
    return Contour(
        phase="ES",
        chamber=chamber,
        points=[(0.0, 0.0), (side_px, 0.0), (side_px, side_px), (0.0, side_px)],
        frame_index=frame,
        measurement_id=f"c-{chamber}-{frame}",
    )


@pytest.fixture()
def calibrated(monkeypatch: pytest.MonkeyPatch):
    """Script the calibration lookup to a 0.1 mm/px scale."""

    def install(scale: float = 0.1, calibrated: bool = True) -> None:
        monkeypatch.setattr(
            cr,
            "spacing_for_points",
            lambda state, points: ((scale, scale), calibrated),
        )

    return install


# ── stenosis formulas ────────────────────────────────────────────────


def test_stenosis_diameter_pct() -> None:
    assert cr.stenosis_diameter_pct(None, 4.0) is None
    assert cr.stenosis_diameter_pct(2.0, None) is None
    assert cr.stenosis_diameter_pct(0.0, 0.0) is None
    assert cr.stenosis_diameter_pct(2.0, 4.0) == pytest.approx(50.0)
    assert cr.stenosis_diameter_pct(4.0, 2.0) == pytest.approx(50.0)
    assert cr.stenosis_diameter_pct(3.0, 3.0) == pytest.approx(0.0)


def test_stenosis_area_pct() -> None:
    assert cr.stenosis_area_pct(None, 2.0) is None
    assert cr.stenosis_area_pct(0.0, 0.0) is None
    assert cr.stenosis_area_pct(-1.0, 0.0) is None
    assert cr.stenosis_area_pct(6.0, 2.0) == pytest.approx(100.0 * 4.0 / 6.0)


# ── %D (distance tools) ──────────────────────────────────────────────


def test_recalculate_percent_d_writes_derived_entry() -> None:
    stored: dict[object, LinearMeasurement] = {
        ("D1", 3): width("D1", 2.0, 3),
        ("D2", 3): width("D2", 4.0, 3),
    }
    cr.recalculate_percent_d("diameter", stored)
    entry = stored[("%D", 3)]
    assert entry.millimeter_length == pytest.approx(50.0)
    assert entry.sop_instance_uid == "uid"


def test_recalculate_percent_d_ar_jet_keeps_jet_over_lvot() -> None:
    stored: dict[object, LinearMeasurement] = {
        ("AR Jet D1", 1): width("AR Jet D1", 1.0, 1),
        ("LVOTd", 1): width("LVOTd", 4.0, 1),
    }
    cr.recalculate_percent_d("ar_jet_diameter", stored)
    assert stored[("AR Jet %D", 1)].millimeter_length == pytest.approx(25.0)


def test_recalculate_percent_d_without_second_width_drops_stale_entry() -> None:
    stored: dict[object, LinearMeasurement] = {
        ("D1", 3): width("D1", 2.0, 3),
        ("%D", 3): pct("%D", 50.0, 3),
    }
    cr.recalculate_percent_d("diameter", stored)
    assert ("%D", 3) not in stored


def test_recalculate_percent_d_ignores_foreign_kinds() -> None:
    stored: dict[object, LinearMeasurement] = {("D1", 3): width("D1", 2.0, 3)}
    cr.recalculate_percent_d("stenosis_area", stored)
    assert stored == {("D1", 3): width("D1", 2.0, 3)}


# ── stenosis %D ──────────────────────────────────────────────────────


def test_recalculate_stenosis_diameter() -> None:
    stored: dict[object, LinearMeasurement] = {
        ("D1", 2): width("D1", 1.0, 2, "sten"),
        ("D2", 2): width("D2", 4.0, 2, "sten"),
    }
    cr.recalculate_stenosis_diameter("stenosis_diameter", stored)
    entry = stored[("%D", 2)]
    assert entry.millimeter_length == pytest.approx(75.0)
    assert entry.sop_instance_uid == "sten"


def test_recalculate_stenosis_diameter_ignores_foreign_kind() -> None:
    stored: dict[object, LinearMeasurement] = {("D1", 2): width("D1", 1.0, 2)}
    cr.recalculate_stenosis_diameter("diameter", stored)
    assert stored == {("D1", 2): width("D1", 1.0, 2)}


# ── area pairs ───────────────────────────────────────────────────────


def test_recalculate_area_pair_generic_ratio(calibrated) -> None:
    calibrated()
    stored: dict[object, LinearMeasurement] = {}
    contours = [
        area_contour(GENERIC_AREA_CHAMBER, 4, side_px=100.0),  # 1.0 cm²
        area_contour(GENERIC_AREA_CHAMBER, 4, side_px=50.0),  # 0.25 cm²
    ]
    area1, area2 = cr.recalculate_area_pair(
        "area",
        stored,
        contours,
        None,
        4,
        "uid",
    )
    assert area1 == pytest.approx(1.0)
    assert area2 == pytest.approx(0.25)
    assert stored[("S1", 4)].millimeter_length == pytest.approx(1.0)
    assert stored[("S2", 4)].millimeter_length == pytest.approx(0.25)
    # smaller over larger
    assert stored[("%S", 4)].millimeter_length == pytest.approx(25.0)


def test_recalculate_area_pair_ar_jet_keeps_jet_over_lvot(calibrated) -> None:
    calibrated()
    stored: dict[object, LinearMeasurement] = {}
    contours = [
        area_contour(GENERIC_AREA_CHAMBER, 2, side_px=50.0),  # jet 0.25 cm²
        area_contour(GENERIC_AREA_CHAMBER, 2, side_px=100.0),  # LVOT 1.0 cm²
    ]
    cr.recalculate_area_pair("ar_jet_area", stored, contours, None, 2, "uid")
    assert stored[("AR Jet S1", 2)].millimeter_length == pytest.approx(0.25)
    assert stored[("LVOT S", 2)].millimeter_length == pytest.approx(1.0)
    assert stored[("AR Jet %S", 2)].millimeter_length == pytest.approx(25.0)


def test_recalculate_area_pair_stenosis_uses_stenosis_formula(calibrated) -> None:
    calibrated()
    stored: dict[object, LinearMeasurement] = {}
    contours = [
        area_contour(GENERIC_AREA_CHAMBER, 5, side_px=100.0),  # total 1.0 cm²
        area_contour(GENERIC_VOLUME_CHAMBER, 5, side_px=50.0),  # lumen 0.25 cm²
    ]
    area1, area2 = cr.recalculate_area_pair(
        "stenosis_area",
        stored,
        contours,
        None,
        5,
        "uid",
    )
    assert area1 == pytest.approx(1.0)
    assert area2 == pytest.approx(0.25)
    assert stored[("%S", 5)].millimeter_length == pytest.approx(100.0 * 0.75 / 1.0)


def test_recalculate_area_pair_skips_uncalibrated_and_foreign_contours(
    calibrated, monkeypatch: pytest.MonkeyPatch
) -> None:
    calibrated(scale=0.1, calibrated=False)
    stored: dict[object, LinearMeasurement] = {}
    contours = [
        area_contour(GENERIC_AREA_CHAMBER, 4),  # uncalibrated scale -> skipped
        area_contour("LV", 4),  # foreign chamber -> skipped
        area_contour(GENERIC_AREA_CHAMBER, 9),  # foreign frame -> skipped
    ]
    area1, area2 = cr.recalculate_area_pair("area", stored, contours, None, 4, "uid")
    assert area1 is None and area2 is None
    # No widths, but the %S entry is still (re)written: percent_s answers 0.0
    # for a missing area — that is what the overlay and the report expect.
    assert stored[("%S", 4)].millimeter_length == 0.0
    assert ("S1", 4) not in stored and ("S2", 4) not in stored


def test_recalculate_area_pair_none_kind_is_a_no_op(calibrated) -> None:
    calibrated()
    stored: dict[object, LinearMeasurement] = {}
    contours = [area_contour(GENERIC_AREA_CHAMBER, 4)]
    area1, area2 = cr.recalculate_area_pair("diameter", stored, contours, None, 4, "uid")
    assert area1 is None and area2 is None
    assert stored == {}


def test_recalculate_percent_s_drops_stale_pct_without_calibrated_contours(
    calibrated,
) -> None:
    calibrated(scale=0.1, calibrated=False)
    stored: dict[object, LinearMeasurement] = {("%S", 4): pct("%S", 42.0, 4)}
    cr.recalculate_percent_s("area", stored, [area_contour(GENERIC_AREA_CHAMBER, 4)], None, 4, "uid")
    # The stale derived value is overwritten with the recomputed 0.0.
    assert stored[("%S", 4)].millimeter_length == 0.0
