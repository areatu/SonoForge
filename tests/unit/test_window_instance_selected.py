"""Unit tests for the gallery instance selection (seam 78).

``presentation.window.instance_selected`` persists the outgoing clip's
state (overlay text/position/pin, Doppler DTO and per-frame calibration,
M-mode calibration), resets an active M-mode line, hides the properties
tab, arms the pending swap only when the clip actually changes, loads the
new instance and pulls focus.  Non-instance payloads and multiview-routed
clicks return early.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.presentation.window import instance_selected

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _instance(sop="sop-2") -> InstanceMetadata:
    return InstanceMetadata(
        sop_instance_uid=sop,
        series_uid="series-1",
        modality="US",
        number_of_frames=25,
        pixel_spacing=(0.8, 0.8),
        frame_time_ms=40.0,
        series_description="A4C",
        path=Path("/x.dcm"),
    )


class FakeViewer:
    def __init__(self, *, custom_position=False, pinned=False, mmode_cal=None) -> None:
        self.log: list = []
        self.results_overlay_text = _recorder(self.log, "overlay_text", "TEXT")
        self.results_overlay_custom_position = lambda: custom_position
        self.results_overlay_position = _recorder(self.log, "overlay_position", (0.25, 0.75))
        self.results_overlay_controller = SimpleNamespace(is_pinned=lambda: pinned)
        self.doppler = SimpleNamespace(
            get_dto=_recorder(self.log, "doppler_dto", "DTO"),
            get_calibration_state=_recorder(self.log, "doppler_calibration", "CAL"),
        )
        self.mmode = SimpleNamespace(
            calibration_state=mmode_cal,
            cancel_line=_recorder(self.log, "mmode_cancel_line"),
            start_line=_recorder(self.log, "mmode_start_line"),
        )


class FakeWindow:
    def __init__(self, v: FakeViewer, *, previous=None, mmode_active=False, mmode_widget=None) -> None:
        self.log: list = []
        self._viewer = v
        self._multiview_route_gallery_click = _recorder(self.log, "multiview_route", False)
        self._click_to_frame_started_at = None
        self._controller = SimpleNamespace(
            state_manager=SimpleNamespace(snapshot=SimpleNamespace(instance=previous, current_frame_index=11)),
            resolve_study_uid=_recorder(self.log, "resolve_study_uid", "STUDY-1"),
            save_doppler_for_frame=_recorder(self.log, "save_doppler_for_frame"),
            save_current_doppler_calibration=_recorder(self.log, "save_current_doppler_calibration"),
            save_doppler_calibration_for_frame=_recorder(self.log, "save_doppler_calibration_for_frame"),
            on_mmode_calibration_changed=_recorder(self.log, "on_mmode_calibration_changed"),
            set_playing=_recorder(self.log, "set_playing"),
            load_instance=_recorder(self.log, "load_instance"),
        )
        self._instance_overlay_cache: dict = {}
        self._instance_overlay_positions: dict = {}
        self._study_overlay_positions: dict = {}
        self._mmode_active = mmode_active
        self._mmode_widget = mmode_widget
        self._tool_panel = SimpleNamespace(hide_properties_tab=_recorder(self.log, "hide_properties_tab"))
        self._system_bar = SimpleNamespace(set_study_context=_recorder(self.log, "set_study_context"))
        self._pending_swap_uid = None
        self.setFocus = _recorder(self.log, "setFocus")
        self.activateWindow = _recorder(self.log, "activateWindow")


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(instance_selected, "_loaded_file_label", lambda instance: instance.sop_instance_uid)


def test_a_non_instance_payload_is_ignored() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    instance_selected.on_instance_selected(w, "not-an-instance")
    assert w.log == [] and v.log == []
    assert w._click_to_frame_started_at is None


def test_a_multiview_routed_click_stops_the_pipeline() -> None:
    v = FakeViewer()
    w = FakeWindow(v, previous=_instance("sop-1"))
    w._multiview_route_gallery_click = _recorder(w.log, "multiview_route", True)
    instance_selected.on_instance_selected(w, _instance())
    assert ("multiview_route", (_instance("sop-2"),), {}) in w.log
    assert [entry[0] for entry in w.log].count("multiview_route") == 1
    assert w._controller.state_manager.snapshot.instance is not None


def test_the_outgoing_clip_persists_the_overlay_state() -> None:
    v = FakeViewer(custom_position=True, pinned=True)
    w = FakeWindow(v, previous=_instance("sop-1"))
    instance_selected.on_instance_selected(w, _instance())
    assert w._instance_overlay_cache[("sop-1", 11)] == "TEXT"
    assert w._instance_overlay_positions["sop-1"] == (0.25, 0.75)
    assert w._study_overlay_positions["STUDY-1"] == (0.25, 0.75)
    assert ("resolve_study_uid", (w._controller.state_manager.snapshot.instance,), {}) in w.log


def test_the_outgoing_clip_persists_the_doppler_and_mmode_state() -> None:
    v = FakeViewer(mmode_cal="MMCAL")
    w = FakeWindow(v, previous=_instance("sop-1"))
    instance_selected.on_instance_selected(w, _instance())
    assert ("save_doppler_for_frame", ("sop-1", 11, "DTO"), {}) in w.log
    assert ("save_current_doppler_calibration", ("CAL",), {}) in w.log
    assert ("save_doppler_calibration_for_frame", ("sop-1", 11, "CAL"), {}) in w.log
    assert ("on_mmode_calibration_changed", ("MMCAL",), {}) in w.log


def test_an_absent_mmode_calibration_is_not_saved() -> None:
    v = FakeViewer(mmode_cal=None)
    w = FakeWindow(v, previous=_instance("sop-1"))
    instance_selected.on_instance_selected(w, _instance())
    assert ("on_mmode_calibration_changed", ("MMCAL",), {}) not in w.log


def test_an_active_mmode_line_resets_and_restarts() -> None:
    buffer_log: list = []
    buffer = SimpleNamespace(
        clear_buffer=_recorder(buffer_log, "clear_buffer"),
        clear_calibration=_recorder(buffer_log, "clear_calibration"),
    )
    v = FakeViewer()
    w = FakeWindow(v, previous=_instance("sop-1"), mmode_active=True, mmode_widget=buffer)
    instance_selected.on_instance_selected(w, _instance())
    assert ("set_playing", (False,), {}) in w.log
    assert ("mmode_cancel_line", (), {}) in v.log
    assert ("clear_buffer", (), {}) in buffer_log
    assert ("clear_calibration", (), {}) in buffer_log
    assert ("mmode_start_line", (), {}) in v.log


def test_the_swap_is_armed_only_for_a_different_clip() -> None:
    v = FakeViewer()
    w = FakeWindow(v, previous=_instance("sop-1"))
    instance_selected.on_instance_selected(w, _instance("sop-2"))
    assert w._pending_swap_uid == "sop-2"

    w2 = FakeWindow(v, previous=_instance("sop-1"))
    instance_selected.on_instance_selected(w2, _instance("sop-1"))
    assert w2._pending_swap_uid is None  # re-selecting keeps its results

    w3 = FakeWindow(v, previous=None)
    instance_selected.on_instance_selected(w3, _instance("sop-3"))
    assert w3._pending_swap_uid == "sop-3"


def test_the_selection_loads_the_instance_and_pulls_focus() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    selected = _instance()
    instance_selected.on_instance_selected(w, selected)
    assert ("hide_properties_tab", (), {}) in w.log
    assert ("set_study_context", ("sop-2",), {}) in w.log
    assert ("load_instance", (selected,), {}) in w.log
    assert ("setFocus", (), {}) in w.log
    assert ("activateWindow", (), {}) in w.log
    assert w._click_to_frame_started_at is not None  # the click-to-frame timer
