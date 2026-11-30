"""Unit tests for starting a contour draw (seam 39).

``presentation.viewer.contour_start`` arms the drawing state: the freehand
trace, the landmark/polygon draw and the generic planimeter starters.  The
fake viewer serves a frame, records the plot item and every prompt; the
pg.PlotDataItem runs against a QApplication (module fixture).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.viewer.contour_start import (
    start_closed_contour,
    start_contour_drawing,
    start_generic_area_contour,
    start_generic_volume_contour,
    start_model_contour,
    start_trace_contour,
)

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _qapp():
    """pg.PlotDataItem constructs Qt objects: an app must exist."""
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


class FakeContourState:
    def __init__(self) -> None:
        self.mode_active = False
        self.mode_kind = ""
        self.stage = ""
        self.active_view = ""
        self.active_phase: str | None = "ED"
        self.active_chamber = "LV"
        self.active_mitral_septal: tuple | None = (9, 9)
        self.active_mitral_annulus: tuple | None = (9, 9)
        self.active_apex_landmark: tuple | None = (9, 9)
        self.active_arc_points: list = [(9, 9)]
        self.freehand_points: list = [(9, 9)]
        self.freehand_recording = False
        self.freehand_open_arc = False
        self.area_tool_mode = "click"
        self.clicks = []

    def reset_clicks(self) -> None:
        self.clicks.append("reset")


class FakeViewer:
    def __init__(self) -> None:
        self.contour_state = FakeContourState()
        self._current_frame = "frame"
        self._active_contour_item = None
        self._contour_pen_manual = SimpleNamespace(color=lambda: "#fff")
        self._contour_pen_model = SimpleNamespace(color=lambda: "#0f0")
        self.cancelled = 0
        self.added: list = []
        self.hover_cleared = 0
        self.pickable_calls: list[bool] = []
        self.prompts: list[str] = []
        self._view = SimpleNamespace(addItem=self.added.append)
        self._measurement_label = SimpleNamespace(setText=self.prompts.append)
        self._view_metrics = (10.0, 100.0)

    def cancel_active_tool(self) -> None:
        self.cancelled += 1

    def _resolve_contour_phase(self) -> str:
        return "ES"

    def _clear_contour_hover(self) -> None:
        self.hover_cleared += 1

    def _set_contour_nodes_pickable(self, flag: bool) -> None:
        self.pickable_calls.append(flag)


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_a_trace_needs_a_frame(owner: FakeViewer) -> None:
    owner._current_frame = None
    assert start_trace_contour(owner) is False
    assert owner.cancelled == 0


def test_a_second_trace_while_one_is_active_is_refused(owner: FakeViewer) -> None:
    assert start_trace_contour(owner) is True
    assert start_trace_contour(owner) is False
    assert owner.cancelled == 1


def test_the_trace_arms_the_freehand_state(owner: FakeViewer) -> None:
    assert start_trace_contour(owner) is True
    state = owner.contour_state
    assert state.mode_kind == "manual"
    assert state.stage == "trace"
    assert state.freehand_recording is True
    assert state.freehand_open_arc is True
    assert state.active_mitral_annulus is None
    assert state.active_arc_points == []
    assert state.clicks == ["reset"]


def test_the_trace_resolves_the_phase_when_unset(owner: FakeViewer) -> None:
    owner.contour_state.active_phase = None
    start_trace_contour(owner)
    assert owner.contour_state.active_phase == "ES"


def test_the_trace_creates_one_line_item(owner: FakeViewer) -> None:
    start_trace_contour(owner)
    assert len(owner.added) == 1
    assert owner._active_contour_item.zValue() == 20
    assert owner.pickable_calls == [False]
    assert owner.hover_cleared == 1


def test_the_trace_prompt_names_the_lv_chamber(owner: FakeViewer) -> None:
    start_trace_contour(owner, chamber="LV")
    assert len(owner.prompts) == 1
    assert "enter" in owner.prompts[0].lower() and "обводка" in owner.prompts[0].lower()


def test_the_trace_prompt_falls_back_to_the_atria(owner: FakeViewer) -> None:
    start_trace_contour(owner, chamber="XX")
    assert len(owner.prompts) == 1


def test_start_contour_drawing_arms_the_landmark_stage(owner: FakeViewer) -> None:
    assert start_contour_drawing(owner, mode_kind="manual", pen=owner._contour_pen_manual) is True
    state = owner.contour_state
    assert state.mode_kind == "manual"
    assert state.stage == "ma_septal"
    assert state.freehand_open_arc is False
    assert state.freehand_recording is False
    assert len(owner.added) == 1


def test_the_closed_mode_arms_the_polygon_stage(owner: FakeViewer) -> None:
    start_contour_drawing(owner, mode_kind="closed", pen=owner._contour_pen_manual)
    assert owner.contour_state.stage == "polygon"


def test_the_model_starter_uses_the_model_pen_field(owner: FakeViewer) -> None:
    assert start_model_contour(owner) is True
    assert owner.contour_state.mode_kind == "model"


def test_the_closed_starter_keeps_the_manual_pen(owner: FakeViewer) -> None:
    assert start_closed_contour(owner, chamber="LA") is True
    assert owner.contour_state.active_chamber == "LA"
    assert owner.contour_state.mode_kind == "closed"


def test_the_generic_area_starter_names_the_chamber(owner: FakeViewer) -> None:
    assert start_generic_area_contour(owner) is True
    assert owner.contour_state.active_chamber == "AREA"
    assert owner.contour_state.active_phase == "GEN"
    assert owner.contour_state.stage == "polygon"
    assert len(owner.prompts) == 1


def test_the_generic_area_starter_arms_freehand_in_that_mode(owner: FakeViewer) -> None:
    owner.contour_state.area_tool_mode = "freehand"
    start_generic_area_contour(owner)
    assert owner.contour_state.freehand_recording is True
    assert owner.contour_state.freehand_points == []


def test_the_generic_volume_starter_names_the_chamber(owner: FakeViewer) -> None:
    assert start_generic_volume_contour(owner) is True
    assert owner.contour_state.active_chamber == "VOL"
    assert len(owner.prompts) == 1


def test_a_refused_draw_skips_the_prompt(owner: FakeViewer) -> None:
    owner._active_contour_item = object()
    assert start_generic_area_contour(owner) is False
    assert owner.prompts == []
    assert owner.cancelled == 0


def test_the_view_is_stored_on_the_state(owner: FakeViewer) -> None:
    start_closed_contour(owner, view="A2C")
    assert owner.contour_state.active_view == "A2C"


class TraceDispatchViewer(FakeViewer):
    """Adds the trace-policy probe and the frame-overlay sink."""

    def __init__(self, *, trace_chambers: set[str] | None = None) -> None:
        super().__init__()
        self._trace_chambers = trace_chambers if trace_chambers is not None else {"LV", "LA"}
        self.overlays: list[str] = []

    def _trace_enabled_for(self, chamber: str) -> bool:
        return chamber.upper() in self._trace_chambers

    def append_frame_overlay(self, text: str) -> None:
        self.overlays.append(text)


def test_start_contour_prefers_the_trace_for_enabled_chambers() -> None:
    from echo_personal_tool.presentation.viewer.contour_start import start_contour

    owner = TraceDispatchViewer()
    assert start_contour(owner, chamber="LV") is True
    assert owner.contour_state.stage == "trace"
    assert owner.contour_state.freehand_recording is True


def test_start_contour_falls_back_to_landmarks_for_other_chambers() -> None:
    from echo_personal_tool.presentation.viewer.contour_start import start_contour

    owner = TraceDispatchViewer(trace_chambers={"LV"})
    assert start_contour(owner, chamber="RA") is True
    assert owner.contour_state.stage == "ma_septal"
    assert owner.contour_state.freehand_recording is False


def test_force_landmarks_overrides_the_trace_policy() -> None:
    from echo_personal_tool.presentation.viewer.contour_start import start_contour

    owner = TraceDispatchViewer()  # LV is trace-enabled
    assert start_contour(owner, chamber="LV", force_landmarks=True) is True
    assert owner.contour_state.stage == "ma_septal"


def test_the_atrial_area_length_starter_appends_the_lal_hint() -> None:
    from echo_personal_tool.presentation.viewer.contour_start import start_atrial_area_length_contour

    owner = TraceDispatchViewer()
    assert start_atrial_area_length_contour(owner, chamber="LA", view="A4C") is True
    assert owner.contour_state.stage == "polygon"
    assert owner.contour_state.active_chamber == "LA"
    assert owner.contour_state.active_phase == "ES"
    assert owner.overlays == ["LA area-length A4C: closed contour, then LAL caliper"]


def test_the_ra_area_length_starter_names_the_ra_caliper() -> None:
    from echo_personal_tool.presentation.viewer.contour_start import start_atrial_area_length_contour

    owner = TraceDispatchViewer()
    assert start_atrial_area_length_contour(owner, chamber="RA") is True
    assert owner.overlays == ["RA area-length A4C: closed contour, then RA caliper"]


def test_a_refused_area_length_start_appends_nothing() -> None:
    from echo_personal_tool.presentation.viewer.contour_start import start_atrial_area_length_contour

    owner = TraceDispatchViewer()
    owner._active_contour_item = object()  # draw already active → refused
    assert start_atrial_area_length_contour(owner, chamber="LA") is False
    assert owner.overlays == []
