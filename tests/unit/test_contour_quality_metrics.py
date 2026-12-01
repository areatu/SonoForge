"""Tests for mm border metrics, EF error decomposition and eval limitations."""

from __future__ import annotations

import math

import numpy as np
import pytest

from echo_personal_tool.domain.services.bench_metrics import mask_dice
from echo_personal_tool.domain.services.contour_metrics import (
    area_ratio,
    closed_expert_polygon,
    contour_distance,
    point_to_curve_distances,
    polygon_area,
    polygon_self_intersects,
)
from echo_personal_tool.domain.services.ef_agreement import (
    agreement_stats,
    ef_error_decomposition,
    relative_bias,
)
from echo_personal_tool.domain.services.eval_limitations import (
    classification_limitations,
    segmentation_limitations,
)

SQUARE = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]


def _codes(items: list) -> set[str]:
    return {item.code for item in items}


# --- contour distances --------------------------------------------------------


def test_identical_contours_have_zero_distance() -> None:
    result = contour_distance(SQUARE, SQUARE, pixel_spacing=(0.5, 0.5))
    assert result.median == pytest.approx(0.0, abs=1e-9)
    assert result.hausdorff == pytest.approx(0.0, abs=1e-9)
    assert result.unit == "mm"


def test_offset_square_distance_scales_with_spacing() -> None:
    outer = [(-2.0, -2.0), (12.0, -2.0), (12.0, 12.0), (-2.0, 12.0)]
    px = contour_distance(outer, SQUARE)
    mm = contour_distance(outer, SQUARE, pixel_spacing=(0.3, 0.3))
    assert px.unit == "px"
    assert px.median == pytest.approx(2.0, abs=1e-6)
    assert mm.median == pytest.approx(0.6, abs=1e-6)
    # Corner of the outer square is 2*sqrt(2) px from the inner one.
    assert px.hausdorff == pytest.approx(2.0 * math.sqrt(2.0), abs=1e-6)


def test_anisotropic_spacing_uses_row_for_y_and_col_for_x() -> None:
    shifted_y = [(x, y + 2.0) for x, y in SQUARE]
    result = contour_distance(shifted_y, SQUARE, pixel_spacing=(1.0, 0.1))
    # A 2 px vertical shift is 2 mm with 1 mm rows (x columns barely matter).
    assert result.hausdorff == pytest.approx(2.0, abs=1e-6)


def test_point_to_curve_uses_segments_not_vertices() -> None:
    sparse = np.array(SQUARE)
    distances = point_to_curve_distances(np.array([[5.0, 0.0]]), sparse)
    assert distances[0] == pytest.approx(0.0)


def test_area_ratio_and_polygon_area() -> None:
    double = [(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.0)]
    assert polygon_area(SQUARE, pixel_spacing=(0.5, 0.5)) == pytest.approx(25.0)
    assert area_ratio(double, SQUARE) == pytest.approx(2.0)


def test_self_intersection_detected_for_bowtie_only() -> None:
    bowtie = [(0.0, 0.0), (10.0, 10.0), (10.0, 0.0), (0.0, 10.0)]
    assert polygon_self_intersects(bowtie) is True
    assert polygon_self_intersects(SQUARE) is False


def test_closed_expert_polygon_appends_annulus_once() -> None:
    arc = [(0.0, 10.0), (5.0, 0.0), (10.0, 10.0)]
    closed = closed_expert_polygon(arc, [(0.0, 10.0), (10.0, 10.0)])
    assert closed == arc  # both hinges already are the arc endpoints
    open_arc = [(1.0, 9.0), (5.0, 0.0), (9.0, 9.0)]
    closed = closed_expert_polygon(open_arc, [(0.0, 10.0), (10.0, 10.0)])
    assert closed[-2:] == [(10.0, 10.0), (0.0, 10.0)]


def test_contour_distance_rejects_degenerate_input() -> None:
    with pytest.raises(ValueError):
        contour_distance([(0.0, 0.0), (1.0, 1.0)], SQUARE)


def test_mask_dice() -> None:
    a = np.zeros((4, 4), dtype=bool)
    b = np.zeros((4, 4), dtype=bool)
    a[:2] = True
    b[1:3] = True
    assert mask_dice(a, b) == pytest.approx(0.5)
    assert mask_dice(np.zeros((2, 2)), np.zeros((2, 2))) == 1.0


# --- EF agreement -------------------------------------------------------------


def test_agreement_stats_bias_and_loa() -> None:
    stats = agreement_stats([(52.0, 50.0), (48.0, 50.0), (55.0, 50.0), (None, 50.0)])
    assert stats is not None
    assert stats.n == 3
    assert stats.bias == pytest.approx(5.0 / 3.0)
    assert stats.loa_low < stats.bias < stats.loa_high
    assert agreement_stats([(None, 1.0)]) is None


def test_ef_error_decomposition_separates_model_and_derivation() -> None:
    rows = [
        {"lvef_auto": 50.0, "lvef_gold": 55.0, "lvef_reference": 55.0},
        {"lvef_auto": 40.0, "lvef_gold": 45.0, "lvef_reference": 45.0},
    ]
    result = ef_error_decomposition(rows)
    assert result["derivation"] is not None and result["derivation"]["bias"] == 0.0
    assert result["model"] is not None and result["model"]["bias"] == -5.0
    assert result["total"] is not None and result["total"]["bias"] == -5.0
    no_ref = ef_error_decomposition([{"lvef_auto": 50.0, "lvef_gold": 55.0}])
    assert no_ref["derivation"] is None and no_ref["model"] is not None


def test_relative_bias() -> None:
    assert relative_bias([(110.0, 100.0), (130.0, 100.0), (None, 5.0)]) == pytest.approx(0.2)
    assert relative_bias([]) is None


# --- limitations --------------------------------------------------------------


def test_segmentation_limitations_flags_small_single_vendor_single_view() -> None:
    rows = [
        {
            "study_id": "s1",
            "instance": f"i{i}.dcm",
            "phase": phase,
            "view": "A4C",
            "vendor": "GE",
            "distance_unit": "mm",
            "gold_source": "ai_corrected",
            "area_ratio": 1.3 if phase == "ES" else 1.0,
            "p2c_median_mm": 3.0 if phase == "ES" else 2.0,
        }
        for i in range(3)
        for phase in ("ED", "ES")
    ]
    rows.append({"study_id": "s1", "instance": "bad.dcm", "phase": "ED", "reject": "no_mask"})
    codes = _codes(segmentation_limitations(rows))
    assert {
        "small_sample",
        "clustered_cases",
        "pipeline_rejects",
        "views_not_covered",
        "single_vendor",
        "gold_seeded_by_ai",
        "area_bias_es",
        "es_harder_than_ed",
    } <= codes
    assert "area_bias_ed" not in codes


def test_segmentation_limitations_empty_and_reference_ef() -> None:
    assert _codes(segmentation_limitations([])) == {"no_data"}
    rows = [{"instance": "a", "phase": "ED", "pair_complete": True}]
    assert "no_reference_ef" in _codes(segmentation_limitations(rows))
    rows[0]["lvef_reference"] = 55.0
    assert "no_reference_ef" not in _codes(segmentation_limitations(rows))


def test_segmentation_limitations_self_intersection_severity() -> None:
    rows = [{"instance": str(i), "self_intersects": i == 0} for i in range(4)]
    item = next(x for x in segmentation_limitations(rows) if x.code == "self_intersections")
    assert item.severity == "critical"
    assert item.to_dict()["message_ru"]


def test_classification_limitations() -> None:
    items = classification_limitations({"A4C": 30, "A3C": 4, "PSAX": 0}, vendors=["GE", "GE"])
    codes = _codes(items)
    assert {"small_sample", "classes_without_samples", "sparse_classes", "single_vendor"} <= codes
    sparse = next(x for x in items if x.code == "sparse_classes")
    assert sparse.value == ["A3C"]
    assert classification_limitations({view: 40 for view in ("A4C", "A2C", "PLAX")}, vendors=["GE", "Philips"]) == []
