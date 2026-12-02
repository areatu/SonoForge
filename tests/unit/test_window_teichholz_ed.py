"""Unit tests for the Teichholz ED caliper completion (seam 91).

``presentation.window.teichholz_ed`` takes the three ED calipers
(IVSd, LVEDd, LVPWd), computes the Teichholz LV set with the session
biometrics and reports the ED-side values in the status bar.
Incomplete caliper sets leave the window untouched.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import echo_personal_tool.domain.calculations.teichholz_mmode as teichholz_module
from echo_personal_tool.presentation.window import teichholz_ed

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


_RESULT = SimpleNamespace(
    ivsd_mm=8.0,
    lvidd_mm=48.0,
    lvpwd_mm=7.5,
    edv_ml=120.0,
    rwt=0.35,
    lvm_g=180.0,
)


class FakeWindow:
    def __init__(self, *, study_uid="ST1", session=None) -> None:
        self.log: list = []
        self._controller = SimpleNamespace(
            _current_study_uid=study_uid,
            _measurement_session={study_uid: session} if session is not None and study_uid else {},
        )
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
    monkeypatch.setattr(teichholz_ed, "tr", lambda key: f"TR[{key}]")
    monkeypatch.setattr(teichholz_ed, "_fmt", lambda key, value, unit: f"F[{key}={value}]")
    return SimpleNamespace(calls=calls, result=result)


def _calipers(*values):
    return [SimpleNamespace(value_mm=v) for v in values]


def test_fewer_than_three_calipers_are_ignored(_patch) -> None:
    w = FakeWindow()
    teichholz_ed.on_teichholz_ed_complete(w, _calipers(8.0, 48.0))
    assert w.log == []


def test_a_missing_caliper_value_is_ignored(_patch) -> None:
    w = FakeWindow()
    teichholz_ed.on_teichholz_ed_complete(w, _calipers(8.0, None, 7.5))
    assert w.log == []


def test_the_ed_set_uses_the_session_biometrics(_patch) -> None:
    w = FakeWindow(session=SimpleNamespace(height_cm=170, weight_kg=70))
    teichholz_ed.on_teichholz_ed_complete(w, _calipers(8.0, 48.0, 7.5))
    assert _patch.calls["ivsd_mm"] == 8.0
    assert _patch.calls["lvidd_mm"] == 48.0
    assert _patch.calls["lvpwd_mm"] == 7.5
    assert _patch.calls["height_cm"] == 170
    assert _patch.calls["weight_kg"] == 70


def test_without_a_session_the_biometrics_stay_unset(_patch) -> None:
    w = FakeWindow(study_uid=None)
    teichholz_ed.on_teichholz_ed_complete(w, _calipers(8.0, 48.0, 7.5))
    assert _patch.calls["height_cm"] is None
    assert _patch.calls["weight_kg"] is None


def test_the_status_bar_reports_the_ed_values(_patch) -> None:
    w = FakeWindow()
    teichholz_ed.on_teichholz_ed_complete(w, _calipers(8.0, 48.0, 7.5))
    text = [e for e in w.log if e[0] == "_show_status"][0][1][0]
    assert "TR[mmode.teich_ed_labels.0]=F[lv.ivsd=8.0]" in text
    assert "TR[mmode.teich_ed_labels.1]=F[lv.lvedd=48.0]" in text
    assert "TR[mmode.teich_ed_labels.2]=F[lv.lvpwd=7.5]" in text
    assert "F[lv.edv_teich=120.0]" in text
    assert "TR[strain.unit_ml]" in text
    assert "F[lv.rwt=0.35]" in text
    assert "F[lv.mass=180.0] g" in text
    assert "F[lv.lvesd" not in text
