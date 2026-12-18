"""Tests for RV fractional area change."""

from __future__ import annotations

from dataclasses import replace

from echo_personal_tool.domain.calculations.rv_fac import (
    fac_percent,
    format_rv_area_overlay_line,
    from_rv_contours,
    rv_area_mm2,
)
from echo_personal_tool.domain.models import Contour


def test_fac_percent_basic() -> None:
    assert fac_percent(100.0, 60.0) == 40.0


def test_from_rv_contours_requires_ed_and_es() -> None:
    ed = Contour(
        phase="ED",
        view="A4C",
        sop_instance_uid="clip-a",
        frame_index=1,
        chamber="RV",
        mitral_annulus=((0.0, 0.0), (100.0, 0.0)),
        points=[(0.0, 0.0), (50.0, 80.0), (100.0, 0.0)],
    )
    assert from_rv_contours((ed,), (1.0, 1.0)) is None

    es = Contour(
        phase="ES",
        view="A4C",
        sop_instance_uid="clip-a",
        frame_index=2,
        chamber="RV",
        mitral_annulus=((0.0, 0.0), (100.0, 0.0)),
        points=[(0.0, 0.0), (50.0, 40.0), (100.0, 0.0)],
    )
    fac = from_rv_contours((ed, es), (1.0, 1.0))
    assert fac is not None
    assert 0.0 < fac < 100.0


def test_pending_rv_contours_do_not_contribute_fac() -> None:
    ed = Contour(
        phase="ED",
        view="A4C",
        sop_instance_uid="clip-a",
        frame_index=1,
        chamber="RV",
        points=[(0.0, 0.0), (200.0, 0.0), (200.0, 200.0), (0.0, 200.0)],
        review_pending=True,
    )
    accepted_ed = Contour(
        phase="ED",
        view="A4C",
        sop_instance_uid="clip-a",
        frame_index=1,
        chamber="RV",
        mitral_annulus=((0.0, 0.0), (100.0, 0.0)),
        points=[(0.0, 0.0), (50.0, 80.0), (100.0, 0.0)],
    )
    accepted_es = Contour(
        phase="ES",
        view="A4C",
        sop_instance_uid="clip-a",
        frame_index=2,
        chamber="RV",
        mitral_annulus=((0.0, 0.0), (100.0, 0.0)),
        points=[(0.0, 0.0), (50.0, 40.0), (100.0, 0.0)],
    )

    baseline = from_rv_contours((accepted_ed, accepted_es), (1.0, 1.0))
    assert baseline is not None
    assert from_rv_contours((ed, accepted_es), (1.0, 1.0)) is None
    assert from_rv_contours((ed, accepted_ed, accepted_es), (1.0, 1.0)) == baseline


def test_rv_area_overlay_line() -> None:
    contour = Contour(
        phase="ED",
        view="A4C",
        sop_instance_uid="clip-a",
        frame_index=1,
        chamber="RV",
        mitral_annulus=((0.0, 0.0), (100.0, 0.0)),
        points=[(0.0, 0.0), (50.0, 80.0), (100.0, 0.0)],
    )
    line = format_rv_area_overlay_line(contour, (1.0, 1.0))
    assert "RV FAC ED" in line
    assert "mm²" in line
    assert rv_area_mm2(contour, (1.0, 1.0)) == 4000.0


def test_fac_rejects_reversed_phases_and_invalid_areas() -> None:
    for ed, es in [(10.0, 15.0), (10.0, 0.0), (float("nan"), 6.0), (10.0, float("inf"))]:
        assert fac_percent(ed, es) is None


def test_fac_does_not_pair_different_clips_views_or_ambiguous_frames():
    ed = Contour("ED", chamber="RV", sop_instance_uid="a", frame_index=1, points=[(0, 0), (20, 0), (0, 20)])
    es = replace(ed, phase="ES", frame_index=2, points=[(0, 0), (20, 0), (0, 12)])
    assert from_rv_contours((ed, es), (1, 1)) == 40
    for incompatible in (replace(es, sop_instance_uid="b"), replace(es, view="A2C"), replace(es, frame_index=1)):
        assert from_rv_contours((ed, incompatible), (1, 1)) is None
    assert from_rv_contours((ed, es, replace(ed, frame_index=10)), (1, 1)) is None
