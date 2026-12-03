"""Clip-scoped calipers and study-scoped vessel acceptance (seam 128)."""

from types import SimpleNamespace

import pytest

from echo_personal_tool.application.controller.linear_measurements import (
    accept_vessel_measurement,
    on_linear_measurements_changed,
)
from echo_personal_tool.application.study_measurement_session import StudyMeasurementSessionStore
from echo_personal_tool.domain.models import LinearMeasurement, VesselMeasurement


def controller():
    changes = []
    state = SimpleNamespace(instance=SimpleNamespace(sop_instance_uid="clip-a"), current_frame_index=4)
    return SimpleNamespace(
        _study_switching=False,
        _current_instance=None,
        _state_manager=SimpleNamespace(
            snapshot=state, set_linear_measurements=lambda ms, **kw: changes.append((ms, kw))
        ),
        _measurement_session=StudyMeasurementSessionStore(),
        _resolve_study_uid=lambda: "study",
        _recompute_measurements=lambda: changes.append("recompute"),
        changes=changes,
    )


def test_clip_tagging_and_authoritative_replacement():
    c = controller()
    other = LinearMeasurement("LVESD", 5, 2, frame_index=1, sop_instance_uid="clip-b")
    c._measurement_session.set_linear_measurements_for_instance("study", "clip-b", (other,))
    original = LinearMeasurement("LVEDD", 10, 5, sop_instance_uid="old")
    on_linear_measurements_changed(c, [original])
    tagged = c.changes[0][0][0]
    assert (tagged.frame_index, tagged.sop_instance_uid) == (4, "clip-a")
    assert (original.frame_index, original.sop_instance_uid) == (None, "old")
    assert c.changes[0][1] == {"emit": False}
    assert set(c._measurement_session.get("study").linear_measurements) == {other, tagged}
    on_linear_measurements_changed(c, [])
    assert c._measurement_session.get("study").linear_measurements == (other,)
    assert c.changes.count("recompute") == 2


def test_invalid_payloads_and_switch_guard():
    c = controller()
    for value in (None, (1,), [object()]):
        with pytest.raises(TypeError):
            on_linear_measurements_changed(c, value)
    with pytest.raises(TypeError):
        accept_vessel_measurement(c, object())
    c._study_switching = True
    on_linear_measurements_changed(c, object())
    assert not accept_vessel_measurement(c, object())
    assert not c.changes


def test_vessel_acceptance_merges_and_recomputes():
    c = controller()
    m = VesselMeasurement(
        psv_cm_s=178.4, edv_cm_s=62.1, ri=0.65, sd=2.87, mv_approx=100.9, sop_instance_uid="clip-a", frame_index=4
    )
    assert accept_vessel_measurement(c, m)
    assert c._measurement_session.get("study").vessel_measurements == (m,)
    assert c.changes == ["recompute"]
