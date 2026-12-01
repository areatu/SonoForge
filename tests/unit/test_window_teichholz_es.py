"""Unit tests for the Teichholz ESV caliper completion (seam 83).

``presentation.window.teichholz_es`` reads the M-mode ED caliper
triplet, computes the Teichholz LV set with the session's height and
weight, pushes the four linear measurements through the viewer, syncs
the results overlay and reports the values in the status bar.  Incomplete
inputs leave the window untouched.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import echo_personal_tool.domain.calculations.teichholz_mmode as teichholz_module
from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.presentation.window import teichholz_es

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _instance(sop="sop-9") -> InstanceMetadata:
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


_RESULT = SimpleNamespace(
    lvmi_g_m2=45.2,
    ivsd_mm=8.0,
    lvpwd_mm=7.5,
    lvidd_mm=48.0,
    edv_ml=120.0,
    esv_ml=30.0,
    lvef_percent=75.0,
    rwt=0.35,
    lvm_g=180.0,
)


class FakeWindow:
    def __init__(self, *, value_mm=3.2, ed_values=None, study_uid="ST1", session=None, instance=None) -> None:
        self.log: list = []
        self._mmode_widget = SimpleNamespace(
            _measurement_tool=SimpleNamespace(get_teichholz_ed_values=_recorder(self.log, "get_ed", ed_values)),
        )
        self._controller = SimpleNamespace(
            _current_study_uid=study_uid,
            _measurement_session={study_uid: session} if session is not None and study_uid else {},
            state_manager=SimpleNamespace(snapshot=SimpleNamespace(instance=instance)),
        )
        self._viewer = SimpleNamespace(add_linear_measurements=_recorder(self.log, "add_linear"))
        self._sync_results_overlay = _recorder(self.log, "_sync_results_overlay")
        self._show_status = _recorder(self.log, "_show_status")


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    calls: dict = {}
    result = SimpleNamespace(**_RESULT.__dict__)
    monkeypatch.setattr(
        teichholz_module,
        "compute_teichholz_from_mmode",
        lambda **kw: calls.update(kw) or result,
    )
    monkeypatch.setattr(teichholz_es, "tr", lambda key: f"TR[{key}]")
    monkeypatch.setattr(teichholz_es, "_fmt", lambda key, value, unit: f"F[{key}={value}]")
    return SimpleNamespace(calls=calls, result=result)


def test_a_missing_es_value_is_ignored(_patch) -> None:
    w = FakeWindow(value_mm=None)
    teichholz_es.on_teichholz_es_complete(w, SimpleNamespace(value_mm=None))
    assert w.log == []


def test_a_missing_mmode_widget_is_ignored(_patch) -> None:
    w = FakeWindow()
    w._mmode_widget = None
    teichholz_es.on_teichholz_es_complete(w, SimpleNamespace(value_mm=3.2))
    assert w.log == []


def test_missing_ed_calipers_are_ignored(_patch) -> None:
    w = FakeWindow(ed_values=None)
    teichholz_es.on_teichholz_es_complete(w, SimpleNamespace(value_mm=3.2))
    assert ("get_ed", (), {}) in w.log
    assert ("_show_status", (), {}) not in w.log


def test_the_teichholz_set_uses_the_session_biometrics(_patch) -> None:
    session = SimpleNamespace(height_cm=170, weight_kg=70)
    w = FakeWindow(ed_values=(8.0, 48.0, 7.5), session=session, instance=_instance())
    teichholz_es.on_teichholz_es_complete(w, SimpleNamespace(value_mm=3.2))
    assert _patch.calls["lvesd_mm"] == 3.2
    assert _patch.calls["height_cm"] == 170
    assert _patch.calls["weight_kg"] == 70
    assert _patch.calls["ivsd_mm"] == 8.0
    assert _patch.calls["lvidd_mm"] == 48.0
    assert _patch.calls["lvpwd_mm"] == 7.5


def test_without_a_study_session_the_biometrics_stay_unset(_patch) -> None:
    w = FakeWindow(ed_values=(8.0, 48.0, 7.5), study_uid=None)
    teichholz_es.on_teichholz_es_complete(w, SimpleNamespace(value_mm=3.2))
    assert _patch.calls["height_cm"] is None
    assert _patch.calls["weight_kg"] is None


def test_the_four_linear_measurements_enter_through_the_viewer(_patch) -> None:
    instance = _instance()
    w = FakeWindow(ed_values=(8.0, 48.0, 7.5), instance=instance)
    teichholz_es.on_teichholz_es_complete(w, SimpleNamespace(value_mm=3.2))
    calls = [e for e in w.log if e[0] == "add_linear"]
    linear = calls[0][1][0]
    assert [m.label for m in linear] == ["IVSd", "LVEDD", "LVPWd", "LVESD"]
    assert [m.millimeter_length for m in linear] == [8.0, 48.0, 7.5, 3.2]
    assert all(m.pixel_length == 0 for m in linear)
    assert all(m.sop_instance_uid == "sop-9" for m in linear)


def test_the_overlay_syncs_with_the_controller_snapshot(_patch) -> None:
    w = FakeWindow(ed_values=(8.0, 48.0, 7.5), instance=_instance())
    teichholz_es.on_teichholz_es_complete(w, SimpleNamespace(value_mm=3.2))
    snapshot = w._controller.state_manager.snapshot
    assert ("_sync_results_overlay", (snapshot,), {}) in w.log


def test_the_status_bar_reports_the_full_set(_patch) -> None:
    w = FakeWindow(ed_values=(8.0, 48.0, 7.5), instance=_instance())
    teichholz_es.on_teichholz_es_complete(w, SimpleNamespace(value_mm=3.2))
    calls = [e for e in w.log if e[0] == "_show_status"]
    text = calls[0][1][0]
    assert "TR[mmode.teichholz]" in text
    assert "F[lv.ivsd=8.0]" in text
    assert "F[lv.lvesd=3.2]" in text
    assert "F[lv.ef_teich=75.0]" in text
    assert "TR[domain.report.lvmi]=F[lv.mass_i=45.2] g/m²" in text


def test_a_missing_lvmi_drops_the_index_from_the_report(_patch) -> None:
    w = FakeWindow(ed_values=(8.0, 48.0, 7.5), instance=_instance())
    _patch.result.lvmi_g_m2 = None
    teichholz_es.on_teichholz_es_complete(w, SimpleNamespace(value_mm=3.2))
    calls = [e for e in w.log if e[0] == "_show_status"]
    text = calls[0][1][0]
    assert "TR[domain.report.lvmi]" not in text
