"""Unit tests for the comparison press/contour workflow seam.

``owner.compare_press.ComparisonPressController`` drives the two-step
comparison tools (generic / AR-jet / stenosis diameter, generic / stenosis
area) against the owner; the overlay texts are pure builders over the
comparison state.  These tests use a recording fake owner with a dict
store and a scripted calibration, so the four-click prompt sequence, the
store entries, the AR direction and the empty-state guards stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QPointF, Qt

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.viewer import compare_press as cp
from echo_personal_tool.presentation.viewer.compare_press import (
    ComparisonPressController,
    build_comparison_d_overlay,
    build_stenosis_diameter_overlay,
)
from echo_personal_tool.presentation.viewer.graphics_items import _ComparisonState


class FakeView:
    def mapSceneToView(self, scene_pos: Any) -> QPointF:
        return scene_pos


class FakeLabel:
    def __init__(self) -> None:
        self.text = ""

    def setText(self, text: str) -> None:
        self.text = text


class FakeViewer:
    """Recording stand-in for every hook the controller touches."""

    def __init__(self, kind: str = "diameter") -> None:
        self._view = FakeView()
        self._current_state: Any = None
        self._comparison_state = _ComparisonState(kind=kind, frame_index=3)
        self._stored_linear_measurements: dict[tuple[str, int], LinearMeasurement] = {}
        self._measurement_label = FakeLabel()
        self._vessel_measurement_mode = False
        self._tenth_mm_precision = True
        self._length_display_unit = "mm"
        self._linear_caliper_start: Any = None
        self._linear_caliper_active = False
        self.mm_calls: list[str] = []
        self.calls: list[str] = []
        self.mm_result = 12.0

    def current_instance_uid(self) -> str:
        return "uid-1"

    def _compare_mm_length(self, label: str, start: Any, end: Any) -> float:
        self.mm_calls.append(label)
        return self.mm_result

    def _update_linear_caliper_preview(self, start: Any, end: Any) -> None:
        self.calls.append("preview")

    def _render_persistent_linear_calipers(self) -> None:
        self.calls.append("render")

    def _refresh_frame_overlays(self, *args: Any, **kw: Any) -> None:
        self.calls.append("overlays")

    def _emit_stored_linear_measurements(self) -> None:
        self.calls.append("emit")

    def _clear_linear_caliper_graphics(self) -> None:
        self.calls.append("clear_graphics")

    def start_generic_area_contour(self) -> bool:
        self.calls.append("rearm_area")
        return True

    def _effective_pixel_spacing(self) -> tuple[Any, bool]:
        return self._spacing, self._spacing_calibrated

    _spacing: Any = (0.1, 0.1)
    _spacing_calibrated = True

    def map_scene(self, x: float, y: float) -> Any:
        return QPointF(x, y)


def press(owner: FakeViewer, controller: ComparisonPressController, x: float, y: float) -> bool:
    ev = SimpleNamespace(
        button=lambda: Qt.MouseButton.LeftButton,
        scenePos=lambda: QPointF(x, y),
    )
    return controller.handle_diameter_press(ev)


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


@pytest.fixture()
def controller(owner: FakeViewer) -> ComparisonPressController:
    return ComparisonPressController(owner)


@pytest.fixture()
def calibrated(monkeypatch: pytest.MonkeyPatch):
    """Script ``spacing_for_points`` for the area paths inside the module."""

    def install(scale: float = 0.1, ok: bool = True) -> None:
        monkeypatch.setattr(cp, "spacing_for_points", lambda state, points: ((scale, scale), ok))

    return install


# ── diameter press flow ──────────────────────────────────────────────


def test_non_left_button_is_ignored(controller: ComparisonPressController) -> None:
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.RightButton)
    assert controller.handle_diameter_press(ev) is False


def test_four_click_flow_writes_widths_and_percent(owner: FakeViewer, controller: ComparisonPressController) -> None:
    assert press(owner, controller, 1.0, 1.0) is True
    assert owner._comparison_state.segment1_start == (1.0, 1.0)
    assert owner._measurement_label.text == tr_local("viewer.dcmp_click_end")
    assert press(owner, controller, 4.0, 1.0) is True
    assert owner._stored_linear_measurements[("D1", 3)].millimeter_length == 12.0
    assert owner._measurement_label.text == tr_local("viewer.dcmp_second_start")
    assert press(owner, controller, 4.0, 5.0) is True
    assert press(owner, controller, 8.0, 5.0) is True
    assert owner._stored_linear_measurements[("D2", 3)].millimeter_length == 12.0
    # smaller over larger for the generic tool: 12 / 12 -> 100%
    assert owner._stored_linear_measurements[("%D", 3)].millimeter_length == pytest.approx(100.0)
    # emit/render happen on the two store steps (clicks 2 and 4).
    assert owner.calls.count("emit") == 2
    assert owner.calls.count("render") == 2
    assert owner._linear_caliper_active is False
    assert "100" in owner._measurement_label.text


def test_stenosis_variant_writes_stenosis_percent(owner: FakeViewer, controller: ComparisonPressController) -> None:
    owner.mm_result = 3.0
    press(owner, controller, 0.0, 0.0)
    press(owner, controller, 3.0, 0.0)
    owner.mm_result = 4.0
    press(owner, controller, 1.0, 1.0)
    owner._comparison_state.kind = "stenosis_diameter"
    result = press(owner, controller, 5.0, 1.0)
    assert result is True
    assert owner._stored_linear_measurements[("%D", 3)].millimeter_length == pytest.approx(25.0)
    assert "25%" in owner._measurement_label.text


def test_ar_jet_direction_keeps_jet_over_lvot(controller: ComparisonPressController, owner: FakeViewer) -> None:
    owner._comparison_state.kind = "ar_jet_diameter"
    owner.mm_result = 1.0
    press(owner, controller, 0.0, 0.0)
    press(owner, controller, 1.0, 0.0)
    owner.mm_result = 4.0
    press(owner, controller, 2.0, 0.0)
    press(owner, controller, 6.0, 0.0)
    # jet 1 / LVOT 4 -> 25 %, not min/max (which would also give 25 here, so
    # use an asymmetric order check on the labels instead)
    assert owner._stored_linear_measurements[("AR Jet D1", 3)].millimeter_length == 1.0
    assert owner._stored_linear_measurements[("LVOTd", 3)].millimeter_length == 4.0
    assert owner._stored_linear_measurements[("AR Jet %D", 3)].millimeter_length == pytest.approx(25.0)


def test_no_scene_pos_falls_back_to_map_view_event(
    owner: FakeViewer, controller: ComparisonPressController, monkeypatch: pytest.MonkeyPatch
) -> None:
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.LeftButton)
    owner._map_view_event = lambda ev: (7.0, 7.0)  # type: ignore[method-assign]
    assert controller.handle_diameter_press(ev) is True
    assert owner._comparison_state.segment1_start == (7.0, 7.0)


def test_unmappable_click_is_rejected(owner: FakeViewer, controller: ComparisonPressController) -> None:
    owner._map_view_event = lambda ev: None  # type: ignore[method-assign]
    ev = SimpleNamespace(button=lambda: Qt.MouseButton.LeftButton)
    assert controller.handle_diameter_press(ev) is False


# ── area contour flow ────────────────────────────────────────────────


def area_contour(side: float = 100.0, frame: int | None = 3) -> Contour:
    return Contour(
        phase="ES",
        chamber="AREA",
        points=[(0.0, 0.0), (side, 0.0), (side, side), (0.0, side)],
        frame_index=frame,
    )


def test_area_flow_uncalibrated_shows_hint(
    owner: FakeViewer, controller: ComparisonPressController, calibrated
) -> None:
    owner._comparison_state.kind = "area"
    calibrated(ok=False)
    controller.handle_area_contour(area_contour())
    assert owner._measurement_label.text == tr_local("viewer.acmp_need_calibration")
    assert owner._stored_linear_measurements == {}


def test_area_flow_invalid_polygon_shows_hint(
    owner: FakeViewer, controller: ComparisonPressController, calibrated
) -> None:
    owner._comparison_state.kind = "area"
    calibrated()
    controller.handle_area_contour(Contour(phase="ES", chamber="AREA", points=[], frame_index=3))
    assert owner._measurement_label.text == tr_local("viewer.acmp_need_calibration")


def test_area_two_contour_flow(owner: FakeViewer, controller: ComparisonPressController, calibrated) -> None:
    owner._comparison_state.kind = "area"
    calibrated()
    controller.handle_area_contour(area_contour(side=100.0))  # 1.0 cm²
    assert owner._stored_linear_measurements[("S1", 3)].millimeter_length == pytest.approx(1.0)
    assert owner._measurement_label.text == tr_local("viewer.acmp_second_start")
    assert "rearm_area" in owner.calls
    # The saved state survives the re-arm.
    assert owner._comparison_state.contour1_area_cm2 == pytest.approx(1.0)
    controller.handle_area_contour(area_contour(side=50.0))  # 0.25 cm²
    assert owner._stored_linear_measurements[("S2", 3)].millimeter_length == pytest.approx(0.25)
    # smaller over larger
    assert owner._stored_linear_measurements[("%S", 3)].millimeter_length == pytest.approx(25.0)
    assert "25" in owner._measurement_label.text


def test_stenosis_area_flow(owner: FakeViewer, controller: ComparisonPressController) -> None:
    owner._comparison_state.kind = "stenosis_area"
    controller.handle_stenosis_area_contour(area_contour(side=100.0))
    controller.handle_stenosis_area_contour(area_contour(side=50.0))
    assert owner._stored_linear_measurements[("%S", 3)].millimeter_length == pytest.approx(75.0)
    assert "75" in owner._measurement_label.text


def test_stenosis_area_without_calibration_shows_hint(owner: FakeViewer, controller: ComparisonPressController) -> None:
    owner._comparison_state.kind = "stenosis_area"
    owner._spacing = None
    controller.handle_stenosis_area_contour(area_contour())
    assert owner._measurement_label.text == tr_local("viewer.stenosis_a_need_calibration")


def test_foreign_kind_is_ignored(owner: FakeViewer, controller: ComparisonPressController) -> None:
    controller.handle_area_contour(area_contour())
    assert owner._stored_linear_measurements == {}
    assert owner.calls == []


# ── overlay builders ─────────────────────────────────────────────────


def test_build_comparison_d_overlay_guards_and_result() -> None:
    assert build_comparison_d_overlay(_ComparisonState(kind="diameter"), "mm") == ""
    state = _ComparisonState(
        kind="diameter",
        segment1_start=(0.0, 0.0),
        segment1_end=(1.0, 0.0),
        segment1_mm=2.0,
        segment2_start=(2.0, 0.0),
        segment2_end=(3.0, 0.0),
        segment2_mm=4.0,
    )
    text = build_comparison_d_overlay(state, "mm")
    assert "50" in text  # smaller over larger
    assert (
        build_comparison_d_overlay(
            _ComparisonState(kind="diameter", segment1_mm=0.0, segment1_end=(1.0, 0.0), segment2_mm=0.0),
            "mm",
        )
        == ""
    )


def test_build_stenosis_diameter_overlay_percent_placeholder() -> None:
    state = _ComparisonState(
        kind="stenosis_diameter",
        segment1_end=(1.0, 0.0),
        segment1_mm=0.0,
        segment2_end=(2.0, 0.0),
        segment2_mm=0.0,
    )
    assert build_stenosis_diameter_overlay(state, "mm", False) == ""
    state = _ComparisonState(
        kind="stenosis_diameter",
        segment1_end=(1.0, 0.0),
        segment1_mm=1.0,
        segment2_end=(2.0, 0.0),
        segment2_mm=4.0,
    )
    text = build_stenosis_diameter_overlay(state, "mm", False)
    assert "75" in text


def tr_local(key: str) -> str:
    """The real registry string, so prompt assertions track translations."""
    from echo_personal_tool.application.localization import tr

    return tr(key)
