"""Unit tests for the label-picker offering seam.

``label_offer`` decides whether the picker is offered and opens it for
the three target kinds (traced planimeter polygon, stored caliper,
committed VTI trace), plus the shared context/mapping helpers.  These
tests use a recording fake owner, so the gating matrix, the value-text
computation, the anchor choice and the offer payloads stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QPointF

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.calculations.planimeter import (
    GENERIC_AREA_CHAMBER,
    GENERIC_VOLUME_CHAMBER,
)
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.viewer import label_offer as lo
from echo_personal_tool.presentation.viewer.label_offer import (
    map_image_point_to_viewer,
    on_doppler_trace_committed,
    open_for_caliper,
    open_for_contour,
    resolve_label_picker_context,
    should_show_label_picker,
)


class FakePicker:
    def __init__(self) -> None:
        self.enabled = True
        self.offers: list[dict[str, Any]] = []
        self.context_defaults: list[str] = []

    def offer(self, **kw: Any) -> None:
        self.offers.append(kw)

    def resolve_context(self, default: str) -> str:
        self.context_defaults.append(default)
        return f"resolved:{default}"


class FakeSignal:
    pass


class FakeView:
    def __init__(self) -> None:
        self.raise_on_map = False

    def mapViewToScene(self, point: Any) -> Any:
        if self.raise_on_map:
            raise RuntimeError("no view")
        return point


class FakeGraphics:
    def mapFromScene(self, point: Any) -> Any:
        return point

    def mapTo(self, parent: Any, point: Any) -> Any:
        return point


class FakeMapping:
    def __init__(self) -> None:
        self.calls: list[tuple[float, float]] = []

    def x_from_time_ms(self, t: float) -> float:
        return t / 2.0

    def y_from_velocity_cm_s(self, v: float) -> float:
        return v * 2.0


class FakeOverlay:
    def __init__(self) -> None:
        self.mapping = FakeMapping()

    def axis_mapping(self) -> FakeMapping:
        return self.mapping


class FakeDoppler:
    def __init__(self) -> None:
        self.overlay = FakeOverlay()
        self.is_context_value = False
        self.calibration_state: Any = None
        self.metrics: Any = None

    def is_context(self) -> bool:
        return self.is_context_value

    def last_committed_metrics(self) -> Any:
        return self.metrics


class FakeMMode:
    def __init__(self) -> None:
        self.calibrated = False

    def is_calibrated(self) -> bool:
        return self.calibrated


class FakeViewer:
    """Recording stand-in for every hook the module touches."""

    def __init__(self) -> None:
        self.label_picker_owner = FakePicker()
        self._vessel_measurement_mode = False
        self._protocol_active = False
        self._cardiac_context = True
        self.mmode = FakeMMode()
        self.doppler = FakeDoppler()
        self._view = FakeView()
        self._graphics = FakeGraphics()
        self._current_state: Any = object()
        self._content_geometry = "GEOM"
        self.width_value = 800.0
        self.height_value = 600.0

    def is_protocol_active(self) -> bool:
        return self._protocol_active

    def is_cardiac_context(self) -> bool:
        return self._cardiac_context

    def width(self) -> float:
        return self.width_value

    def height(self) -> float:
        return self.height_value

    def _graphics_content_geometry(self) -> Any:
        return self._content_geometry


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


@pytest.fixture()
def spacing(monkeypatch: pytest.MonkeyPatch):
    """Script ``spacing_for_points`` for the contour value computation."""

    def install(scale: float = 0.1, ok: bool = True) -> None:
        monkeypatch.setattr(lo, "spacing_for_points", lambda state, points: ((scale, scale), ok))

    return install


@pytest.fixture()
def areas(monkeypatch: pytest.MonkeyPatch):
    """Script the polygon value functions."""

    def install(area: Any = None, volume: Any = None) -> None:
        monkeypatch.setattr(lo, "closed_polygon_area_cm2", lambda contour, spacing: area)
        monkeypatch.setattr(lo, "closed_polygon_volume_ml", lambda contour, spacing: volume)

    return install


# ── should_show ──────────────────────────────────────────────────────


def test_should_show_gating_matrix(owner: FakeViewer) -> None:
    assert should_show_label_picker(owner) is True
    owner.label_picker_owner.enabled = False
    assert should_show_label_picker(owner) is False
    owner.label_picker_owner.enabled = True
    owner._vessel_measurement_mode = True
    assert should_show_label_picker(owner) is False
    owner._vessel_measurement_mode = False
    owner._protocol_active = True
    assert should_show_label_picker(owner) is False
    owner._protocol_active = False
    owner._cardiac_context = False
    assert should_show_label_picker(owner) is False


# ── resolve context ──────────────────────────────────────────────────


def test_resolve_context_prefers_doppler_measurement(owner: FakeViewer) -> None:
    assert resolve_label_picker_context(owner, doppler_measurement=True) == "resolved:doppler"
    assert owner.label_picker_owner.context_defaults == ["doppler"]


def test_resolve_context_mmode_calibrated(owner: FakeViewer) -> None:
    owner.mmode.calibrated = True
    assert resolve_label_picker_context(owner) == "resolved:m"


def test_resolve_context_doppler_without_roi(owner: FakeViewer) -> None:
    owner.doppler.is_context_value = True
    assert resolve_label_picker_context(owner) == "resolved:doppler"
    owner.doppler.calibration_state = SimpleNamespace(roi=(1, 2, 3, 4))
    assert resolve_label_picker_context(owner) == "resolved:2d"


def test_resolve_context_default_2d(owner: FakeViewer) -> None:
    assert resolve_label_picker_context(owner) == "resolved:2d"


# ── map_image_point ──────────────────────────────────────────────────


def test_map_image_point_maps_through_scene(owner: FakeViewer) -> None:
    result = map_image_point_to_viewer(owner, (12.5, 30.5))
    assert not isinstance(result, QPointF)
    assert (result.x(), result.y()) == (12, 30)


def test_map_image_point_falls_back_on_error(owner: FakeViewer) -> None:
    owner._view.raise_on_map = True
    result = map_image_point_to_viewer(owner, (12.9, 30.9))
    assert not isinstance(result, QPointF)
    assert (result.x(), result.y()) == (12, 30)


# ── open_for_contour ─────────────────────────────────────────────────


def test_open_for_contour_ignores_cardiac_chambers(owner: FakeViewer) -> None:
    open_for_contour(owner, Contour(phase="ED", chamber="LV", points=[(1.0, 1.0)]))
    assert owner.label_picker_owner.offers == []


def test_open_for_contour_disabled_or_protocol(owner: FakeViewer, spacing: Any) -> None:
    contour = Contour(phase="ED", chamber=GENERIC_AREA_CHAMBER, points=[(1.0, 1.0), (2.0, 2.0)])
    owner.label_picker_owner.enabled = False
    open_for_contour(owner, contour)
    owner.label_picker_owner.enabled = True
    owner._protocol_active = True
    open_for_contour(owner, contour)
    assert owner.label_picker_owner.offers == []


def test_open_for_contour_area_with_value(
    owner: FakeViewer, spacing: Any, areas: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "echo_personal_tool.presentation.label_picker.PICKER_CONTEXT_PLANIMETER", "planimeter", raising=False
    )
    spacing()
    areas(area=1.25)
    contour = Contour(phase="ED", chamber=GENERIC_AREA_CHAMBER, points=[(1.0, 1.0), (2.0, 2.0), (3.0, 3.0)])
    open_for_contour(owner, contour)
    assert len(owner.label_picker_owner.offers) == 1
    offer = owner.label_picker_owner.offers[0]
    assert offer["target"][0] == "contour"
    assert offer["target"][1].startswith("legacy:")  # no measurement_id yet
    assert offer["value_text"].endswith(tr("unit.cm2"))
    assert "1.25" in offer["value_text"]
    assert offer["bounds"] == "GEOM"
    assert offer["allow_free_text"] is False


def test_open_for_contour_volume_chamber(owner: FakeViewer, spacing: Any, areas: Any) -> None:
    spacing()
    areas(volume=42.0)
    contour = Contour(phase="ED", chamber=GENERIC_VOLUME_CHAMBER, points=[(1.0, 1.0)])
    open_for_contour(owner, contour)
    offer = owner.label_picker_owner.offers[0]
    assert offer["value_text"].endswith(tr("unit.ml"))
    assert "42" in offer["value_text"]


def test_open_for_contour_uncalibrated_no_value(owner: FakeViewer, spacing: Any, areas: Any) -> None:
    spacing(ok=False)
    areas(area=1.25)
    contour = Contour(phase="ED", chamber=GENERIC_AREA_CHAMBER, points=[(1.0, 1.0)])
    open_for_contour(owner, contour)
    assert owner.label_picker_owner.offers[0]["value_text"] == ""


def test_open_for_contour_anchor_defaults(owner: FakeViewer, spacing: Any, areas: Any) -> None:
    spacing()
    areas(area=None)
    points = [(1.0, 1.0), (2.0, 2.0), (3.0, 4.0)]
    contour = Contour(phase="ED", chamber=GENERIC_AREA_CHAMBER, points=list(points))
    open_for_contour(owner, contour)
    assert owner.label_picker_owner.offers[0]["anchor"] == QPointF(3.0, 4.0)
    empty = Contour(phase="ED", chamber=GENERIC_AREA_CHAMBER, points=[])
    open_for_contour(owner, empty)
    assert owner.label_picker_owner.offers[1]["anchor"] == QPointF(400.0, 300.0)


def test_open_for_contour_explicit_anchor_and_free_text(owner: FakeViewer, spacing: Any, areas: Any) -> None:
    spacing()
    areas(area=None)
    contour = Contour(phase="ED", chamber=GENERIC_AREA_CHAMBER, points=[(1.0, 1.0)])
    open_for_contour(owner, contour, anchor_point=(5.0, 6.0), allow_free_text=True)
    offer = owner.label_picker_owner.offers[0]
    assert offer["anchor"] == QPointF(5.0, 6.0)
    assert offer["allow_free_text"] is True


# ── open_for_caliper ─────────────────────────────────────────────────


def test_open_for_caliper_gated_by_should_show(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []
    monkeypatch.setattr(lo, "offer_caliper", lambda *a, **kw: calls.append((a, kw)))
    measurement = LinearMeasurement(label="Dist1", pixel_length=10.0, millimeter_length=1.0, frame_index=2)
    owner.label_picker_owner.enabled = False
    open_for_caliper(owner, ("Dist1", 2), measurement)
    assert calls == []
    owner.label_picker_owner.enabled = True
    open_for_caliper(owner, ("Dist1", 2), measurement, anchor_point=(1.0, 2.0), allow_free_text=True)
    assert calls[0][0] == (owner, ("Dist1", 2), measurement)
    assert calls[0][1] == {"anchor_point": (1.0, 2.0), "allow_free_text": True}


# ── on_doppler_trace_committed ───────────────────────────────────────


def test_trace_committed_ignores_non_vti(owner: FakeViewer) -> None:
    on_doppler_trace_committed(owner, SimpleNamespace(label="MV"))
    assert owner.label_picker_owner.offers == []


def test_trace_committed_gated_by_should_show(owner: FakeViewer) -> None:
    owner.label_picker_owner.enabled = False
    on_doppler_trace_committed(owner, SimpleNamespace(label="VTI", measurement_id="t-1"))
    assert owner.label_picker_owner.offers == []


def test_trace_committed_offers_with_anchor_from_points(owner: FakeViewer) -> None:
    owner.doppler.metrics = SimpleNamespace(vti_cm=4.2)
    trace = SimpleNamespace(label="VTI", measurement_id="t-7", points=[(100.0, 1.0), (200.0, 0.5)])
    on_doppler_trace_committed(owner, trace)
    offer = owner.label_picker_owner.offers[0]
    assert offer["target"] == ("trace", "t-7")
    assert offer["context"] == "doppler"
    from echo_personal_tool.domain.measurement_catalog import format_measurement as _fmt

    assert offer["value_text"] == f"{_fmt('doppler.vti', 4.2, 'cm')} {tr('unit.cm')}"
    assert offer["anchor"] == QPointF(100.0, 1.0)
    assert offer["bounds"] == "GEOM"


def test_trace_committed_without_points_centers_and_no_value(owner: FakeViewer) -> None:
    trace = SimpleNamespace(label="VTI", measurement_id="", points=())
    on_doppler_trace_committed(owner, trace)
    offer = owner.label_picker_owner.offers[0]
    assert offer["target"] == ("trace", "")
    assert offer["value_text"] == ""
    assert offer["anchor"] == QPointF(400.0, 300.0)
