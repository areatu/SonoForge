"""Unit tests for syncing the results overlay (seam 86).

``presentation.window.results_overlay_sync`` rebuilds the overlay HTML
from the controller's overlay snapshot for the current viewer state,
caches it per (clip, frame) — FIFO-capped at 500 entries, popped when
empty — pushes it to the viewer and the presenter, mirrors patient
metrics onto the tool panel and refreshes the Doppler tool availability.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.presentation.window import results_overlay_sync

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _instance(sop="sop-1") -> InstanceMetadata:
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


class FakeWindow:
    def __init__(self, *, html="HTML", snapshot=None, instance=None, unit="mm") -> None:
        self.log: list = []
        self._viewer = SimpleNamespace(
            doppler=SimpleNamespace(is_time_calibrated=_recorder(self.log, "is_time_calibrated", False)),
            set_results_overlay=_recorder(self.log, "set_results_overlay"),
        )
        self._controller = SimpleNamespace(
            compute_overlay_snapshot=_recorder(self.log, "compute_overlay_snapshot", snapshot),
        )
        self._user_preferences = SimpleNamespace(length_display_unit=unit)
        self._instance_overlay_cache = {}
        self._presenter = SimpleNamespace(forward_results_overlay=_recorder(self.log, "forward_overlay"))
        self._tool_panel = SimpleNamespace(set_patient_metrics=_recorder(self.log, "set_patient_metrics"))
        self._sync_doppler_tool_availability = _recorder(self.log, "_sync_doppler")
        self._html = html


def _patch_html(monkeypatch, html="HTML"):
    captured: dict = {}

    def fake_html(overlay_snapshot, *, time_calibrated, length_display_unit):
        captured["snapshot"] = overlay_snapshot
        captured["time_calibrated"] = time_calibrated
        captured["unit"] = length_display_unit
        return html

    monkeypatch.setattr(results_overlay_sync, "format_results_overlay_html", fake_html)
    return captured


def test_the_overlay_html_comes_from_the_controller_snapshot(monkeypatch) -> None:
    captured = _patch_html(monkeypatch, html="HTML")
    state = SimpleNamespace(instance=_instance(), measurement_snapshot=None)
    snapshot = SimpleNamespace(linear_measurements=())
    w = FakeWindow(snapshot=snapshot)
    results_overlay_sync.sync_results_overlay(w, state)
    assert captured["snapshot"] is snapshot
    assert captured["unit"] == "mm"
    assert ("set_results_overlay", ("HTML",), {}) in w.log
    assert ("forward_overlay", ("HTML",), {}) in w.log


def test_the_time_calibration_flag_reaches_the_formatter(monkeypatch) -> None:
    captured = _patch_html(monkeypatch)
    state = SimpleNamespace(instance=_instance(), measurement_snapshot=None)
    w = FakeWindow()
    w._viewer.doppler.is_time_calibrated = _recorder(w.log, "is_time_calibrated", True)
    results_overlay_sync.sync_results_overlay(w, state)
    assert captured["time_calibrated"] is True


def test_a_fresh_overlay_is_cached_per_clip_and_frame(monkeypatch) -> None:
    _patch_html(monkeypatch, html="HTML")
    state = SimpleNamespace(instance=_instance("sop-7"), measurement_snapshot=None, current_frame_index=4)
    w = FakeWindow()
    results_overlay_sync.sync_results_overlay(w, state)
    # The text belongs to the image it was built for, so the key names both.
    assert w._instance_overlay_cache[("sop-7", 4)] == "HTML"
    assert "sop-7" not in w._instance_overlay_cache


def test_two_frames_of_one_clip_are_cached_apart(monkeypatch) -> None:
    _patch_html(monkeypatch, html="HTML")
    w = FakeWindow()
    for frame in (0, 3):
        state = SimpleNamespace(instance=_instance("sop-7"), measurement_snapshot=None, current_frame_index=frame)
        results_overlay_sync.sync_results_overlay(w, state)
    assert set(w._instance_overlay_cache) == {("sop-7", 0), ("sop-7", 3)}


def test_an_empty_overlay_evicts_the_cache_entry(monkeypatch) -> None:
    _patch_html(monkeypatch, html="  ")
    state = SimpleNamespace(instance=_instance("sop-7"), measurement_snapshot=None, current_frame_index=0)
    w = FakeWindow()
    w._instance_overlay_cache = {("sop-7", 0): "OLD"}
    results_overlay_sync.sync_results_overlay(w, state)
    assert ("sop-7", 0) not in w._instance_overlay_cache
    assert ("set_results_overlay", ("",), {}) in w.log


def test_an_instanceless_state_shows_the_html_directly(monkeypatch) -> None:
    _patch_html(monkeypatch, html="HTML")
    state = SimpleNamespace(instance=None, measurement_snapshot=None)
    w = FakeWindow()
    results_overlay_sync.sync_results_overlay(w, state)
    assert ("set_results_overlay", ("HTML",), {}) in w.log
    assert w._instance_overlay_cache == {}


def test_the_overlay_cache_is_fifo_capped(monkeypatch) -> None:
    _patch_html(monkeypatch, html="HTML")
    state = SimpleNamespace(instance=_instance("sop-NEW"), measurement_snapshot=None, current_frame_index=0)
    w = FakeWindow()
    for i in range(500):
        w._instance_overlay_cache[(f"sop-{i}", 0)] = f"H{i}"
    results_overlay_sync.sync_results_overlay(w, state)
    assert ("sop-NEW", 0) in w._instance_overlay_cache
    assert len(w._instance_overlay_cache) == 500
    assert ("sop-0", 0) not in w._instance_overlay_cache


def test_the_patient_metrics_mirror_the_snapshot(monkeypatch) -> None:
    _patch_html(monkeypatch)
    snapshot = SimpleNamespace(
        height_cm=170,
        weight_kg=70,
        indexed=SimpleNamespace(bsa_basis="height"),
    )
    state = SimpleNamespace(instance=_instance(), measurement_snapshot=snapshot)
    w = FakeWindow()
    results_overlay_sync.sync_results_overlay(w, state)
    assert ("set_patient_metrics", (170, 70, "height"), {}) in w.log


def test_a_snapshotless_state_skips_the_metrics_plate(monkeypatch) -> None:
    _patch_html(monkeypatch)
    state = SimpleNamespace(instance=_instance(), measurement_snapshot=None)
    w = FakeWindow()
    results_overlay_sync.sync_results_overlay(w, state)
    assert ("set_patient_metrics", (), {}) not in w.log


def test_a_state_without_an_indexed_section_reports_none(monkeypatch) -> None:
    _patch_html(monkeypatch)
    snapshot = SimpleNamespace(height_cm=170, weight_kg=70, indexed=None)
    state = SimpleNamespace(instance=_instance(), measurement_snapshot=snapshot)
    w = FakeWindow()
    results_overlay_sync.sync_results_overlay(w, state)
    assert ("set_patient_metrics", (170, 70, None), {}) in w.log


def test_the_doppler_tool_availability_refreshes_last(monkeypatch) -> None:
    _patch_html(monkeypatch)
    state = SimpleNamespace(instance=_instance(), measurement_snapshot=None)
    w = FakeWindow()
    results_overlay_sync.sync_results_overlay(w, state)
    names = [e[0] for e in w.log]
    assert names[-1] == "_sync_doppler"
    assert ("_sync_doppler", (), {}) in w.log
