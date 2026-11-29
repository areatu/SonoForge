"""Unit tests for the vessel tool flow seam.

``vessel_tools.VesselToolsController`` drives the vessel-mode Doppler
measurements against the owner: mode override, PSV arming, the
auto-trace envelope with its weak-signal retry, the preset re-trace,
cycle averaging with the selection hint and the accept/clear
round-trip.  These tests use a recording fake owner with a stub
``doppler`` facade and a scripted envelope extractor, so the retry
order, the prompt sequence and the emitted ``VesselMeasurement`` stay
pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QRect

from echo_personal_tool.application.localization import tr, tr_plural
from echo_personal_tool.domain.models.vessel_measurement import VesselMeasurement
from echo_personal_tool.keyboard_shortcuts import shortcut_label
from echo_personal_tool.presentation.viewer.vessel_tools import (
    VesselToolsController,
    auto_trace_envelope,
)


class FakeLabel:
    def __init__(self) -> None:
        self.text = ""
        self.visible = False

    def setText(self, text: str) -> None:
        self.text = text

    def show(self) -> None:
        self.visible = True

    def hide(self) -> None:
        self.visible = False


class FakeGraphicsView:
    def geometry(self) -> QRect:
        return QRect(0, 0, 800, 600)

    def screen(self) -> None:
        return None


class FakeSensitivity:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.moved: list[tuple[int, int]] = []

    def width(self) -> int:
        return 200

    def height(self) -> int:
        return 100

    def show(self) -> None:
        self.calls.append("show")

    def hide(self) -> None:
        self.calls.append("hide")

    def set_preset(self, preset: str) -> None:
        self.calls.append(f"preset:{preset}")

    def move(self, x: int, y: int) -> None:
        self.moved.append((x, y))


class FakeOverlay:
    """Every result is scriptable; every interaction is recorded."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.auto_trace_result: Any = None
        self.averaged_result: Any = None
        self.values: Any = None
        self.metrics: Any = None
        self.status = "none"
        self.cycle_selection_active = False
        self.candidate: Any = None
        self.cycle_index = 0
        self.cycle_count = 0
        self.cycle_source: Any = "manual"
        self.averaged_cycles = 1

    def set_vessel_mode(self) -> None:
        self.calls.append("set_mode")

    def apply_auto_trace(self, envelope: Any, *, cycles: Any) -> Any:
        self.calls.append("apply_auto")
        return self.auto_trace_result

    def apply_averaged_vessel(self, envelope: Any, *, cycles: Any) -> Any:
        self.calls.append("apply_avg")
        return self.averaged_result

    def vessel_averaged_cycles(self) -> int:
        return self.averaged_cycles

    def vessel_cycle_selection_active(self) -> bool:
        return self.cycle_selection_active

    def vessel_cycle_candidate(self) -> Any:
        return self.candidate

    def vessel_cycle_index(self) -> int:
        return self.cycle_index

    def vessel_cycle_count(self) -> int:
        return self.cycle_count

    def get_vessel_values(self) -> Any:
        return self.values

    def get_vessel_metrics(self) -> Any:
        return self.metrics

    def vessel_cycle_source(self) -> Any:
        return self.cycle_source

    def clear_vessel(self) -> None:
        self.calls.append("clear")
        self.status = "none"

    def vessel_status(self) -> str:
        return self.status


class FakeDoppler:
    def __init__(self) -> None:
        self.overlay = FakeOverlay()
        self.velocity_calibrated = True
        self.state: Any = None
        self.extract_result: Any = None
        self.cycles_result: Any = []
        self.calls: list[str] = []

    def sync_manual_calibration_hint(self) -> None:
        self.calls.append("sync_hint")

    def is_velocity_calibrated(self) -> bool:
        return self.velocity_calibrated

    def get_calibration_state(self) -> Any:
        return self.state

    def cardiac_cycles(self, envelope: Any) -> Any:
        self.calls.append("cycles")
        return self.cycles_result

    def extract_envelope(self) -> Any:
        return self.extract_result


class FakeSignal:
    def __init__(self, sink: list[Any]) -> None:
        self._sink = sink

    def emit(self, value: Any) -> None:
        self._sink.append(value)


class FakeViewer:
    """Recording stand-in for every hook the controller touches."""

    def __init__(self) -> None:
        self._vessel_measurement_mode = False
        self._current_frame: Any = object()
        self._measurement_label = FakeLabel()
        self._vessel_site_label = ""
        self._vessel_direction: str | None = None
        self._vessel_current_preset = "normal"
        self._vessel_sensitivity = FakeSensitivity()
        self._graphics = FakeGraphicsView()
        self.doppler = FakeDoppler()
        self._spacing_calibrated = True
        self._vessel_available = True
        self.accepted: list[Any] = []
        self.hints: list[str] = []
        self.cancelled = 0
        self.vessel_accept_requested = FakeSignal(self.accepted)

    def is_vessel_available(self) -> bool:
        return self._vessel_available

    def _show_vessel_sensitivity_overlay(self) -> None:
        self._vessel_sensitivity.show()
        VesselToolsController(self).position_sensitivity_overlay()

    def _update_vessel_cycle_selection_label(self) -> None:
        VesselToolsController(self).update_cycle_selection_label()

    def _effective_pixel_spacing(self) -> tuple[Any, bool]:
        return (0.1, 0.1), self._spacing_calibrated

    def set_hint(self, text: str) -> None:
        self.hints.append(text)

    def cancel_active_tool(self) -> None:
        self.cancelled += 1

    def current_instance_uid(self) -> str | None:
        return "uid-1"

    def _current_frame_index(self) -> int:
        return 7


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


@pytest.fixture()
def controller(owner: FakeViewer) -> VesselToolsController:
    return VesselToolsController(owner)


@pytest.fixture()
def doppler_state() -> SimpleNamespace:
    return SimpleNamespace(roi=(10, 10, 200, 120), baseline_y_px=100)


@pytest.fixture()
def extractor(monkeypatch: pytest.MonkeyPatch):
    """Script ``extract_doppler_envelope`` for the whole test module."""

    def install(*results: Any) -> list[Any]:
        calls: list[dict[str, Any]] = []

        def fake(frame: Any, roi: Any, baseline: Any, *, preset: str, force_direction: Any) -> Any:
            calls.append({"preset": preset, "direction": force_direction})
            return results[len(calls) - 1] if len(calls) <= len(results) else results[-1]

        monkeypatch.setattr(
            "echo_personal_tool.domain.services.doppler_envelope.extract_doppler_envelope",
            fake,
        )
        return calls

    return install


# ── auto_trace_envelope (pure) ───────────────────────────────────────


def test_helper_retries_with_low_preset(extractor: Any) -> None:
    calls = extractor(None, [(1.0, 2.0)])
    found = auto_trace_envelope(object(), (1, 2), 100, preset="normal", direction=None, retry_low=True)
    assert found is not None
    envelope, used = found
    assert envelope == [(1.0, 2.0)]
    assert used == "low"
    assert [c["preset"] for c in calls] == ["normal", "low"]


def test_helper_does_not_retry_low_twice(extractor: Any) -> None:
    calls = extractor([])
    assert auto_trace_envelope(object(), (1, 2), 100, preset="low", direction="up", retry_low=True) is None
    assert [c["preset"] for c in calls] == ["low"]


def test_helper_without_retry(extractor: Any) -> None:
    calls = extractor([])
    assert auto_trace_envelope(object(), (1, 2), 100, preset="high", direction=None) is None
    assert len(calls) == 1


def test_helper_passes_direction(extractor: Any) -> None:
    calls = extractor([(3.0, 4.0)])
    found = auto_trace_envelope(object(), (1, 2), 100, preset="normal", direction="down", retry_low=True)
    assert found == ([(3.0, 4.0)], "normal")
    assert calls[0]["direction"] == "down"


# ── mode / availability ──────────────────────────────────────────────


def test_mode_toggle_cancels_and_syncs(controller: VesselToolsController, owner: FakeViewer) -> None:
    controller.set_measurement_mode(True)
    assert owner._vessel_measurement_mode is True
    assert owner.cancelled == 1
    assert owner.doppler.calls == ["sync_hint"]
    controller.set_measurement_mode(True)
    assert owner.cancelled == 1
    controller.set_measurement_mode(False)
    assert owner._vessel_measurement_mode is False
    assert owner.cancelled == 2


def test_calibration_ready_when_mode_off(controller: VesselToolsController, owner: FakeViewer) -> None:
    assert controller.spatial_calibration_ready() is True
    assert owner._measurement_label.text == ""


def test_calibration_ready_when_calibrated(controller: VesselToolsController, owner: FakeViewer) -> None:
    owner._vessel_measurement_mode = True
    assert controller.spatial_calibration_ready() is True


def test_calibration_ready_prompts_when_uncalibrated(controller: VesselToolsController, owner: FakeViewer) -> None:
    owner._vessel_measurement_mode = True
    owner._spacing_calibrated = False
    assert controller.spatial_calibration_ready() is False
    assert owner._measurement_label.text == tr("viewer.vessel_spatial_calibration_required")
    assert owner.hints == [tr("viewer.vessel_spatial_calibration_required")]


def test_is_available_guards(controller: VesselToolsController, owner: FakeViewer) -> None:
    owner._current_frame = None
    assert controller.is_available() is False
    owner._current_frame = object()
    owner.doppler.velocity_calibrated = False
    assert controller.is_available() is False
    owner.doppler.velocity_calibrated = True
    owner.doppler.state = None
    assert controller.is_available() is False
    owner.doppler.state = SimpleNamespace(roi=(1, 2), baseline_y_px=None)
    assert controller.is_available() is False
    owner.doppler.state = SimpleNamespace(roi=(1, 2), baseline_y_px=100)
    assert controller.is_available() is True


# ── start_psv ────────────────────────────────────────────────────────


def test_start_psv_arms_vessel_mode(controller: VesselToolsController, owner: FakeViewer, doppler_state: Any) -> None:
    _armed(owner, doppler_state)
    assert controller.start_psv("ОСА правая") is True
    assert owner._vessel_site_label == "ОСА правая"
    assert owner.doppler.overlay.calls == ["set_mode"]
    assert owner._measurement_label.text == tr("viewer.vessel_psv_prompt")
    assert owner._measurement_label.visible is True
    assert owner.cancelled == 1


def test_start_psv_unavailable(controller: VesselToolsController, owner: FakeViewer) -> None:
    owner._vessel_available = False
    assert controller.start_psv() is False
    assert owner.doppler.overlay.calls == []


# ── start_auto_trace ─────────────────────────────────────────────────


def _armed(owner: FakeViewer, state: SimpleNamespace) -> None:
    owner.doppler.state = state


def test_auto_trace_success(
    controller: VesselToolsController, owner: FakeViewer, extractor: Any, doppler_state: Any
) -> None:
    _armed(owner, doppler_state)
    extractor([(1.0, 2.0)])
    owner.doppler.overlay.auto_trace_result = (0.5, 0.2)
    assert controller.start_auto_trace("normal", direction="up") is True
    assert owner._measurement_label.text == tr("viewer.vessel_auto_trace_done", psv=0.5, edv=0.2)
    assert owner._measurement_label.visible is True
    assert owner._vessel_direction == "up"
    assert owner._vessel_current_preset == "normal"
    assert owner._vessel_sensitivity.calls == ["preset:normal", "show"]
    assert owner._vessel_sensitivity.moved == [(830, 560)]
    assert owner.cancelled == 1
    assert owner.doppler.calls == ["cycles"]


def test_auto_trace_retries_with_low_preset(
    controller: VesselToolsController, owner: FakeViewer, extractor: Any, doppler_state: Any
) -> None:
    _armed(owner, doppler_state)
    extractor([], [(4.0, 5.0)])
    owner.doppler.overlay.auto_trace_result = (0.4, 0.1)
    assert controller.start_auto_trace("normal") is True
    assert owner._vessel_current_preset == "low"
    assert owner._vessel_sensitivity.calls == ["preset:low", "show"]


def test_auto_trace_no_envelope_fails(
    controller: VesselToolsController, owner: FakeViewer, extractor: Any, doppler_state: Any
) -> None:
    _armed(owner, doppler_state)
    extractor([], [])
    assert controller.start_auto_trace() is False
    assert owner._measurement_label.text == tr("viewer.vessel_auto_trace_failed")
    assert owner._measurement_label.visible is True
    assert owner._vessel_sensitivity.calls == []


def test_auto_trace_apply_none_fails(
    controller: VesselToolsController, owner: FakeViewer, extractor: Any, doppler_state: Any
) -> None:
    _armed(owner, doppler_state)
    extractor([(1.0, 2.0)])
    owner.doppler.overlay.auto_trace_result = None
    assert controller.start_auto_trace() is False
    assert owner._measurement_label.text == tr("viewer.vessel_auto_trace_failed")
    assert owner._vessel_direction is None
    assert owner._vessel_sensitivity.calls == []


def test_auto_trace_missing_state_fails(controller: VesselToolsController, owner: FakeViewer) -> None:
    owner.doppler.state = None
    assert controller.start_auto_trace() is False


# ── preset re-trace ──────────────────────────────────────────────────


def test_preset_changed_updates_label(
    controller: VesselToolsController, owner: FakeViewer, extractor: Any, doppler_state: Any
) -> None:
    _armed(owner, doppler_state)
    extractor([(2.0, 3.0)])
    owner.doppler.overlay.auto_trace_result = (0.4, 0.1)
    controller.on_preset_changed("high")
    assert owner._vessel_current_preset == "high"
    assert owner._measurement_label.text == tr("viewer.vessel_auto_trace_done", psv=0.4, edv=0.1)


def test_preset_changed_never_retries(
    controller: VesselToolsController, owner: FakeViewer, extractor: Any, doppler_state: Any
) -> None:
    _armed(owner, doppler_state)
    calls = extractor([])
    controller.on_preset_changed("high")
    assert len(calls) == 1
    assert owner._measurement_label.text == ""
    assert owner._vessel_current_preset == "high"


# ── cycle averaging ──────────────────────────────────────────────────


def test_average_cycles_success(controller: VesselToolsController, owner: FakeViewer, doppler_state: Any) -> None:
    _armed(owner, doppler_state)
    owner.doppler.extract_result = [(1.0, 2.0), (3.0, 4.0)]
    owner.doppler.overlay.averaged_result = (0.5, 0.2)
    owner.doppler.overlay.averaged_cycles = 2
    assert controller.average_cycles() is True
    assert owner._measurement_label.text == tr_plural("viewer.vessel_average_done", 2, psv=0.5, edv=0.2)
    assert owner._measurement_label.visible is True


def test_average_cycles_shows_selection_hint(
    controller: VesselToolsController, owner: FakeViewer, doppler_state: Any
) -> None:
    _armed(owner, doppler_state)
    owner.doppler.extract_result = [(1.0, 2.0), (3.0, 4.0)]
    owner.doppler.overlay.averaged_result = (0.5, 0.2)
    owner.doppler.overlay.cycle_selection_active = True
    owner.doppler.overlay.candidate = 0.62
    owner.doppler.overlay.cycle_index = 1
    owner.doppler.overlay.cycle_count = 3
    assert controller.average_cycles() is True
    assert owner._measurement_label.text == tr(
        "viewer.vessel_cycle_candidate",
        value=0.62,
        index=2,
        count=3,
        left_key=shortcut_label("vessel_previous_cycle"),
        right_key=shortcut_label("vessel_next_cycle"),
        accept_key=shortcut_label("finish_tool"),
        cancel_key=shortcut_label("cancel_tool"),
    )


def test_average_cycles_needs_envelope(
    controller: VesselToolsController, owner: FakeViewer, doppler_state: Any
) -> None:
    _armed(owner, doppler_state)
    owner.doppler.extract_result = []
    assert controller.average_cycles() is False
    assert owner._measurement_label.text == tr("viewer.vessel_auto_trace_failed")
    owner.doppler.extract_result = [(1.0, 2.0)]
    assert controller.average_cycles() is False


def test_average_cycles_apply_none_fails(
    controller: VesselToolsController, owner: FakeViewer, doppler_state: Any
) -> None:
    _armed(owner, doppler_state)
    owner.doppler.extract_result = [(1.0, 2.0), (3.0, 4.0)]
    owner.doppler.overlay.averaged_result = None
    assert controller.average_cycles() is False
    assert owner._measurement_label.text == tr("viewer.vessel_average_failed")


def test_restore_average_label(controller: VesselToolsController, owner: FakeViewer) -> None:
    owner.doppler.overlay.values = None
    controller.restore_average_label()
    assert owner._measurement_label.visible is False
    owner.doppler.overlay.values = (0.5, 0.2)
    owner.doppler.overlay.averaged_cycles = 3
    controller.restore_average_label()
    assert owner._measurement_label.text == tr_plural("viewer.vessel_average_done", 3, psv=0.5, edv=0.2)
    assert owner._measurement_label.visible is True


# ── accept / clear ───────────────────────────────────────────────────


def test_accept_emits_vessel_measurement(
    controller: VesselToolsController, owner: FakeViewer, doppler_state: Any
) -> None:
    _armed(owner, doppler_state)
    owner.doppler.overlay.metrics = SimpleNamespace(ri=0.6, sd=3.0, mv_approx=0.9)
    owner.doppler.overlay.values = (0.5, 0.2)
    owner._vessel_site_label = "ОСА правая"
    assert controller.accept_measurement() is True
    assert len(owner.accepted) == 1
    m = owner.accepted[0]
    assert isinstance(m, VesselMeasurement)
    assert m.psv_cm_s == 0.5
    assert m.edv_cm_s == 0.2
    assert m.ri == 0.6
    assert m.sd == 3.0
    assert m.mv_approx == 0.9
    assert m.sop_instance_uid == "uid-1"
    assert m.frame_index == 7
    assert m.cycle_source == "manual"
    assert m.averaged_cycles == 1
    assert m.label == "ОСА правая"
    assert "clear" in owner.doppler.overlay.calls
    assert owner._measurement_label.visible is False


def test_accept_guards(controller: VesselToolsController, owner: FakeViewer, doppler_state: Any) -> None:
    _armed(owner, doppler_state)
    owner.doppler.overlay.metrics = None
    assert controller.accept_measurement() is False
    owner.doppler.overlay.metrics = SimpleNamespace(ri=0.6, sd=3.0, mv_approx=0.9)
    owner.doppler.overlay.values = None
    assert controller.accept_measurement() is False
    owner.doppler.overlay.values = (0.5, 0.2)
    owner.current_instance_uid = lambda: None  # type: ignore[method-assign]
    assert controller.accept_measurement() is False
    assert owner.accepted == []


def test_clear_measurement(controller: VesselToolsController, owner: FakeViewer) -> None:
    owner.doppler.overlay.status = "done"
    owner._vessel_direction = "up"
    assert controller.clear_measurement() is True
    assert "clear" in owner.doppler.overlay.calls
    assert owner._vessel_site_label == ""
    assert owner._vessel_direction is None
    assert owner._measurement_label.visible is False
    assert "hide" in owner._vessel_sensitivity.calls
    assert controller.clear_measurement() is False


# ── sensitivity overlay positioning ──────────────────────────────────


def test_position_sensitivity_overlay_clamps_to_host_screen(
    controller: VesselToolsController, owner: FakeViewer
) -> None:
    controller.position_sensitivity_overlay()
    assert owner._vessel_sensitivity.moved == [(830, 560)]


def test_show_sensitivity_overlay_shows_and_positions(controller: VesselToolsController, owner: FakeViewer) -> None:
    controller.show_sensitivity_overlay()
    assert owner._vessel_sensitivity.calls[-1] == "show"
    assert owner._vessel_sensitivity.moved == [(830, 560)]
