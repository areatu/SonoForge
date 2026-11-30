"""Unit tests for the in-progress drawing preview (seam 41).

``presentation.viewer.drawing_preview`` paints the provisional geometry on
the active plot item — freehand stroke, landmark markers, sampled spline —
and prints the provisional planimeter area/volume while the polygon is
still open.  The spline fit runs against a QApplication (module fixture).
"""

from __future__ import annotations

import pytest

from echo_personal_tool.presentation.viewer.drawing_preview import (
    preview_open_arc_points,
    update_active_contour_item,
    update_freehand_preview,
    update_planimeter_progress_label,
)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _qapp():
    """fit_contour_from_landmarks builds a numpy mesh: an app must exist."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


class FakeState:
    def __init__(self) -> None:
        self.stage = "polygon"
        self.active_phase = "GEN"
        self.active_view = "A4C"
        self.active_chamber = "AREA"
        self.active_mitral_septal = None
        self.active_mitral_annulus = None
        self.active_apex_landmark = None
        self.active_arc_points: list[tuple[float, float]] = []
        self.freehand_points: list[tuple[float, float]] = []


class FakeItem:
    def __init__(self) -> None:
        self.data_calls: list[tuple[list, list]] = []

    def setData(self, xs, ys) -> None:
        self.data_calls.append((list(xs), list(ys)))


def _viewer() -> object:
    from types import SimpleNamespace

    v = SimpleNamespace()
    v.contour_state = FakeState()
    v._active_contour_item = FakeItem()
    v.prompts: list[str] = []
    v._measurement_label = SimpleNamespace(setText=v.prompts.append)
    v._current_state = None
    v._contour_frame_index = lambda: 3
    v._update_planimeter_progress_label = lambda: v.prompts.append("tick")
    return v


def test_the_apex_stage_previews_the_fitted_arc() -> None:
    v = _viewer()
    v.contour_state.stage = "apex"
    v.contour_state.active_chamber = "LV"  # the landmark template exists for LV only
    v.contour_state.active_phase = "ED"
    v.contour_state.active_mitral_annulus = ((0.0, 10.0), (20.0, 10.0))
    v.contour_state.active_apex_landmark = (10.0, 0.0)
    points = preview_open_arc_points(v, (0.0, 10.0), (20.0, 10.0), (10.0, 0.0))
    assert len(points) == 32  # the model fit returns 32 nodes
    update_active_contour_item(v)
    assert len(v._active_contour_item.data_calls) == 1
    xs, ys = v._active_contour_item.data_calls[0]
    assert len(xs) == 32
    assert min(xs) >= -0.1 and max(xs) <= 20.1


def test_a_degenerate_chord_falls_back_to_the_markers() -> None:
    v = _viewer()
    v.contour_state.stage = "apex"
    v.contour_state.active_mitral_annulus = ((0.0, 10.0), (0.0, 10.0))
    v.contour_state.active_apex_landmark = (0.0, 10.0)
    update_active_contour_item(v)
    xs, ys = v._active_contour_item.data_calls[0]
    # the fit raised → no provisional arc, the three placed markers remain
    assert (xs, ys) == ([0.0, 0.0, 0.0], [10.0, 10.0, 10.0])


def test_the_ma_septal_stage_shows_one_marker() -> None:
    v = _viewer()
    v.contour_state.stage = "ma_septal"
    v.contour_state.active_mitral_septal = (4.0, 5.0)
    update_active_contour_item(v)
    assert v._active_contour_item.data_calls == [([4.0], [5.0])]


def test_the_ma_lateral_stage_keeps_the_septal_marker() -> None:
    v = _viewer()
    v.contour_state.stage = "ma_lateral"
    v.contour_state.active_mitral_septal = (4.0, 5.0)
    update_active_contour_item(v)
    assert v._active_contour_item.data_calls == [([4.0], [5.0])]


def test_the_arc_stage_marks_the_annulus_and_points() -> None:
    v = _viewer()
    v.contour_state.stage = "arc"
    v.contour_state.active_mitral_annulus = ((0.0, 0.0), (30.0, 0.0))
    v.contour_state.active_arc_points = [(10.0, 5.0), (20.0, 6.0)]
    update_active_contour_item(v)
    xs, ys = v._active_contour_item.data_calls[0]
    # four placed nodes → the provisional arc is a sampled spline (64 samples)
    assert len(xs) == 64
    assert xs[0] == pytest.approx(0.0, abs=1e-6) and xs[-1] == pytest.approx(30.0, abs=1e-6)
    assert ys[0] == pytest.approx(0.0, abs=1e-6) and ys[-1] == pytest.approx(0.0, abs=1e-6)


def test_the_polygon_stage_shows_the_raw_outline() -> None:
    v = _viewer()
    v.contour_state.stage = "polygon"
    v.contour_state.active_arc_points = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0)]
    update_active_contour_item(v)
    assert v._active_contour_item.data_calls == [([0.0, 10.0, 10.0], [0.0, 0.0, 10.0])]


def test_an_empty_stage_clears_the_item() -> None:
    v = _viewer()
    update_active_contour_item(v)
    assert v._active_contour_item.data_calls == [([], [])]


def test_a_missing_item_is_skipped() -> None:
    v = _viewer()
    v._active_contour_item = None
    update_active_contour_item(v)
    assert v.prompts == []


def test_the_freehand_preview_draws_the_stroke() -> None:
    v = _viewer()
    v.contour_state.freehand_points = [(1.0, 2.0), (3.0, 4.0), (5.0, 6.0)]
    update_freehand_preview(v)
    assert v._active_contour_item.data_calls == [([1.0, 3.0, 5.0], [2.0, 4.0, 6.0])]


def test_the_freehand_preview_skips_empty_strokes() -> None:
    v = _viewer()
    update_freehand_preview(v)
    assert v._active_contour_item.data_calls == []


def test_preview_open_arc_points_fits_a_valid_chord() -> None:
    v = _viewer()
    v.contour_state.active_chamber = "LV"
    v.contour_state.active_phase = "ED"
    points = preview_open_arc_points(v, (0.0, 10.0), (20.0, 10.0), (10.0, 0.0))
    assert len(points) == 32
    assert points[0] == pytest.approx((0.0, 10.0), abs=0.5)


def test_preview_open_arc_points_rejects_a_degenerate_chord() -> None:
    v = _viewer()
    assert preview_open_arc_points(v, (5.0, 5.0), (5.0, 5.0), (5.0, 5.0)) == []


def test_the_progress_label_ignores_non_generic_stages() -> None:
    v = _viewer()
    v.contour_state.stage = "arc"
    v.contour_state.active_chamber = "LV"
    v.contour_state.active_arc_points = [(0.0, 0.0), (1.0, 1.0), (2.0, 2.0)]
    update_planimeter_progress_label(v)
    assert v.prompts == []


def test_the_progress_label_asks_for_three_points() -> None:
    v = _viewer()
    v.contour_state.active_arc_points = [(0.0, 0.0), (1.0, 1.0)]
    update_planimeter_progress_label(v)
    assert len(v.prompts) == 1 and "3" in v.prompts[0]


def test_the_progress_label_prints_the_provisional_area() -> None:
    v = _viewer()
    v.contour_state.active_arc_points = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    update_planimeter_progress_label(v)
    assert len(v.prompts) == 1
    assert "Площадь" in v.prompts[0] or "см" in v.prompts[0]


def test_the_volume_chamber_prints_the_provisional_volume() -> None:
    v = _viewer()
    v.contour_state.active_chamber = "VOL"
    v.contour_state.active_arc_points = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
    update_planimeter_progress_label(v)
    assert len(v.prompts) == 1


def test_the_label_stays_untouched_without_points() -> None:
    v = _viewer()
    update_planimeter_progress_label(v)
    assert v.prompts == []
