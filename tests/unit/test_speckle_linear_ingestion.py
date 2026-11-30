"""Unit tests for speckle-result display and linear ingestion (seam 59).

``ste_overlay.show_speckle_result`` accepts only a StrainResult, stores it,
refreshes the overlay and manages the sensitivity badge (shown only for raw
tracked positions).  ``linear_measure.add_linear_measurements`` inserts
externally measured calipers into the viewer's authoritative store and
re-renders.  Pure fakes.
"""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np

from echo_personal_tool.domain.models.speckle import StrainResult
from echo_personal_tool.presentation.viewer.linear_measure import add_linear_measurements
from echo_personal_tool.presentation.viewer.ste_overlay import show_speckle_result


def _strain_result(raw: bool = True) -> StrainResult:
    return StrainResult(
        longitudinal=np.zeros((2, 3)),
        radial=np.zeros((2, 3)),
        gls=-18.0,
        raw_tracked_positions=np.zeros((2, 3, 2)) if raw else None,
    )


def _ste_viewer(**kw) -> SimpleNamespace:
    v = SimpleNamespace()
    v.stored: list = []
    v.shown: list[int] = []
    v._speckle_overlay = SimpleNamespace(show=lambda: v.shown.append(1))
    v.badge_smoothness: list[float] = []
    v.badge_shown: list[int] = []
    v.badge_hidden: list[int] = []
    v._ste_sensitivity = SimpleNamespace(
        set_smoothness=lambda value: v.badge_smoothness.append(value),
        show=lambda: v.badge_shown.append(1),
        hide=lambda: v.badge_hidden.append(1),
    )
    v.positions: list[int] = []
    v._position_ste_overlay = lambda: v.positions.append(1)
    return v


def test_a_non_result_is_ignored() -> None:
    v = _ste_viewer()
    show_speckle_result(v, "not a result")
    assert v.stored == []
    assert v.shown == []


def test_a_result_is_stored_and_the_overlay_shown() -> None:
    v = _ste_viewer()
    result = _strain_result()
    counter = [0]

    def _refresh() -> None:
        counter[0] += 1

    v._refresh_speckle_overlay_for_current_frame = _refresh
    show_speckle_result(v, result)
    assert v._speckle_result is result
    assert v.shown == [1]
    assert counter == [1]


def test_raw_positions_show_the_sensitivity_badge() -> None:
    v = _ste_viewer()
    v._refresh_speckle_overlay_for_current_frame = lambda: None
    show_speckle_result(v, _strain_result(raw=True))
    assert v.badge_smoothness == [1.0]
    assert v.badge_shown == [1]
    assert v.positions == [1]
    assert v.badge_hidden == []


def test_smoothed_only_results_hide_the_badge() -> None:
    v = _ste_viewer()
    v._refresh_speckle_overlay_for_current_frame = lambda: None
    show_speckle_result(v, _strain_result(raw=False))
    assert v.badge_shown == []
    assert v.badge_hidden == [1]
    assert v.positions == []


def _linear_viewer() -> SimpleNamespace:
    v = SimpleNamespace()
    v._stored_linear_measurements: dict = {}
    v._linear_measurement_key = lambda m: (m.label, m.frame_index)
    v._emit_stored_linear_measurements = None
    counter = [0]

    def _emit() -> None:
        counter[0] += 1

    v._emit_stored_linear_measurements = _emit
    v.rendered = [0]

    def _render() -> None:
        v.rendered[0] += 1

    v._render_persistent_linear_calipers = _render
    v.overlays_refreshed = [0]

    def _refresh() -> None:
        v.overlays_refreshed[0] += 1

    v._refresh_frame_overlays = _refresh
    return v


def _measurement(label: str = "Dist1", frame: int = 3) -> SimpleNamespace:
    return SimpleNamespace(label=label, frame_index=frame)


def test_externally_measured_calipers_enter_the_store() -> None:
    v = _linear_viewer()
    add_linear_measurements(v, [_measurement("Dist1", 3), _measurement("Dist2", 5)])
    assert set(v._stored_linear_measurements) == {("Dist1", 3), ("Dist2", 5)}
    assert v._stored_linear_measurements[("Dist1", 3)].label == "Dist1"
    assert v.rendered == [1]
    assert v.overlays_refreshed == [1]


def test_an_empty_ingestion_is_a_no_op() -> None:
    v = _linear_viewer()
    add_linear_measurements(v, [])
    assert v._stored_linear_measurements == {}
    assert v.rendered == [0]
    assert v.overlays_refreshed == [0]


def test_a_same_key_measurement_replaces_the_previous_one() -> None:
    v = _linear_viewer()
    add_linear_measurements(v, [_measurement("Dist1", 3)])
    replacement = _measurement("Dist1", 3)
    replacement.endpoints = ((0.0, 0.0), (9.0, 9.0))
    add_linear_measurements(v, [replacement])
    assert v._stored_linear_measurements[("Dist1", 3)] is replacement
    assert v.rendered == [2]  # re-rendered on the replacement too
