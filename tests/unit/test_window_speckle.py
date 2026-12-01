"""Unit tests for the speckle request/result handover (seam 74).

``presentation.window.speckle`` resolves the ED contour of the Стрейн
position, pins the ED/ES frames from the phase contours into the settings
dialog and hands the accepted config to the controller; the result path
formats the honest status line, wires the strain window (position, study,
stress-echo state) and attaches the DICOM provenance.  The dialog and
``exec_animated`` are faked; ``tr`` is a recorder-friendly stub.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.domain.models.speckle import StrainResult
from echo_personal_tool.presentation.window import speckle

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


def _entries(log: list, name: str) -> list:
    return [entry for entry in log if entry[0] == name]


class FakeViewer:
    def __init__(self, *, frame=None, contours=(), lv_contours=()) -> None:
        self.log: list = []
        self._current_frame = frame
        self.contours = _recorder(self.log, "contours", list(contours))
        self.get_lv_contour = _recorder(self.log, "get_lv_contour", lv_contours[0] if lv_contours else None)
        self.ensure_lv_epicardial_contours = _recorder(self.log, "ensure_epi", False)
        self.clear_speckle_overlay = _recorder(self.log, "clear_speckle_overlay")
        self.show_speckle_result = _recorder(self.log, "show_speckle_result")


def _contour(view="A4C", phase="ED", frame_index=3):
    return SimpleNamespace(
        view=view,
        phase=phase,
        frame_index=frame_index,
        chamber="LV",
    )


class FakeWindow:
    def __init__(self, v: FakeViewer) -> None:
        self.log: list = []
        self._viewer = v
        self._ste_position = "a4c"
        self._ste_wall_thickness_mm = 1.0
        self._manual_ed_frame = None
        self._manual_es_frame = None
        self._strain_result_for_window = None
        self._strain_frames_for_window = None
        self._controller = SimpleNamespace(
            on_contours_changed=_recorder(self.log, "on_contours_changed"),
            run_speckle_tracking=_recorder(self.log, "run_speckle_tracking"),
            frame_access=SimpleNamespace(
                status=_recorder(self.log, "frame_status", SimpleNamespace(frame_count=40)),
                full_cine=_recorder(self.log, "full_cine", "cine-cache"),
            ),
            strain_study=_recorder(self.log, "strain_study", "STUDY"),
            stress_echo="WMSI",
            state_manager=SimpleNamespace(
                snapshot=SimpleNamespace(
                    effective_pixel_spacing=(0.8, 0.8),
                    instance=SimpleNamespace(
                        study_instance_uid="study-uid",
                        sop_instance_uid="sop-uid",
                    ),
                )
            ),
        )
        self._get_current_frame_index = _recorder(self.log, "current_frame_index", 5)
        self._show_status = _recorder(self.log, "show_status")
        self._ensure_strain_window = _recorder(
            self.log,
            "ensure_strain_window",
            SimpleNamespace(
                set_position=_recorder(self.log, "set_position"),
                set_study=_recorder(self.log, "set_study"),
                set_stress_echo=_recorder(self.log, "set_stress_echo"),
                show_result=_recorder(self.log, "show_result"),
            ),
        )
        self._format_speckle_preset_name = lambda name: f"FMT[{name}]"


class FakeDialog:
    """Records the constructor kwargs; the preset is configurable per test."""

    last_init: dict = {}
    accept = True

    def __init__(self, parent, **kwargs) -> None:
        FakeDialog.last_init = kwargs

    def get_config(self):
        return SimpleNamespace(wall_thickness_mm=2.5)

    def selected_preset_name(self):
        return "preset-x"

    def selected_view(self):
        return "A2C"

    phase_source_pref = "auto"
    manual_ed = 7
    manual_es = 9


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(speckle, "SpeckleSettingsDialog", FakeDialog)
    monkeypatch.setattr(speckle, "tr", lambda key, **kw: f"TR[{key}]" + (f"|{kw}" if kw else ""))
    monkeypatch.setattr(
        "echo_personal_tool.presentation.ui_animations.exec_animated",
        lambda _dialog: 1 if FakeDialog.accept else 0,
    )
    monkeypatch.setattr(speckle, "store_forced_phase_source", _recorder([], "store_forced_phase_source"))
    monkeypatch.setattr(speckle, "_fmt", lambda _id, value, unit=None: f"{value:.0f}")
    monkeypatch.setattr(speckle, "speckle_ed_es_hint", lambda pins, last_result=None: f"HINT{pins}")


def _result(**over) -> StrainResult:
    base = dict(
        longitudinal=np.zeros(3),
        radial=np.zeros(3),
        gls=-18.4,
        tracking_quality_mean=0.91,
        qc_score=0.75,
        kernels_total_count=100,
        kernels_accepted_count=88,
        kernels_rejected_count=12,
        drift_compensation_applied=True,
        config_preset="standard",
        ed_es_source="auto",
        qc_physiology_ok=True,
        qc_physiology_reasons=(),
    )
    base.update(over)
    return StrainResult(**base)


def test_the_request_needs_a_loaded_frame() -> None:
    v = FakeViewer(frame=None)
    w = FakeWindow(v)
    speckle.on_speckle_tracking_requested(w)
    assert ("show_status", ("Load a frame first",), {}) in w.log
    assert _entries(v.log, "get_lv_contour") == []


def test_the_request_needs_a_contour() -> None:
    v = FakeViewer(frame=np.zeros(4), lv_contours=())
    w = FakeWindow(v)
    speckle.on_speckle_tracking_requested(w)
    assert any("speckle_no_contour" in str(entry) for entry in w.log)


def test_missing_epicardial_contours_are_created_first() -> None:
    v = FakeViewer(frame=np.zeros(4), lv_contours=(_contour(),))
    v.ensure_lv_epicardial_contours = _recorder(v.log, "ensure_epi", True)
    w = FakeWindow(v)
    speckle.on_speckle_tracking_requested(w)
    assert ("ensure_epi", (), {"view": "A4C", "thickness_mm": 1.0}) in v.log
    assert ("on_contours_changed", ([],), {}) in w.log
    assert any("Epicardial contours created" in str(entry) for entry in w.log)


def test_ed_es_frames_are_pinned_from_the_phase_contours() -> None:
    v = FakeViewer(
        frame=np.zeros(4),
        contours=[_contour("A4C", "ED", 3), _contour("A4C", "ES", 17)],
        lv_contours=(_contour(),),
    )
    w = FakeWindow(v)
    speckle.on_speckle_tracking_requested(w)
    assert FakeDialog.last_init["manual_ed"] == 3
    assert FakeDialog.last_init["manual_es"] == 17
    assert FakeDialog.last_init["initial_view"] == "A4C"
    assert FakeDialog.last_init["ed_es_hint"] == "HINT(True, True, True, True)"


def test_a_rejected_dialog_reports_cancellation() -> None:
    FakeDialog.accept = False
    try:
        v = FakeViewer(frame=np.zeros(4), lv_contours=(_contour(),))
        w = FakeWindow(v)
        speckle.on_speckle_tracking_requested(w)
        assert any("speckle_cancelled" in str(entry) for entry in w.log)
        assert _entries(w.log, "run_speckle_tracking") == []
    finally:
        FakeDialog.accept = True


def test_an_accepted_dialog_runs_the_tracking_with_the_dialog_state() -> None:
    v = FakeViewer(frame=np.zeros(4), lv_contours=(_contour(),))
    w = FakeWindow(v)
    speckle.on_speckle_tracking_requested(w)
    assert w._ste_wall_thickness_mm == 2.5
    assert w._ste_position == "A2C"
    assert w._manual_ed_frame == 7 and w._manual_es_frame == 9
    assert ("clear_speckle_overlay", (), {}) in v.log
    call = [entry for entry in w.log if entry[0] == "run_speckle_tracking"][0]
    assert call[1][0].view == "A4C"  # the resolved contour
    assert call[2]["config_preset"] == "preset-x"
    assert call[2]["manual_ed"] == 7 and call[2]["manual_es"] == 9
    assert call[2]["view"] == "A2C"


def test_the_result_status_line_carries_the_honest_qc_parts() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    speckle.on_speckle_result_ready(w, _result())
    status = [entry for entry in w.log if entry[0] == "show_status"][0][1][0]
    assert status.startswith("GLS: -18%")
    assert "TR[status.speckle_qc]" in status
    assert "TR[status.speckle_ncc]" in status
    assert "88/100" in status
    assert "TR[status.speckle_kernels_rejected]" in status
    assert "auto" in status
    assert "TR[status.speckle_drift_on]" in status
    assert "FMT[standard]" in status


def test_the_strain_window_receives_session_state_and_provenance() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    result = _result(cine_frames=None)
    speckle.on_speckle_result_ready(w, result)
    assert w._strain_result_for_window is result
    assert w._strain_frames_for_window == "cine-cache"  # fallback to the controller cache
    entries = [entry[0] for entry in w.log]
    assert "set_position" in entries and "set_study" in entries and "set_stress_echo" in entries
    show = [entry for entry in w.log if entry[0] == "show_result"][0]
    assert show[2]["study_uid"] == "study-uid"
    assert show[2]["sop_instance_uid"] == "sop-uid"
    assert show[2]["pixel_spacing_mm"] == (0.8, 0.8)


def test_tracked_cine_frames_win_over_the_cache() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    speckle.on_speckle_result_ready(w, _result(cine_frames="tracked-frames"))
    assert w._strain_frames_for_window == "tracked-frames"


def test_a_non_strain_result_is_ignored() -> None:
    v = FakeViewer()
    w = FakeWindow(v)
    speckle.on_speckle_result_ready(w, "not-a-result")
    assert w.log == [] and v.log == []


def test_the_qc_physiology_warning_is_appended(monkeypatch) -> None:
    seen: list = []

    def fake_tr(key, **kw):
        seen.append((key, kw))
        return f"TR[{key}]"

    monkeypatch.setattr(speckle, "tr", fake_tr)
    v = FakeViewer()
    w = FakeWindow(v)
    speckle.on_speckle_result_ready(w, _result(qc_physiology_ok=False, qc_physiology_reasons=("implausible",)))
    assert any(key == "status.speckle_qc" for key, _kw in seen)
    status = [entry for entry in w.log if entry[0] == "show_status"][0][1][0]
    assert "implausible" in status
