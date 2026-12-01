"""Tests for bench/bench_quality.py (frame metrics + summary sidecar)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from bench.bench_quality import border_summary, frame_quality, write_summary

from echo_personal_tool.domain.services.eval_limitations import segmentation_limitations

GOLD_FRAME = {
    "points": [[20.0, 80.0], [50.0, 20.0], [80.0, 80.0]],
    "mitral_annulus": [[20.0, 80.0], [80.0, 80.0]],
    "source": "manual",
}


def test_frame_quality_perfect_match_in_mm() -> None:
    predicted = [(20.0, 80.0), (50.0, 20.0), (80.0, 80.0)]
    row = frame_quality(predicted, GOLD_FRAME, (100, 100), (0.2, 0.2))
    assert row["dice"] == pytest.approx(1.0)
    assert row["p2c_median_mm"] == pytest.approx(0.0, abs=1e-6)
    assert row["distance_unit"] == "mm"
    assert row["self_intersects"] is False
    assert row["area_ratio"] == pytest.approx(1.0)


def test_frame_quality_without_spacing_reports_pixels() -> None:
    predicted = [(18.0, 82.0), (50.0, 16.0), (82.0, 82.0)]
    row = frame_quality(predicted, GOLD_FRAME, (100, 100), None)
    assert row["distance_unit"] == "px"
    assert "p2c_median_px" in row and "p2c_median_mm" not in row
    assert row["area_ratio"] > 1.0


def test_border_summary_and_sidecar(tmp_path: Path) -> None:
    rows = [
        {"phase": "ED", "dice": 0.9, "p2c_median_mm": 1.0, "p2c_mean_mm": 1.0, "area_ratio": 1.0},
        {
            "phase": "ES",
            "dice": 0.8,
            "p2c_median_mm": 2.0,
            "p2c_mean_mm": 2.0,
            "area_ratio": 1.2,
            "self_intersects": True,
        },
        {"phase": "ED", "reject": "no_mask"},
    ]
    summary = border_summary(rows)
    assert summary["median_dice"] == pytest.approx(0.85)
    assert summary["median_p2c_median_mm_es"] == pytest.approx(2.0)
    assert summary["self_intersection_rate"] == pytest.approx(0.5)
    path = write_summary(tmp_path / "r" / "bench.csv", summary=summary, limitations=segmentation_limitations(rows))
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert path.name == "bench.summary.json"
    assert payload["summary"]["median_dice"] == pytest.approx(0.85)
    assert {item["code"] for item in payload["limitations"]} >= {"small_sample", "pipeline_rejects"}
