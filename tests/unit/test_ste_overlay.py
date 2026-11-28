"""Unit tests for the STE overlay controller seam.

``SteOverlayController`` owns the displayed ``StrainResult`` and decides
what the overlay draws for the frame on screen; ``resmooth`` re-runs
trajectory smoothing and recomputes the strain curves.  These tests use a
recording sink and tiny synthetic tracking arrays, so the frame-window
decisions, the verification legend and the re-smoothing contract stay
pinned without a running viewer.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from echo_personal_tool.domain.models.speckle import StrainResult, TrackingKernel
from echo_personal_tool.presentation.viewer.ste_overlay import SteOverlayController


class RecordingSink:
    """Records every ``show_*`` call with its arguments."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    def show_kernels(
        self,
        kernels: list[TrackingKernel],
        valid_mask: np.ndarray | None = None,
        ncc_scores: np.ndarray | None = None,
        positions: np.ndarray | None = None,
    ) -> None:
        self.calls.append(("kernels", (kernels,), {"valid": valid_mask, "ncc": ncc_scores, "positions": positions}))

    def show_segment_labels(
        self,
        kernels: list[TrackingKernel],
        positions: np.ndarray | None = None,
    ) -> None:
        self.calls.append(("labels", (kernels,), {"positions": positions}))

    def show_ed_es_displacements(self, ed_contour: np.ndarray, es_contour: np.ndarray) -> None:
        self.calls.append(("displacements", (ed_contour, es_contour), {}))

    def show_strain_color_map(
        self,
        kernels: list[TrackingKernel],
        strain_values: np.ndarray,
        positions: np.ndarray | None = None,
    ) -> None:
        self.calls.append(("color_map", (kernels, strain_values), {"positions": positions}))

    def show_verification_marks(
        self,
        positions: np.ndarray | None,
        rejected: np.ndarray | None,
        unverified: np.ndarray | None,
        legend: str = "",
    ) -> None:
        self.calls.append(("verification", (positions, rejected, unverified), {"legend": legend}))

    def show_phase_contours(self, ed_contour: np.ndarray | None, es_contour: np.ndarray | None) -> None:
        self.calls.append(("phase_contours", (ed_contour, es_contour), {}))

    def show_myocardial_zone_dynamic(self, endo_pts: np.ndarray) -> None:
        self.calls.append(("zone_dynamic", (endo_pts,), {}))

    def names(self) -> list[str]:
        return [name for name, _, _ in self.calls]


def tr_func(key: str, **kwargs: int) -> str:
    return f"{key}:{kwargs.get('rejected', 0)}:{kwargs.get('unverified', 0)}"


def make_kernel(index: int, layer: str = "endo") -> TrackingKernel:
    return TrackingKernel(center=(float(index), 0.0), node_index=index, layer=layer)


def make_tracked_result(**overrides: Any) -> StrainResult:
    """Two-frame full-cine result with a 2-frame tracked window, 3 kernels."""
    kernels = [make_kernel(0), make_kernel(1, "epi"), make_kernel(2, "epi")]
    tracked = np.full((2, 3, 2), np.nan)
    tracked[0] = [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0)]
    tracked[1] = [(0.0, 1.0), (1.0, 1.0), (2.0, 1.0)]
    ncc = np.full((2, 3), 0.9)
    base = StrainResult(
        longitudinal=np.zeros(2),
        radial=np.zeros(2),
        gls=-10.0,
        kernels=kernels,
        ed_index=0,
        es_index=1,
        tracked_positions_all=tracked,
        tracked_ed_positions=tracked[0].copy(),
        tracked_es_positions=tracked[1].copy(),
        ncc_all_frames=ncc,
        per_kernel_longitudinal=np.array([-5.0, -4.0, -6.0]),
        tracking_window_start=0,
        tracking_window_end=1,
        ncc_threshold=0.3,
    )
    return replace(base, **overrides)


@pytest.fixture()
def sink() -> RecordingSink:
    return RecordingSink()


@pytest.fixture()
def frame() -> list[int | None]:
    return [0]


@pytest.fixture()
def controller(sink: RecordingSink, frame: list[int | None]) -> SteOverlayController:
    return SteOverlayController(sink=sink, frame_provider=lambda: frame[0], tr_func=tr_func)


def test_refresh_without_result_is_a_no_op(sink: RecordingSink, controller: SteOverlayController) -> None:
    controller.refresh(None)
    assert sink.calls == []


def test_refresh_with_non_strain_result_is_a_no_op(sink: RecordingSink, controller: SteOverlayController) -> None:
    controller.refresh(object())  # simulate the legacy test poke
    assert sink.calls == []


def test_refresh_without_frame_index_is_a_no_op(
    sink: RecordingSink, frame: list[int | None], controller: SteOverlayController
) -> None:
    frame[0] = None
    controller.refresh(make_tracked_result())
    assert sink.calls == []


def test_legacy_result_draws_es_positions_and_phase_contours(
    sink: RecordingSink, controller: SteOverlayController
) -> None:
    """A result without full-cine arrays falls back to the ES snapshot path."""
    legacy = StrainResult(
        longitudinal=np.zeros(1),
        radial=np.zeros(1),
        gls=-10.0,
        kernels=[make_kernel(0)],
        tracked_es_positions=np.array([[1.0, 1.0]]),
        tracked_ed_positions=np.array([[0.0, 0.0]]),
        ed_contour=np.zeros((3, 2)),
        es_contour=np.ones((3, 2)),
    )
    controller.refresh(legacy)
    names = sink.names()
    assert names.count("kernels") == 1
    assert names.count("labels") == 1
    assert names.count("displacements") == 1
    assert names.count("verification") == 1
    assert names.count("phase_contours") == 1
    verification = next(args for name, args, _ in sink.calls if name == "verification")
    assert verification == (None, None, None)


def test_out_of_window_frame_clears_markers_but_keeps_phase_contours(
    sink: RecordingSink, frame: list[int | None], controller: SteOverlayController
) -> None:
    result = make_tracked_result(tracking_window_start=0, tracking_window_end=0)
    frame[0] = 1  # outside the tracked window
    controller.refresh(result)
    names = sink.names()
    assert "zone_dynamic" not in names
    verification = [args for name, args, _ in sink.calls if name == "verification"]
    assert verification == [(None, None, None)]
    contours = [args for name, args, _ in sink.calls if name == "phase_contours"]
    assert contours == [(result.ed_contour, result.es_contour)]


def test_in_window_frame_draws_full_marker_set(sink: RecordingSink, frame: list[int | None], controller) -> None:
    result = make_tracked_result()
    frame[0] = 1
    controller.refresh(result)
    names = sink.names()
    for expected in (
        "kernels",
        "labels",
        "verification",
        "displacements",
        "zone_dynamic",
        "phase_contours",
        "color_map",
    ):
        assert expected in names, names
    kernels_call = next(kw for name, _, kw in sink.calls if name == "kernels")
    assert kernels_call["positions"] is not None
    # Frame 1 != ED index: ED->ES displacement arrows are drawn.
    displacements = [args for name, args, _ in sink.calls if name == "displacements"]
    assert len(displacements) == 1
    assert displacements[0][0] is not None and displacements[0][1] is not None


def test_verification_legend_counts_rejected_and_unverified(
    sink: RecordingSink, frame: list[int | None], controller: SteOverlayController
) -> None:
    closure = np.array([[0.0, 2.0, np.nan]])  # one rejected (over gate), one unverified, one fine
    result = make_tracked_result(closure_all_frames=closure, closure_gate_px=1.0)
    frame[0] = 0
    controller.refresh(result)
    verification = [kw for name, _, kw in sink.calls if name == "verification"]
    assert verification[-1]["legend"] == "strain.overlay_verification:1:1"
    rejected = [args for name, args, _ in sink.calls if name == "verification"][-1]
    assert list(rejected[1]) == [False, True, False]
    assert list(rejected[2]) == [False, False, True]


def test_no_closure_data_clears_verification_marks(
    sink: RecordingSink, frame: list[int | None], controller: SteOverlayController
) -> None:
    frame[0] = 0
    controller.refresh(make_tracked_result())
    verification = [args for name, args, _ in sink.calls if name == "verification"]
    assert verification[-1] == (None, None, None)


# ── resmooth ─────────────────────────────────────────────────────────


def test_resmooth_without_raw_positions_returns_none(controller: SteOverlayController) -> None:
    result = make_tracked_result()
    assert controller.resmooth(result, 0.5, (0.1, 0.1)) is None


def test_resmooth_without_result_returns_none(controller: SteOverlayController) -> None:
    assert controller.resmooth(None, 0.5, (0.1, 0.1)) is None


def test_resmooth_produces_updated_curves_and_positions(controller: SteOverlayController) -> None:
    raw = np.full((2, 3, 2), np.nan)
    raw[0] = [(0.0, 0.0), (1.0, 0.0), (2.0, 0.0)]
    raw[1] = [(0.0, 1.0), (1.0, 1.0), (2.0, 1.0)]
    result = make_tracked_result(raw_tracked_positions=raw)
    new_result = controller.resmooth(result, 0.5, (0.1, 0.1))
    assert isinstance(new_result, StrainResult)
    assert new_result is not result
    # The tracked window is filled, the rest stays NaN.
    assert np.all(np.isfinite(new_result.tracked_positions_all[0]))
    assert np.all(np.isfinite(new_result.tracked_positions_all[1]))
    assert np.all(np.isnan(new_result.longitudinal[:0]))  # window covers all frames here
    assert np.isfinite(new_result.gls)
    assert new_result.tracked_ed_positions is not None
    assert new_result.tracked_es_positions is not None


def test_resmooth_with_nan_window_slice_returns_none(controller: SteOverlayController) -> None:
    raw = np.full((2, 3, 2), np.nan)
    result = make_tracked_result(raw_tracked_positions=raw)
    assert controller.resmooth(result, 0.5, (0.1, 0.1)) is None
