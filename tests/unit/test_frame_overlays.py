"""Unit tests for the per-frame overlay rebuild (seam 29).

``presentation.viewer.frame_overlays.refresh_frame_overlays`` assembles every
single-line banner for the current frame.  The fake viewer serves real domain
``Contour`` objects (numpy formatting helpers run for real) and scripted
calibration/comparison state; each test pins one slice of the assembly order
and the twice-printing exclusion for ratios and planimeter areas.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.presentation.viewer.frame_overlays import refresh_frame_overlays


def _contour(
    phase: str,
    chamber: str = "LV",
    *,
    frame: int | None = 3,
    points: list[tuple[float, float]] | None = None,
    open_arc: bool = True,
) -> Contour:
    pts = [(float(x), float(y)) for x, y in (points or [(100.0, 60.0), (80.0, 90.0), (100.0, 130.0)])]
    return Contour(
        phase=phase,
        view="A4C",
        chamber=chamber,
        points=pts,
        source="manual",
        frame_index=frame,
        mitral_annulus=(pts[0], pts[-1]) if open_arc else None,
    )


def _measurement(label: str, text: str) -> SimpleNamespace:
    return SimpleNamespace(label=label, display_text=lambda length_unit="mm": text)


class FakeViewer:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.cleared = 0
        self._needs_prompt = False
        self._auto_ok = False
        self.frame_index: int | None = 3
        self.contour_state = SimpleNamespace(stored=[])
        self._current_state = None
        self._comparison_state = SimpleNamespace(kind="", first_segment_done=False, first_contour_done=False)
        self.measurements: list = []
        self.comparison_lines: dict[str, str] = {}

    def clear_frame_overlay(self) -> None:
        self.cleared += 1
        self.lines.clear()

    def append_frame_overlay(self, line: str) -> None:
        self.lines.append(line)

    def _needs_calibration_prompt(self) -> bool:
        return self._needs_prompt

    def _auto_calibration_ok(self) -> bool:
        return self._auto_ok

    def _contour_frame_index(self) -> int | None:
        return self.frame_index

    def _linear_measurements_for_frame(self, frame_index: int) -> list:
        return self.measurements

    def _build_comparison_d_overlay(self) -> str:
        return self.comparison_lines.get("d", "")

    def _build_comparison_s_overlay(self) -> str:
        return self.comparison_lines.get("s", "")

    def _build_stenosis_diameter_overlay(self) -> str:
        return self.comparison_lines.get("sten_d", "")

    def _build_stenosis_area_overlay(self) -> str:
        return self.comparison_lines.get("sten_s", "")


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_the_overlay_is_cleared_before_rebuilding(owner: FakeViewer) -> None:
    owner.lines = ["stale"]
    refresh_frame_overlays(owner)
    assert owner.cleared == 1
    assert "stale" not in owner.lines


def test_the_calibration_prompt_wins_over_the_success_notice(owner: FakeViewer) -> None:
    owner._needs_prompt = True
    owner._auto_ok = True
    refresh_frame_overlays(owner)
    assert len(owner.lines) == 1
    assert "калибр" in owner.lines[0].lower() or "calibration" in owner.lines[0].lower()


def test_the_auto_calibration_notice_appears_alone(owner: FakeViewer) -> None:
    owner._auto_ok = True
    refresh_frame_overlays(owner)
    assert len(owner.lines) == 1


def test_no_calibration_banner_when_neither_applies(owner: FakeViewer) -> None:
    refresh_frame_overlays(owner)
    assert owner.lines == []


def test_open_arc_contours_on_the_current_frame_get_a_line(owner: FakeViewer) -> None:
    owner.contour_state.stored = [_contour("ED")]
    refresh_frame_overlays(owner)
    assert len(owner.lines) == 1
    assert any(ch.isdigit() for ch in owner.lines[0])  # a length is rendered


def test_contours_of_other_frames_are_skipped(owner: FakeViewer) -> None:
    owner.contour_state.stored = [_contour("ES", frame=7)]
    refresh_frame_overlays(owner)
    assert owner.lines == []


def test_closed_non_generic_contours_produce_no_line(owner: FakeViewer) -> None:
    closed = _contour("ED", frame=3, open_arc=False)
    assert closed.is_open_arc is False
    owner.contour_state.stored = [closed]
    refresh_frame_overlays(owner)
    assert owner.lines == []


def test_generic_area_chambers_render_the_planimeter_line(owner: FakeViewer) -> None:
    owner.contour_state.stored = [
        _contour(
            "ED",
            chamber="AREA",
            frame=3,
            points=[(100.0, 60.0), (80.0, 90.0), (100.0, 130.0), (120.0, 90.0)],
            open_arc=False,
        )
    ]
    refresh_frame_overlays(owner)
    assert len(owner.lines) == 1
    assert any(ch.isdigit() for ch in owner.lines[0])


def test_area_contours_are_suppressed_while_an_area_comparison_is_active(owner: FakeViewer) -> None:
    owner.contour_state.stored = [_contour("ED", chamber="AREA", frame=3)]
    owner._comparison_state.kind = "ar_jet_area"
    refresh_frame_overlays(owner)
    assert owner.lines == []


def test_measurements_render_their_display_text(owner: FakeViewer) -> None:
    owner.measurements = [_measurement("КДР ЛЖ", "52.0 mm")]
    refresh_frame_overlays(owner)
    assert owner.lines == ["52.0 mm"]


def test_ratios_and_area_labels_are_excluded(owner: FakeViewer) -> None:
    owner.measurements = [
        _measurement("%D", "70 %"),
        _measurement("%S", "40 %"),
        _measurement("S1", "5.2 cm²"),
        _measurement("КДР ЛЖ", "52.0 mm"),
    ]
    refresh_frame_overlays(owner)
    assert owner.lines == ["52.0 mm"]


def test_the_diameter_comparison_line_is_appended(owner: FakeViewer) -> None:
    owner._comparison_state.kind = "diameter"
    owner._comparison_state.first_segment_done = True
    owner.comparison_lines["d"] = "Сравнение: 52.0 / 40.0 mm"
    refresh_frame_overlays(owner)
    assert owner.lines == ["Сравнение: 52.0 / 40.0 mm"]


def test_an_undone_comparison_produces_no_line(owner: FakeViewer) -> None:
    owner._comparison_state.kind = "diameter"
    owner.comparison_lines["d"] = "Сравнение: 52.0 / 40.0 mm"
    refresh_frame_overlays(owner)
    assert owner.lines == []


def test_each_comparison_kind_uses_its_own_builder(owner: FakeViewer) -> None:
    cases = {
        "area": ("s", "first_contour_done", "Площади: 5.2 / 3.1 cm²"),
        "stenosis_diameter": ("sten_d", "first_segment_done", "Стеноз: 70 %"),
        "stenosis_area": ("sten_s", "first_contour_done", "Стеноз: 60 %"),
    }
    for kind, (key, done_attr, line) in cases.items():
        v = FakeViewer()
        v._comparison_state.kind = kind
        setattr(v._comparison_state, done_attr, True)
        v.comparison_lines[key] = line
        refresh_frame_overlays(v)
        assert v.lines == [line], kind


def test_extra_lines_are_appended_last(owner: FakeViewer) -> None:
    owner.measurements = [_measurement("КДР ЛЖ", "52.0 mm")]
    refresh_frame_overlays(owner, extra_lines=("тег",))
    assert owner.lines == ["52.0 mm", "тег"]


def test_a_frameless_state_still_renders_comparisons(owner: FakeViewer) -> None:
    owner.frame_index = None
    owner._comparison_state.kind = "diameter"
    owner._comparison_state.first_segment_done = True
    owner.comparison_lines["d"] = "Сравнение"
    refresh_frame_overlays(owner)
    assert owner.lines == ["Сравнение"]
