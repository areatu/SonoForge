"""Pure-core RV failure reasons, physical units and directed prior refinement."""

from dataclasses import replace

import numpy as np
import pytest
from scipy import ndimage

from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.domain.services.cardiac_atlas import build_cardiac_atlas
from echo_personal_tool.domain.services.cardiac_atlas_geometry import polygon_interior
from echo_personal_tool.domain.services.rv_segmentation_service import (
    build_rv_auto_contour,
    explain_rv_auto_reject_reason,
)


def seed():
    model = build_cardiac_atlas()
    mesh = model.mean_ed + [110, 70]
    contours = []
    for name in ("LV", "RV"):
        points = mesh[list(model.structures[name])]
        contours.append(
            Contour(
                "ED",
                chamber=name,
                points=[tuple(p) for p in points],
                mitral_annulus=(tuple(points[0]), tuple(points[-1])),
                apex_landmark=tuple(mesh[model.landmarks[f"{name}_apex"]]),
                frame_index=0,
            )
        )
    return contours[1], contours[0]


def qc(rv=None, lv=None, **kwargs):
    default_rv, default_lv = seed()
    context = dict(
        pixel_spacing=(0.5, 0.5),
        frame_shape=(200, 200),
        sector_mask=np.ones((200, 200), bool),
        lv_contour=default_lv if lv is None else lv,
    )
    context.update(kwargs)
    return explain_rv_auto_reject_reason(rv or default_rv, **context)


@pytest.mark.parametrize(
    "change,reason",
    [
        ({"phase": "UNKNOWN"}, "unsupported_context"),
        ({"chamber": "RA"}, "unsupported_context"),
        ({"points": [(np.nan, 0)] * 5}, "invalid_contour"),
        ({"mitral_annulus": None}, "missing_landmarks"),
        ({"apex_landmark": (1.0, 1.0)}, "apex_mismatch"),
    ],
)
def test_reject_context_and_inconsistent_anchors(change, reason):
    rv, _ = seed()
    assert qc(replace(rv, **change)) == reason


@pytest.mark.parametrize(
    "context,reason",
    [
        ({"confidence": 0.1}, "low_confidence"),
        ({"confidence": np.nan}, "low_confidence"),
        ({"pixel_spacing": None}, "missing_calibration"),
        ({"pixel_spacing": (0.0, 1.0)}, "invalid_calibration"),
        ({"pixel_spacing": (0.01, 0.01)}, "annulus_span"),
        ({"sector_mask": None}, "missing_sector"),
        ({"sector_mask": np.ones((3, 3))}, "invalid_sector"),
        ({"lv_contour": None}, "missing_lv_context"),
    ],
)
def test_fail_closed_without_required_context(context, reason):
    assert qc(**context) == reason


def test_physical_annulus_span_uses_column_spacing_not_mean():
    assert qc(pixel_spacing=(10.0, 0.02)) == "annulus_span"
    assert qc(pixel_spacing=(0.02, 1.0)) is None


def test_empty_small_crossed_and_truncated_cavities_are_not_proposals():
    rv, _ = seed()
    assert qc() is None
    points = np.asarray(rv.points)
    small = points * 0.1 + 70
    scaled = replace(
        rv,
        points=[tuple(p) for p in small],
        mitral_annulus=(tuple(small[0]), tuple(small[-1])),
        apex_landmark=tuple(np.asarray(rv.apex_landmark) * 0.1 + 70),
    )
    assert qc(scaled, pixel_spacing=(2.0, 2.0)) == "cavity_area"
    crossed = list(rv.points)
    crossed[15], crossed[20] = crossed[20], crossed[15]
    assert qc(replace(rv, points=crossed)) == "self_intersection"
    sector = np.ones((200, 200), bool)
    midpoint = ((points[-2] + points[-3]) / 2).round().astype(int)
    # Vertices all stay visible; only the connecting free-wall segment is cut.
    sector[midpoint[1] - 1 : midpoint[1] + 2, midpoint[0] - 1 : midpoint[0] + 2] = False
    assert sector[np.rint(points[:, 1]).astype(int), np.rint(points[:, 0]).astype(int)].all()
    assert qc(sector_mask=sector) == "sector_clipped"
    assert qc(lv=replace(rv, chamber="LV")) == "lv_overlap"
    _, lv = seed()
    left = replace(lv, points=[(x - 100, y) for x, y in lv.points])
    assert qc(lv=left) == "septal_orientation"
    assert qc(lv=replace(lv, frame_index=1)) == "invalid_lv_context"


def build(frame):
    rv, lv = seed()
    return build_rv_auto_contour(
        frame,
        np.asarray(rv.points),
        annulus=rv.mitral_annulus,
        apex=rv.apex_landmark,
        phase="ED",
        view="A4C",
        frame_index=0,
        pixel_spacing=(0.5, 0.5),
        sector_mask=np.ones(frame.shape[:2], bool),
        lv_contour=lv,
    )


def test_dropout_keeps_template_and_reliable_edges_never_move_shared_septum():
    rv, _ = seed()
    untouched, reason = build(np.zeros((200, 200)))
    assert reason is None and untouched is not None and untouched.review_pending
    np.testing.assert_array_equal(untouched.points, rv.points)
    yy, xx = np.mgrid[:200, :200]
    inside = polygon_interior(np.column_stack([xx.ravel(), yy.ravel()]), np.asarray(rv.points)).reshape(200, 200)
    image = ndimage.gaussian_filter((~inside).astype(float), 0.6)
    refined, reason = build(image)
    assert reason is None and refined is not None and refined.review_pending and refined.source == "ai"
    points = np.asarray(rv.points)
    split = np.argmin(np.linalg.norm(points - rv.apex_landmark, axis=1))
    np.testing.assert_array_equal(np.asarray(refined.points)[: split + 1], points[: split + 1])
    np.testing.assert_array_equal(np.asarray(refined.points)[[0, -1]], points[[0, -1]])
    assert np.linalg.norm(np.asarray(refined.points) - points, axis=1).max() <= 2.000001


# ── stage boundaries of the decomposed reject-reason checks ─────────────────
# Each case names one extracted stage and one branch inside it. Values come
# from the suite's own fixtures, so a widened bound or a dropped guard fails
# here rather than surviving as an untested code path.


@pytest.mark.parametrize("view", ["TEE", "A2C", "PSAX"])
def test_only_four_chamber_views_are_supported_context(view):
    rv, _ = seed()
    assert qc(replace(rv, view=view)) == "unsupported_context"


def test_supported_view_passes_the_context_stage():
    rv, _ = seed()
    assert qc(replace(rv, view="RV_A4C")) == "invalid_lv_context"  # context passed, LV view differs


def test_contour_needs_at_least_five_finite_points():
    rv, _ = seed()
    assert qc(replace(rv, points=list(rv.points)[:4])) == "invalid_contour"
    assert qc(replace(rv, points=[(np.inf, 0.0)] * 5)) == "invalid_contour"


def test_confidence_threshold_is_inclusive():
    assert qc(confidence=0.5) is None
    assert qc(confidence=0.49) == "low_confidence"


def test_landmark_triangle_must_be_two_finite_points_plus_apex():
    rv, _ = seed()
    assert qc(replace(rv, mitral_annulus=None)) == "missing_landmarks"
    assert qc(replace(rv, apex_landmark=None)) == "missing_landmarks"
    assert qc(replace(rv, mitral_annulus=((1.0, 1.0),))) == "missing_landmarks"


def test_annulus_points_must_be_the_contour_ends():
    rv, _ = seed()
    moved = tuple((float(x) + 0.5, float(y)) for x, y in rv.mitral_annulus)
    assert qc(replace(rv, mitral_annulus=moved)) == "annulus_mismatch"


def test_apex_landmark_must_be_a_contour_vertex():
    rv, _ = seed()
    assert qc(replace(rv, apex_landmark=(1.0, 1.0))) == "apex_mismatch"


def test_calibration_must_be_two_finite_positive_numbers():
    assert qc(pixel_spacing=None) == "missing_calibration"
    assert qc(pixel_spacing=(0.5,)) == "invalid_calibration"
    assert qc(pixel_spacing=(0.0, 0.5)) == "invalid_calibration"
    assert qc(pixel_spacing=(-0.5, 0.5)) == "invalid_calibration"
    assert qc(pixel_spacing=(float("nan"), 0.5)) == "invalid_calibration"


@pytest.mark.parametrize("spacing", [(100.0, 100.0), (0.001, 0.001), (0.05, 0.05)])
def test_implausible_physical_annulus_spans_are_rejected(spacing):
    assert qc(pixel_spacing=spacing) == "annulus_span"


def test_annulus_span_reads_the_column_axis_of_the_spacing_pair():
    # The seeded annulus chord runs along x, i.e. the column axis, so only the
    # second spacing component may change the physical span.
    assert qc(pixel_spacing=(50.0, 0.5)) is None
    assert qc(pixel_spacing=(0.5, 50.0)) == "annulus_span"


@pytest.mark.parametrize("frame", [(30, 30), (40, 60)])
def test_a_cavity_larger_than_the_frame_fraction_is_rejected(frame):
    assert qc(frame_shape=frame) == "cavity_area"


def test_self_crossing_cavity_is_rejected():
    rv, _ = seed()
    crossed = list(rv.points)
    crossed[15], crossed[20] = crossed[20], crossed[15]
    assert qc(replace(rv, points=crossed)) == "self_intersection"


def test_sector_must_exist_match_the_frame_and_contain_the_cavity():
    assert qc(sector_mask=None) == "missing_sector"
    assert qc(sector_mask=np.ones((3, 3), bool)) == "invalid_sector"
    assert qc(sector_mask=np.full((200, 200), np.nan)) == "invalid_sector"
    empty = np.zeros((200, 200), bool)
    assert qc(sector_mask=empty) == "sector_clipped"


def test_lv_context_must_share_view_phase_frame_and_instance():
    _, lv = seed()
    assert qc(lv=replace(lv, view="A2C")) == "invalid_lv_context"
    assert qc(lv=replace(lv, phase="ES")) == "invalid_lv_context"
    assert qc(lv=replace(lv, frame_index=1)) == "invalid_lv_context"
    assert qc(lv=replace(lv, sop_instance_uid="9.9")) == "invalid_lv_context"
    assert qc(lv=replace(lv, chamber="RV")) == "invalid_lv_context"


def test_lv_context_needs_a_finite_polygon():
    _, lv = seed()
    assert qc(lv=replace(lv, points=[(1.0, 1.0), (2.0, 2.0)])) == "invalid_lv_context"
    assert qc(lv=replace(lv, points=[(float("nan"), 1.0)] * 10)) == "invalid_lv_context"


def test_lv_centroid_inside_the_rv_is_an_overlap():
    rv, lv = seed()
    centre = np.asarray(rv.points).mean(axis=0)
    inside = np.asarray(lv.points) - np.asarray(lv.points).mean(axis=0) + centre
    assert qc(lv=replace(lv, points=[tuple(p) for p in inside])) in {"lv_overlap", "septal_orientation"}


def test_more_than_1024_points_is_rejected_even_with_valid_anchors():
    rv, _ = seed()
    points = list(rv.points)
    padded = points + [points[-2]] * (1025 - len(points))
    assert len(padded) == 1025
    assert qc(replace(rv, points=padded)) == "invalid_contour"


def test_annulus_span_has_an_upper_bound_at_ninety_millimetres():
    # The seeded chord is ~30.03 px on the column axis, so 2.9 mm/px stays inside
    # the 90 mm bound and 3.1 mm/px crosses it.
    assert qc(pixel_spacing=(1.0, 2.9)) is None
    assert qc(pixel_spacing=(1.0, 3.1)) == "annulus_span"


def test_apex_axis_shorter_than_three_pixels_is_a_short_axis():
    rv, _ = seed()
    points = np.asarray(rv.points)
    midpoint = np.asarray(rv.mitral_annulus).mean(axis=0)
    collapsed = np.vstack([points[:1], points[1:-1], [midpoint], points[-1:]])
    result = qc(
        replace(rv, points=[tuple(p) for p in collapsed], apex_landmark=(float(midpoint[0]), float(midpoint[1])))
    )
    assert result == "short_axis"
