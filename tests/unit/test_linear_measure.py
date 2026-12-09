"""Unit tests for the linear-measurement seam.

``linear_measure`` turns two picked endpoints into a
``LinearMeasurement`` (Doppler caliper first, M-mode axes, panel
spacing with the spectral-zone guard) and commits it with the
scanner-like re-arm state machine (sequence chain, multi-segment
finish, repeat mode, free-caliper picker offer).  These tests use a
recording fake owner, so the spacing choices, the axis overrides and
the re-arm branches stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.presentation.viewer import linear_measure as lm
from echo_personal_tool.presentation.viewer.linear_measure import (
    _is_generic_dist_label,
    commit_linear_measurement_from_endpoints,
    linear_measurement_from_endpoints,
    pixel_spacing_for_linear_label,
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


class FakeViewer:
    """Recording stand-in for every hook the module touches."""

    def __init__(self) -> None:
        self._vertical_caliper_labels: set[str] = set()
        self._horizontal_time_caliper_labels: set[str] = set()
        self._current_state: Any = SimpleNamespace(instance=None, effective_pixel_spacing=(0.1, 0.1))
        self._vessel_measurement_mode = False
        self._tenth_mm_precision = False
        self.doppler = SimpleNamespace(caliper_measurement=lambda s, e, l: None)
        self.mmode = SimpleNamespace(calibration_state=None)
        self._resolve_panels_result: Any = None
        self._stored_linear_measurements: dict[tuple[str, int], LinearMeasurement] = {}
        self._measurement_label = FakeLabel()
        self._length_display_unit = "mm"
        self._current_caliper_label_value = "Dist1"
        self._caliper_sequence: list[str] = []
        self._caliper_sequence_size = 1
        self._caliper_repeat_mode = False
        self._caliper_unchained_sequence = False
        self._dist_serial = 3
        self._linear_caliper_active = True
        self._linear_caliper_start: Any = (0.0, 0.0)
        self._syncing_state = False
        self.linear_caliper_sequence_completed = FakeSignal()
        self.instance_uid: Any = "uid-1"
        self.frame_index: Any = 4
        self.picker_offers: list[Any] = []
        self.calls: list[str] = []
        self.set_labels: list[str] = []

    def _resolve_frame_panels(self) -> Any:
        return self._resolve_panels_result

    def _current_caliper_label(self) -> str:
        return self._current_caliper_label_value

    def _linear_measurement_key(self, m: Any) -> tuple[str, int]:
        return (m.label, m.frame_index if m.frame_index is not None else -1)

    def _contour_frame_index(self) -> Any:
        return self.frame_index

    def current_instance_uid(self) -> Any:
        return self.instance_uid

    def _emit_stored_linear_measurements(self) -> None:
        self.calls.append("emit")

    def _render_persistent_linear_calipers(self) -> None:
        self.calls.append("render")

    def _refresh_frame_overlays(self) -> None:
        self.calls.append("overlays")

    def _clear_linear_caliper_graphics(self) -> None:
        self.calls.append("clear_graphics")

    def _set_caliper_label(self, label: str) -> None:
        self.set_labels.append(label)
        self._current_caliper_label_value = label

    def _update_linear_caliper_preview(self, start: Any, end: Any) -> None:
        self.calls.append(f"preview:{start},{end}")

    def _update_linear_caliper_label_preview_from_state(self) -> None:
        self.calls.append("label_preview")

    def _sync_persistent_loupe(self) -> None:
        self.calls.append("loupe")

    def _open_label_picker_for_caliper(self, key: Any, measurement: Any) -> None:
        self.picker_offers.append((key, measurement))


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


# ── _is_generic_dist_label ───────────────────────────────────────────


def test_is_generic_dist_label() -> None:
    assert _is_generic_dist_label("Dist1") is True
    assert _is_generic_dist_label("Dist") is True
    assert _is_generic_dist_label("Time1") is False
    assert _is_generic_dist_label("") is False


# ── pixel spacing ────────────────────────────────────────────────────


def test_spacing_none_for_vertical_labels(owner: FakeViewer) -> None:
    owner._vertical_caliper_labels = {"M1"}
    assert pixel_spacing_for_linear_label(owner, "M1", (0, 0), (10, 10)) is None
    assert pixel_spacing_for_linear_label(owner, "Dist1", (0, 0), (10, 10)) is not None


def test_spacing_from_calibrations_bbox(owner: FakeViewer) -> None:
    selected = SimpleNamespace(spacing=(0.2, 0.3))
    owner._current_state = SimpleNamespace(
        instance=SimpleNamespace(calibrations=[object()]),
        calibration_for_geometry=lambda bbox: SimpleNamespace(context=selected),
    )
    assert pixel_spacing_for_linear_label(owner, "Dist1", (1, 2), (5, 8)) == (0.2, 0.3)


def test_spacing_none_when_no_context_selected(owner: FakeViewer) -> None:
    owner._current_state = SimpleNamespace(
        instance=SimpleNamespace(calibrations=[object()]),
        calibration_for_geometry=lambda bbox: SimpleNamespace(context=None),
    )
    assert pixel_spacing_for_linear_label(owner, "Dist1", (1, 2), (5, 8)) is None


def test_spacing_from_b_panel_row_and_col(owner: FakeViewer) -> None:
    panel = SimpleNamespace(vertical_mm_per_pixel=0.1, horizontal_mm_per_pixel=0.2)
    owner._resolve_panels_result = SimpleNamespace(b_mode_panel_at=lambda x, y: panel)
    assert pixel_spacing_for_linear_label(owner, "Dist1", (0, 0), (10, 4)) == (0.1, 0.2)


def test_spacing_from_b_panel_row_only(owner: FakeViewer) -> None:
    panel = SimpleNamespace(vertical_mm_per_pixel=0.1, horizontal_mm_per_pixel=None)
    owner._resolve_panels_result = SimpleNamespace(b_mode_panel_at=lambda x, y: panel)
    assert pixel_spacing_for_linear_label(owner, "Dist1", (0, 0), (10, 4)) == (0.1, 0.1)


def test_spacing_spectral_zone_falls_through(owner: FakeViewer) -> None:
    owner._resolve_panels_result = SimpleNamespace(b_mode_panel_at=lambda x, y: None)
    owner._current_state = SimpleNamespace(instance=None, effective_pixel_spacing=(0.5, 0.5))
    assert pixel_spacing_for_linear_label(owner, "Dist1", (0, 0), (10, 4)) == (0.5, 0.5)


def test_spacing_without_state_is_none(owner: FakeViewer) -> None:
    owner._current_state = None
    assert pixel_spacing_for_linear_label(owner, "Dist1", (0, 0), (10, 4)) is None


# ── measurement construction ─────────────────────────────────────────


def test_doppler_measurement_wins(owner: FakeViewer) -> None:
    dm = LinearMeasurement(label="Dist1", pixel_length=9.0, millimeter_length=None)
    owner.doppler = SimpleNamespace(caliper_measurement=lambda s, e, l: dm)
    result = linear_measurement_from_endpoints(owner, (0, 0), (3, 4), "Dist1")
    assert result is dm


def test_spatial_only_skips_doppler(owner: FakeViewer) -> None:
    owner.doppler = SimpleNamespace(caliper_measurement=lambda s, e, l: pytest.fail("must not be called"))
    result = linear_measurement_from_endpoints(owner, (0, 0), (3, 4), "Dist1", spatial_only=True)
    assert result.pixel_length == 5.0


def test_vessel_mode_skips_doppler(owner: FakeViewer) -> None:
    owner._vessel_measurement_mode = True
    result = linear_measurement_from_endpoints(owner, (0, 0), (3, 4), "Dist1")
    assert result.pixel_length == 5.0
    assert result.submillimeter is True


def test_vertical_mmode_label_uses_dy(owner: FakeViewer) -> None:
    owner._vertical_caliper_labels = {"M1"}
    owner.mmode = SimpleNamespace(calibration_state=SimpleNamespace(vertical_mm_per_pixel=0.4))
    result = linear_measurement_from_endpoints(owner, (10, 0), (10, 25), "M1")
    assert result.millimeter_length == pytest.approx(10.0)
    assert result.time_ms is None


def test_horizontal_time_label_uses_dx(owner: FakeViewer) -> None:
    owner._horizontal_time_caliper_labels = {"T1"}
    owner.mmode = SimpleNamespace(calibration_state=SimpleNamespace(horizontal_ms_per_pixel=2.5))
    result = linear_measurement_from_endpoints(owner, (0, 5), (30, 5), "T1")
    assert result.time_ms == pytest.approx(75.0)
    assert result.millimeter_length is None


def test_spatial_label_uses_pixel_spacing(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 42.0)
    result = linear_measurement_from_endpoints(owner, (0, 0), (10, 0), "Dist1")
    assert result.millimeter_length == 42.0


def test_spatial_label_without_spacing_has_none(owner: FakeViewer) -> None:
    owner._current_state = None
    result = linear_measurement_from_endpoints(owner, (0, 0), (10, 0), "Dist1")
    assert result.millimeter_length is None


def test_measurement_metadata(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 1.0)
    owner.instance_uid = None
    owner._tenth_mm_precision = True
    result = linear_measurement_from_endpoints(owner, (1, 1), (4, 5), "Dist1")
    assert result.label == "Dist1"
    assert result.pixel_length == 5.0
    assert result.frame_index == 4
    assert result.sop_instance_uid == ""
    assert result.start == (1, 1) or result.start == (1.0, 1.0)
    assert result.submillimeter is True


# ── commit ───────────────────────────────────────────────────────────


def test_commit_stores_and_disarms(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 5.0)
    commit_linear_measurement_from_endpoints(owner, (0, 0), (10, 0))
    key = ("Dist1", 4)
    assert key in owner._stored_linear_measurements
    m = owner._stored_linear_measurements[key]
    assert owner._measurement_label.text == m.display_text(length_unit="mm")
    assert owner.calls == ["emit", "render", "overlays", "clear_graphics", "loupe"]
    assert owner._linear_caliper_active is False
    assert owner._linear_caliper_start is None
    assert len(owner.picker_offers) == 1  # free generic caliper offers the picker


def test_commit_repeat_mode_rearms_with_next_dist(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 5.0)
    owner._caliper_repeat_mode = True
    commit_linear_measurement_from_endpoints(owner, (0, 0), (10, 0))
    assert owner.set_labels == ["Dist3"]
    assert owner._dist_serial == 4
    assert owner._current_caliper_label_value == "Dist3"
    assert owner._linear_caliper_active is True
    assert owner._linear_caliper_start is None
    assert "label_preview" in owner.calls


def test_commit_sequence_chain_starts_next_segment(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    """Anatomical sequences stay chained (Teichholz: «МЖП» → «КДР» → «ЗСЛЖ»)."""
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 5.0)
    owner._caliper_sequence = ["Dist7", "Dist8"]
    owner._caliper_sequence_size = 2
    commit_linear_measurement_from_endpoints(owner, (0, 0), (10, 0))
    assert owner.set_labels == ["Dist7"]
    assert owner._caliper_sequence == ["Dist8"]
    assert owner._linear_caliper_start == (10, 0)
    assert owner._linear_caliper_active is True
    assert "preview:(10, 0),(10, 0)" in owner.calls
    assert owner._measurement_label.text == tr_chain_prompt("Dist7")


def test_commit_independent_sequence_starts_each_segment_clean(
    owner: FakeViewer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """«Объём по трём измерениям»: the width is not glued to the length's end.

    The three dimensions are whole lengths of one organ, so the next segment
    must wait for its own first click instead of starting at the previous end.
    """
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 5.0)
    owner._caliper_unchained_sequence = True
    owner._caliper_sequence = ["ORGAN-VOL-2"]
    owner._caliper_sequence_size = 2
    commit_linear_measurement_from_endpoints(owner, (0, 0), (10, 0))
    assert owner.set_labels == ["ORGAN-VOL-2"]
    assert owner._caliper_sequence == []
    assert owner._linear_caliper_start is None
    assert owner._linear_caliper_active is True
    assert "preview:(10, 0),(10, 0)" not in owner.calls
    assert owner._measurement_label.text == tr_start_prompt("ORGAN-VOL-2")


def test_a_finished_independent_sequence_clears_the_mode(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 5.0)
    owner._caliper_unchained_sequence = True
    owner._caliper_sequence_size = 2
    commit_linear_measurement_from_endpoints(owner, (0, 0), (10, 0))
    assert owner._caliper_unchained_sequence is False
    assert owner.linear_caliper_sequence_completed.emitted == [()]


def tr_start_prompt(label: str) -> str:
    from echo_personal_tool.application.localization import tr

    return tr("viewer.linear_caliper_click_start", label=label)


def tr_chain_prompt(label: str) -> str:
    from echo_personal_tool.application.localization import tr

    return tr("viewer.linear_caliper_click_end", label=label)


def test_commit_sequence_finish_emits_signal(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 5.0)
    owner._caliper_sequence_size = 3
    commit_linear_measurement_from_endpoints(owner, (0, 0), (10, 0))
    assert owner._caliper_sequence_size == 0
    assert owner._linear_caliper_active is False
    assert owner.linear_caliper_sequence_completed.emitted == [()]


def test_commit_sequence_finish_suppressed_while_syncing(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 5.0)
    owner._caliper_sequence_size = 3
    owner._syncing_state = True
    commit_linear_measurement_from_endpoints(owner, (0, 0), (10, 0))
    assert owner.linear_caliper_sequence_completed.emitted == []


def test_commit_free_caliper_offers_picker(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 5.0)
    commit_linear_measurement_from_endpoints(owner, (0, 0), (10, 0))
    assert len(owner.picker_offers) == 1
    key, measurement = owner.picker_offers[0]
    assert key == ("Dist1", 4)
    assert measurement is owner._stored_linear_measurements[key]


def test_commit_named_label_skips_picker(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 5.0)
    owner._current_caliper_label_value = "ЛПЖ"
    commit_linear_measurement_from_endpoints(owner, (0, 0), (10, 0))
    assert owner.picker_offers == []


def test_commit_sequence_chain_skips_picker(owner: FakeViewer, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lm, "pixel_to_mm_length", lambda px, deg, spacing: 5.0)
    owner._caliper_sequence = ["Dist7"]
    owner._caliper_sequence_size = 2
    commit_linear_measurement_from_endpoints(owner, (0, 0), (10, 0))
    assert owner.picker_offers == []
