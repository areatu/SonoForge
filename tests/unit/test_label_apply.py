"""Unit tests for the label-application seam.

``label_apply.apply_picked_label`` performs the rename wherever the
single source of the name lives: the contour model, the linear
measurement store, or the Doppler overlay's last trace.  These tests
use a recording fake owner with a real ``Contour``/``LinearMeasurement``
model, so the store re-keying, the selected-caliper hand-off, the
peak/interval recording choices and the syncing guard stay pinned.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest

from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.viewer.label_apply import (
    _contour_picker_reference,
    apply_contour_label,
    apply_picked_label,
)


class FakeSignal:
    def __init__(self) -> None:
        self.emitted: list[Any] = []

    def emit(self, *args: Any) -> None:
        self.emitted.append(args)


class FakeLabel:
    def __init__(self) -> None:
        self.text = ""

    def setText(self, text: str) -> None:
        self.text = text


class FakePicker:
    def __init__(self, target: Any = None) -> None:
        self._target = target
        self.taken = 0

    def take_target(self) -> Any:
        self.taken += 1
        return self._target


class FakeMapping:
    def __init__(self, roi: bool) -> None:
        self.has_roi_calibration = roi
        self.peaks: list[Any] = []
        self.intervals: list[Any] = []

    def velocity_cm_s_from_y(self, y: float) -> float:
        return float(y)

    def time_ms_from_x(self, x: float) -> float:
        return float(x) * 2.0


class FakeOverlay:
    def __init__(self, roi: bool = True) -> None:
        self.mapping = FakeMapping(roi)
        self.relabel_result = True
        self.relabels: list[tuple[str, str]] = []

    def axis_mapping(self) -> FakeMapping:
        return self.mapping

    def record_labeled_peak(self, label: str, t: float, v: float, *, mode: Any) -> None:
        self.mapping.peaks.append((label, t, v, mode))

    def record_labeled_interval(self, label: str, t0: float, t1: float) -> None:
        self.mapping.intervals.append((label, t0, t1))

    def relabel_last_trace(self, label: str, *, measurement_id: str) -> bool:
        self.relabels.append((label, measurement_id))
        return self.relabel_result

    def last_committed_trace_label(self) -> str:
        return "old"


class FakeDoppler:
    def __init__(self, roi: bool = True) -> None:
        self.overlay = FakeOverlay(roi)
        self.metrics: Any = None
        self.resolved = "PW"

    def last_committed_metrics(self) -> Any:
        return self.metrics

    def resolved_mode(self) -> str:
        return self.resolved

    def trace_summary(self, metrics: Any, label: str) -> str:
        return f"summary:{label}"


class FakeViewer:
    """Recording stand-in for every hook the module touches."""

    def __init__(self, target: Any = None) -> None:
        self.label_picker_owner = FakePicker(target)
        self.contour_state = SimpleNamespace(stored=[])
        self.contours_changed = FakeSignal()
        self._render_contours_for_current_frame = _rec(self, "render_contours")
        self._refresh_frame_overlays = _rec(self, "overlays")
        self._syncing_state = False
        self._stored_linear_measurements: dict[tuple[str, Any], LinearMeasurement] = {}
        self._selected_caliper_key: Any = None
        self._calculate_mm_calls: list[tuple[Any, Any, str]] = []
        self._mm_result = 7.5
        self._length_display_unit = "mm"
        self._measurement_label = FakeLabel()
        self._emit_stored_linear_measurements = _rec(self, "emit")
        self._render_persistent_linear_calipers = _rec(self, "render_calipers")
        self.doppler = FakeDoppler()
        self.calls: list[str] = []

    def contours(self) -> list[Contour]:
        return list(self.contour_state.stored)

    def _linear_measurement_key(self, m: Any) -> tuple[str, Any]:
        return (m.label, m.frame_index)

    def _calculate_mm_length(self, start: Any, end: Any, *, label: str) -> float:
        self._calculate_mm_calls.append((start, end, label))
        return self._mm_result


def _rec(v: FakeViewer, name: str) -> Any:
    def record() -> None:
        v.calls.append(name)

    return record


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


# ── target acquisition ───────────────────────────────────────────────


def test_no_target_is_noop(owner: FakeViewer) -> None:
    owner.label_picker_owner = FakePicker(None)
    apply_picked_label(owner, SimpleNamespace(target_label="X"))
    assert owner.calls == []
    assert owner.label_picker_owner.taken == 1


def test_explicit_target_skips_take(owner: FakeViewer) -> None:
    owner.contour_state.stored = [Contour(phase="ED", measurement_id="m-1")]
    apply_picked_label(owner, SimpleNamespace(target_label="Новая"), target=("contour", "id:m-1"))
    assert owner.label_picker_owner.taken == 0
    assert owner.contour_state.stored[0].measurement_label == "Новая"


def test_empty_target_label_is_noop(owner: FakeViewer) -> None:
    owner.label_picker_owner = FakePicker(("contour", "id:m-1"))
    apply_picked_label(owner, SimpleNamespace(target_label=""))
    assert owner.calls == []
    apply_picked_label(owner, SimpleNamespace())
    assert owner.calls == []


# ── contour branch ───────────────────────────────────────────────────


def test_contour_branch_renames_and_emits(owner: FakeViewer) -> None:
    owner.contour_state.stored = [Contour(phase="ED", measurement_id="m-1", revision=2)]
    owner.label_picker_owner = FakePicker(("contour", "id:m-1"))
    apply_picked_label(owner, SimpleNamespace(target_label="Площадь 1"))
    c = owner.contour_state.stored[0]
    assert c.measurement_label == "Площадь 1"
    assert c.revision == 3
    assert owner.calls == ["render_contours", "overlays"]
    assert owner.contours_changed.emitted == [([c],)]


def test_contour_branch_suppressed_while_syncing(owner: FakeViewer) -> None:
    owner.contour_state.stored = [Contour(phase="ED", measurement_id="m-1")]
    owner._syncing_state = True
    owner.label_picker_owner = FakePicker(("contour", "id:m-1"))
    apply_picked_label(owner, SimpleNamespace(target_label="Имя"))
    assert owner.contour_state.stored[0].measurement_label == "Имя"
    assert owner.contours_changed.emitted == []


def test_apply_contour_label_same_name_keeps_revision(owner: FakeViewer) -> None:
    owner.contour_state.stored = [Contour(phase="ED", measurement_id="m-1", measurement_label="Имя")]
    assert apply_contour_label(owner, "id:m-1", "Имя") is True
    assert owner.contour_state.stored[0].revision == 0
    assert owner.calls == []


def test_apply_contour_label_guards(owner: FakeViewer) -> None:
    owner.contour_state.stored = [Contour(phase="ED", measurement_id="m-1")]
    assert apply_contour_label(owner, "id:m-1", "") is False
    assert apply_contour_label(owner, None, "X") is False
    assert apply_contour_label(owner, "id:ghost", "X") is False
    assert owner.calls == []


def test_rename_by_legacy_reference(owner: FakeViewer) -> None:
    c = Contour(phase="ED", sop_instance_uid="uid-9", frame_index=3)
    owner.contour_state.stored = [c]
    assert apply_contour_label(owner, _contour_picker_reference(c), "Почка") is True
    assert owner.contour_state.stored[0].measurement_label == "Почка"


def test_contour_picker_reference_forms() -> None:
    assert _contour_picker_reference(Contour(phase="ED", measurement_id="m-2")) == "id:m-2"
    legacy = _contour_picker_reference(Contour(phase="ed", view="a4c", sop_instance_uid="u", frame_index=None))
    assert legacy == "legacy:u::LV:A4C:ED"


# ── caliper branch ───────────────────────────────────────────────────


def _doppler_measurement() -> LinearMeasurement:
    return LinearMeasurement(
        label="Dist1",
        pixel_length=100.0,
        millimeter_length=None,
        frame_index=2,
        start=(0.0, 10.0),
        end=(100.0, 10.0),
        doppler=True,
        time_ms=500.0,
        velocity_cm_s=1.2,
        doppler_mode=None,
    )


def test_caliper_missing_measurement_is_noop(owner: FakeViewer) -> None:
    owner.label_picker_owner = FakePicker(("caliper", ("Dist9", 2)))
    apply_picked_label(owner, SimpleNamespace(target_label="Имя"))
    assert owner.calls == []


def test_caliper_plain_relabel_rekeys_store(owner: FakeViewer) -> None:
    m = LinearMeasurement(label="Dist1", pixel_length=10.0, millimeter_length=1.0, frame_index=2)
    key = ("Dist1", 2)
    owner._stored_linear_measurements[key] = m
    owner._selected_caliper_key = key
    owner.label_picker_owner = FakePicker(("caliper", key))
    apply_picked_label(owner, SimpleNamespace(target_label="ЛПЖ", kind="area"))
    new_key = ("ЛПЖ", 2)
    assert key not in owner._stored_linear_measurements
    updated = owner._stored_linear_measurements[new_key]
    assert updated.label == "ЛПЖ"
    assert updated.doppler is False or updated is not None
    assert owner._selected_caliper_key == new_key
    assert owner._measurement_label.text == updated.display_text(length_unit="mm")
    assert owner.calls == ["emit", "render_calipers", "overlays"]


def test_caliper_selected_key_untouched_when_other(owner: FakeViewer) -> None:
    m = LinearMeasurement(label="Dist1", pixel_length=10.0, millimeter_length=1.0, frame_index=2)
    key = ("Dist1", 2)
    owner._stored_linear_measurements[key] = m
    owner._selected_caliper_key = ("Dist2", 1)
    owner.label_picker_owner = FakePicker(("caliper", key))
    apply_picked_label(owner, SimpleNamespace(target_label="X"))
    assert owner._selected_caliper_key == ("Dist2", 1)


def test_doppler_caliper_relabel_converts_to_2d(owner: FakeViewer) -> None:
    m = _doppler_measurement()
    key = ("Dist1", 2)
    owner._stored_linear_measurements[key] = m
    owner.label_picker_owner = FakePicker(("caliper", key))
    apply_picked_label(owner, SimpleNamespace(target_label="ЛПЖ", kind="caliper"))
    updated = owner._stored_linear_measurements[("ЛПЖ", 2)]
    assert updated.doppler is False
    assert updated.time_ms is None
    assert updated.velocity_cm_s is None
    assert updated.millimeter_length == owner._mm_result
    assert owner._calculate_mm_calls == [((0.0, 10.0), (100.0, 10.0), "ЛПЖ")]


def test_doppler_caliper_keeps_known_mm_length(owner: FakeViewer) -> None:
    m = replace(_doppler_measurement(), millimeter_length=4.2)
    key = ("Dist1", 2)
    owner._stored_linear_measurements[key] = m
    owner.label_picker_owner = FakePicker(("caliper", key))
    apply_picked_label(owner, SimpleNamespace(target_label="ЛПЖ", kind="caliper"))
    assert owner._calculate_mm_calls == []
    assert owner._stored_linear_measurements[("ЛПЖ", 2)].millimeter_length == 4.2


def test_doppler_caliper_records_peak_from_max_velocity(owner: FakeViewer) -> None:
    m = replace(_doppler_measurement(), start=(0.0, 3.0), end=(50.0, -5.0))
    key = ("Dist1", 2)
    owner._stored_linear_measurements[key] = m
    owner.label_picker_owner = FakePicker(("caliper", key))
    apply_picked_label(owner, SimpleNamespace(target_label="PSV", kind="peak"))
    assert owner.doppler.overlay.mapping.peaks == [("PSV", 100.0, -5.0, "PW")]
    assert owner.doppler.overlay.mapping.intervals == []


def test_doppler_caliper_peak_uses_start_when_faster(owner: FakeViewer) -> None:
    m = replace(_doppler_measurement(), start=(10.0, -8.0), end=(50.0, 5.0))
    owner._stored_linear_measurements[("Dist1", 2)] = m
    owner.label_picker_owner = FakePicker(("caliper", ("Dist1", 2)))
    apply_picked_label(owner, SimpleNamespace(target_label="PSV", kind="peak"))
    assert owner.doppler.overlay.mapping.peaks == [("PSV", 20.0, -8.0, "PW")]


def test_doppler_caliper_records_interval(owner: FakeViewer) -> None:
    m = _doppler_measurement()
    owner._stored_linear_measurements[("Dist1", 2)] = m
    owner.label_picker_owner = FakePicker(("caliper", ("Dist1", 2)))
    apply_picked_label(owner, SimpleNamespace(target_label="ICT", kind="interval"))
    assert owner.doppler.overlay.mapping.intervals == [("ICT", 0.0, 200.0)]


def test_doppler_caliper_no_records_without_roi(owner: FakeViewer) -> None:
    owner.doppler = FakeDoppler(roi=False)
    m = _doppler_measurement()
    owner._stored_linear_measurements[("Dist1", 2)] = m
    owner.label_picker_owner = FakePicker(("caliper", ("Dist1", 2)))
    apply_picked_label(owner, SimpleNamespace(target_label="PSV", kind="peak"))
    assert owner.doppler.overlay.mapping.peaks == []
    assert owner.calls == ["emit", "render_calipers", "overlays"]


def test_caliper_target_requires_tuple_ref(owner: FakeViewer) -> None:
    m = LinearMeasurement(label="Dist1", pixel_length=10.0, millimeter_length=1.0, frame_index=2)
    owner._stored_linear_measurements[("Dist1", 2)] = m
    owner.label_picker_owner = FakePicker(("caliper", "not-a-tuple"))
    apply_picked_label(owner, SimpleNamespace(target_label="X"))
    assert ("Dist1", 2) in owner._stored_linear_measurements
    assert owner.calls == []


# ── trace branch ─────────────────────────────────────────────────────


def test_trace_relabel_updates_summary(owner: FakeViewer) -> None:
    owner.doppler.metrics = SimpleNamespace(vti_cm=4.0)
    owner.label_picker_owner = FakePicker(("trace", "t-1"))
    apply_picked_label(owner, SimpleNamespace(target_label="VTI"))
    assert owner.doppler.overlay.relabels == [("VTI", "t-1")]
    assert owner._measurement_label.text == "summary:old"


def test_trace_relabel_failure_is_silent(owner: FakeViewer) -> None:
    owner.doppler.overlay.relabel_result = False
    owner.doppler.metrics = SimpleNamespace(vti_cm=4.0)
    owner.label_picker_owner = FakePicker(("trace", "t-1"))
    apply_picked_label(owner, SimpleNamespace(target_label="VTI"))
    assert owner._measurement_label.text == ""


def test_trace_relabel_without_metrics(owner: FakeViewer) -> None:
    owner.label_picker_owner = FakePicker(("trace", "t-1"))
    apply_picked_label(owner, SimpleNamespace(target_label="VTI"))
    assert owner._measurement_label.text == ""


def test_trace_peak_prefixes_flow_site(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("echo_personal_tool.domain.doppler_catalog.flow_site_from_peak_label", lambda label: "АСА")
    owner.doppler.metrics = SimpleNamespace(vti_cm=4.0)
    owner.label_picker_owner = FakePicker(("trace", "t-1"))
    apply_picked_label(owner, SimpleNamespace(target_label="PSV", kind="peak"))
    assert owner.doppler.overlay.relabels == [("АСА VTI", "t-1")]


def test_trace_peak_without_site_keeps_label(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("echo_personal_tool.domain.doppler_catalog.flow_site_from_peak_label", lambda label: None)
    owner.doppler.metrics = SimpleNamespace(vti_cm=4.0)
    owner.label_picker_owner = FakePicker(("trace", "t-1"))
    apply_picked_label(owner, SimpleNamespace(target_label="VTI", kind="peak"))
    assert owner.doppler.overlay.relabels == [("VTI", "t-1")]
