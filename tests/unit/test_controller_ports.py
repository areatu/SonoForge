"""Unit tests for the late-bound controller ports (seam 37).

``presentation.viewer.ports`` builds the Doppler and M-mode ports as a sheet
of lambdas over the widget surface.  The fake viewer records the widget
state each lambda should report; the tests call the port fields directly
(QInputDialog is only reached through an explicit ask_double call, which the
Qt-free tests never make).
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.viewer.ports import build_doppler_port, build_mmode_port


class FakeViewer:
    def __init__(self) -> None:
        self._current_frame = "frame-object"
        self._current_state = SimpleNamespace(frame_time_ms=33.3)
        self._frame_panel_layout = SimpleNamespace(doppler="doppler-panel")
        self._frame_panels_from_dicom = True
        self._syncing_state = False
        self._calibration_active = True
        self._calibration_kind = "doppler_velocity"
        self._calibration_tick_snap_enabled = True
        self._calibration_tick_snap_radius_px = 9
        self._vessel_measurement_mode = "psv"
        self._last_view_cursor_xy = (12.0, 34.0)
        self._view = "view-object"
        self._vertical_caliper_labels = {"Vmax"}
        self.instance = SimpleNamespace(sop_uid="uid-9")
        self.frame_index = 5
        self.contour_frame = 5
        self.panels = "panels"
        self.cancelled = 0
        self.calibration_cleared = 0
        self.contour_cleared = 0
        self.crosshair_ensured = 0
        self.ecg_loaded = 0
        self.hints: list[str] = []
        self.traces: list[object] = []
        self.cursor_reset = 0
        self.cursor_applied = 0
        self.caliper_starts: list[str] = []
        self.caliper_sequences: list[tuple] = []
        self.events_mapped: list[object] = []
        self.overlay_factory_args: tuple | None = None
        self.message_texts: list[str] = []
        self._measurement_label = SimpleNamespace(setText=self.message_texts.append)
        self.cursor_unset = 0
        self.unsetCursor = self._unset_cursor
        self.armed_doppler: tuple = ()
        self.armed_mmode: tuple = ()
        self.message: tuple = ()

    def _current_instance_metadata(self):
        return self.instance

    def current_instance_uid(self) -> str:
        return "uid-9"

    def _current_frame_index(self) -> int:
        return self.frame_index

    def _contour_frame_index(self) -> int:
        return self.contour_frame

    def _resolve_frame_panels(self):
        return self.panels

    def _map_view_event(self, ev):
        self.events_mapped.append(ev)
        return f"mapped:{ev}"

    def cancel_active_tool(self) -> None:
        self.cancelled += 1

    def _clear_calibration_caliper(self) -> None:
        self.calibration_cleared += 1

    def _clear_active_contour_drawing(self) -> None:
        self.contour_cleared += 1

    def _arm_doppler_velocity_calibration(self, x: float, start_y: float | None) -> None:
        self.armed_doppler = (x, start_y)

    def _ensure_crosshair_graphics(self) -> None:
        self.crosshair_ensured += 1

    def _load_ecg_for_strip(self) -> None:
        self.ecg_loaded += 1

    def _show_doppler_message(self, text: str, show: bool) -> None:
        self.message = (text, show)

    def set_hint(self, text: str) -> None:
        self.hints.append(text)

    def _on_doppler_trace_committed(self, trace: object) -> None:
        self.traces.append(trace)

    def _arm_mmode_calibration(self, kind: str, x: float | None) -> None:
        self.armed_mmode = (kind, x)

    def _apply_viewport_cursor(self) -> None:
        self.cursor_applied += 1

    def start_linear_caliper_for(self, label: str) -> bool:
        self.caliper_starts.append(label)
        return True

    def start_linear_caliper_sequence(self, labels: tuple[str, ...]) -> bool:
        self.caliper_sequences.append(labels)
        return True

    def _create_doppler_overlay(self) -> None:
        pass

    def _unset_cursor(self) -> None:
        self.cursor_unset += 1


@pytest.fixture()
def owner() -> FakeViewer:
    owner = FakeViewer()
    # route the overlay factory away from the real DopplerOverlayTools ctor
    import echo_personal_tool.presentation.viewer.ports as ports_module

    original = ports_module.DopplerOverlayTools
    ports_module.DopplerOverlayTools = lambda view, widget: owner.overlay_factory_args or (view, widget)
    yield owner
    ports_module.DopplerOverlayTools = original


def test_doppler_port_reports_frame_and_metadata(owner: FakeViewer) -> None:
    port = build_doppler_port(owner)
    assert port.frame() == "frame-object"
    assert port.instance_metadata() is owner.instance
    assert port.instance_uid() == "uid-9"
    assert port.frame_index() == 5
    assert port.contour_frame_index() == 5


def test_doppler_port_resolves_panels(owner: FakeViewer) -> None:
    port = build_doppler_port(owner)
    assert port.resolve_panels() == "panels"
    assert port.vendor_panels() == owner._frame_panel_layout
    assert port.dicom_doppler_panel() == "doppler-panel"


def test_doppler_vendor_panels_vanish_without_dicom_panels(owner: FakeViewer) -> None:
    owner._frame_panels_from_dicom = False
    port = build_doppler_port(owner)
    assert port.vendor_panels() is None
    assert port.dicom_doppler_panel() is None


def test_doppler_port_reports_calibration_state(owner: FakeViewer) -> None:
    port = build_doppler_port(owner)
    assert port.syncing() is False
    assert port.calibration_active() is True
    assert port.calibration_kind() == "doppler_velocity"
    assert port.vessel_measurement_mode() == "psv"
    assert port.tick_snap_enabled() is True
    assert port.tick_snap_radius_px() == 9
    assert port.last_cursor_xy() == (12.0, 34.0)


def test_doppler_port_wires_the_overlay_and_event_mapping(owner: FakeViewer) -> None:
    port = build_doppler_port(owner)
    assert port.create_overlay() == ("view-object", owner)
    assert port.map_event("ev") == "mapped:ev"


def test_doppler_port_routes_the_tool_actions(owner: FakeViewer) -> None:
    port = build_doppler_port(owner)
    port.cancel_tool()
    port.clear_calibration_caliper()
    port.clear_active_contour()
    port.ensure_crosshair_graphics()
    port.load_ecg_strip()
    assert (owner.cancelled, owner.calibration_cleared, owner.contour_cleared) == (1, 1, 1)
    assert (owner.crosshair_ensured, owner.ecg_loaded) == (1, 1)


def test_doppler_port_routes_messages_hints_and_traces(owner: FakeViewer) -> None:
    port = build_doppler_port(owner)
    port.show_message("hello", True)
    port.set_hint("hint")
    port.on_trace_committed("trace")
    assert owner.message == ("hello", True)
    assert owner.hints == ["hint"]
    assert owner.traces == ["trace"]


def test_doppler_port_arms_velocity_calibration(owner: FakeViewer) -> None:
    port = build_doppler_port(owner)
    port.arm_velocity_calibration(42.0, 7.0)
    assert owner.armed_doppler == (42.0, 7.0)


def test_doppler_ask_double_is_wired_to_the_dialog(owner: FakeViewer) -> None:
    # the lambda delegates to QInputDialog; never invoked in Qt-free tests
    port = build_doppler_port(owner)
    assert callable(port.ask_double)


def test_mmode_port_reports_frame_and_time(owner: FakeViewer) -> None:
    port = build_mmode_port(owner)
    assert port.frame() == "frame-object"
    assert port.frame_time_ms() == 33.3
    assert port.resolve_panels() == "panels"
    assert port.syncing() is False


def test_mmode_frame_time_is_none_without_state(owner: FakeViewer) -> None:
    owner._current_state = None
    port = build_mmode_port(owner)
    assert port.frame_time_ms() is None


def test_mmode_port_routes_the_tool_actions(owner: FakeViewer) -> None:
    port = build_mmode_port(owner)
    port.cancel_tool()
    port.clear_calibration_caliper()
    port.map_event("ev")
    assert owner.cancelled == 1
    assert owner.calibration_cleared == 1
    assert owner.events_mapped == ["ev"]


def test_mmode_port_arms_calibration_and_messages(owner: FakeViewer) -> None:
    port = build_mmode_port(owner)
    port.arm_calibration("mmode_time", 3.0)
    port.show_message("m")
    port.unset_cursor()
    port.apply_viewport_cursor()
    assert owner.armed_mmode == ("mmode_time", 3.0)
    assert owner.message_texts == ["m"]
    assert (owner.cursor_unset, owner.cursor_applied) == (1, 1)


def test_mmode_port_starts_calipers_and_edits_vertical_labels(owner: FakeViewer) -> None:
    port = build_mmode_port(owner)
    port.start_linear_caliper_for("Vmax")
    port.start_linear_caliper_sequence(("Vmax", "Vmid"))
    port.add_vertical_labels({"Vtam"})
    port.remove_vertical_labels({"Vmax"})
    assert owner.caliper_starts == ["Vmax"]
    assert owner.caliper_sequences == [("Vmax", "Vmid")]
    assert owner._vertical_caliper_labels == {"Vtam"}
