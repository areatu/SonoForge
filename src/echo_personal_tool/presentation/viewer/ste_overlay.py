"""STE (speckle-tracking) overlay controller extracted from ``ViewerWidget``.

Seam of the ViewerWidget decomposition: the controller owns the current
:class:`~echo_personal_tool.domain.models.speckle.StrainResult` shown in the
viewer and everything derived from it —

* ``refresh`` decides, for the frame on screen, what the overlay draws
  (kernels, segment names, ED→ES displacements, strain colour map,
  round-trip verification marks, phase contours, dynamic myocardial zone);
* ``resmooth`` re-runs trajectory smoothing with a new smoothness factor
  and recomputes the strain curves from the raw tracking output.

The controller owns no Qt objects — the sink is the overlay's ``show_*``
surface, the frame index and the localisation come from the owner, the
pixel spacing is passed per call.  ``ViewerWidget`` keeps the overlay
widget, the STE sensitivity badge and the public API.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any, Protocol

import numpy as np

from echo_personal_tool.domain.models.speckle import StrainResult, TrackingKernel


class SteOverlaySink(Protocol):
    """The ``show_*`` surface of :class:`~echo_personal_tool.presentation.speckle_overlay.SpeckleOverlay`."""

    def show_kernels(
        self,
        kernels: list[TrackingKernel],
        valid_mask: np.ndarray | None = None,
        ncc_scores: np.ndarray | None = None,
        positions: np.ndarray | None = None,
    ) -> None: ...

    def show_segment_labels(
        self,
        kernels: list[TrackingKernel],
        positions: np.ndarray | None = None,
    ) -> None: ...

    def show_ed_es_displacements(
        self,
        ed_contour: np.ndarray | None,
        es_contour: np.ndarray | None,
    ) -> None: ...

    def show_strain_color_map(
        self,
        kernels: list[TrackingKernel],
        strain_values: np.ndarray,
        positions: np.ndarray | None = None,
    ) -> None: ...

    def show_verification_marks(
        self,
        positions: np.ndarray | None,
        rejected: np.ndarray | None,
        unverified: np.ndarray | None,
        legend: str = "",
    ) -> None: ...

    def show_phase_contours(
        self,
        ed_contour: np.ndarray | None,
        es_contour: np.ndarray | None,
    ) -> None: ...

    def show_myocardial_zone_dynamic(self, endo_pts: np.ndarray) -> None: ...


class SteOverlayController:
    """STE overlay decisions and math; the widget keeps the result storage.

    The controller is stateless on purpose: every call receives the
    result it should work on, so the widget stays the single owner of
    the displayed state and no second copy can drift.
    """

    def __init__(
        self,
        sink: SteOverlaySink,
        frame_provider: Callable[[], int | None],
        tr_func: Callable[..., str],
    ) -> None:
        self._sink = sink
        self._frame_provider = frame_provider
        self._tr = tr_func

    def refresh(self, result: object) -> None:
        """Update kernel markers for the currently displayed frame."""
        if not isinstance(result, StrainResult):
            return

        frame = self._frame_provider()
        if frame is None:
            return

        ed_index = result.ed_index
        es_index = result.es_index
        phase_lo = result.tracking_window_start
        phase_hi = result.tracking_window_end
        if phase_hi < phase_lo:
            phase_lo = min(ed_index, es_index)
            phase_hi = max(ed_index, es_index)
        ncc_threshold = result.ncc_threshold

        if result.tracked_positions_all is None or result.ncc_all_frames is None:
            es_positions = result.tracked_es_positions
            ed_positions = result.tracked_ed_positions
            ncc = result.es_ncc_scores or result.last_ncc_scores
            valid = result.es_valid_mask or result.last_valid_mask
            if result.kernels and es_positions is not None:
                self._sink.show_kernels(result.kernels, valid, ncc, positions=es_positions)
                # Segment names sit on the wall they measure (documentation §5.3 п.4).
                self._sink.show_segment_labels(result.kernels, es_positions)
            if ed_positions is not None and es_positions is not None:
                endo_mask = [i for i, k in enumerate(result.kernels) if k.layer == "endo"]
                if endo_mask:
                    self._sink.show_ed_es_displacements(ed_positions[endo_mask], es_positions[endo_mask])
            if result.kernels and result.per_kernel_longitudinal is not None and es_positions is not None:
                self._sink.show_strain_color_map(result.kernels, result.per_kernel_longitudinal, positions=es_positions)
            self._sink.show_verification_marks(None, None, None)
            self._sink.show_phase_contours(result.ed_contour, result.es_contour)
            return

        has_tracked = 0 <= frame < result.tracked_positions_all.shape[0] and np.any(
            np.isfinite(result.tracked_positions_all[frame, :, 0])
        )
        if not (phase_lo <= frame <= phase_hi) or not has_tracked:
            self._sink.show_kernels([], None, None)
            self._sink.show_segment_labels([], None)
            self._sink.show_ed_es_displacements(None, None)
            self._sink.show_strain_color_map([], np.array([]))
            self._sink.show_verification_marks(None, None, None)
            self._sink.show_phase_contours(result.ed_contour, result.es_contour)
            return

        positions = result.tracked_positions_all[frame]
        ncc = result.ncc_all_frames[frame]
        valid = np.isfinite(ncc) & (ncc >= ncc_threshold)

        if result.kernels:
            self._sink.show_kernels(result.kernels, valid, ncc, positions=positions)
            self._sink.show_segment_labels(result.kernels, positions)

        # Round-trip verdicts for the frame on screen (clinical review Q6): the
        # reader sees where the drawn contour is not backed by the image, judged
        # by the same gate the report counted with.
        closure = result.closure_all_frames
        gate_px = float(getattr(result, "closure_gate_px", 0.0) or 0.0)
        if closure is not None and gate_px > 0.0 and 0 <= frame < closure.shape[0]:
            row = np.asarray(closure[frame], dtype=np.float64)
            rejected = np.isfinite(row) & (row > gate_px)
            unverified = ~np.isfinite(row)
            n_rejected, n_unverified = int(np.sum(rejected)), int(np.sum(unverified))
            legend = (
                self._tr(
                    "strain.overlay_verification",
                    rejected=n_rejected,
                    unverified=n_unverified,
                )
                if (n_rejected or n_unverified)
                else ""
            )
            self._sink.show_verification_marks(positions, rejected, unverified, legend)
        else:
            self._sink.show_verification_marks(None, None, None)

        endo_indices = [i for i, k in enumerate(result.kernels) if k.layer == "endo"]
        if endo_indices and frame != ed_index:
            ed_positions = result.tracked_positions_all[ed_index]
            self._sink.show_ed_es_displacements(
                ed_positions[endo_indices],
                positions[endo_indices],
            )
        else:
            self._sink.show_ed_es_displacements(None, None)

        if endo_indices:
            sorted_endo = sorted(endo_indices, key=lambda i: result.kernels[i].node_index)
            sorted_pts = positions[sorted_endo, :]
            self._sink.show_myocardial_zone_dynamic(sorted_pts)

            ed_positions = result.tracked_positions_all[ed_index]
            ed_sorted = ed_positions[sorted_endo, :]
            self._sink.show_phase_contours(ed_sorted, sorted_pts)

        if result.kernels and result.per_kernel_longitudinal is not None:
            self._sink.show_strain_color_map(
                result.kernels,
                result.per_kernel_longitudinal,
                positions=positions,
            )
        else:
            self._sink.show_strain_color_map([], np.array([]))

    def resmooth(
        self,
        result: object,
        smoothness: float,
        pixel_spacing: tuple[float, float],
    ) -> StrainResult | None:
        """Re-smooth trajectories with a new smoothness factor; ``None`` = keep the old result."""
        if not isinstance(result, StrainResult):
            return None
        if result.raw_tracked_positions is None:
            return None

        from echo_personal_tool.domain.services.strain_computation import (
            apply_drift_compensation,
            compute_gls,
            compute_weighted_longitudinal_strain_gl,
            compute_weighted_radial_strain_gl,
        )
        from echo_personal_tool.domain.services.tracking_smoothing import (
            re_smooth_trajectories,
        )

        raw = result.raw_tracked_positions
        ncc = result.ncc_all_frames
        if raw is None or ncc is None:
            return None

        # raw/ncc are full-cine arrays with NaN outside the tracked window;
        # smoothing must run on the window slice only (splines and the
        # Savitzky-Golay filter cannot handle NaN rows).  No motion model is
        # applied here: it is gated off in the worker by default (issue #7,
        # honest tracking) and would fabricate displacement on re-smooth.
        ws = int(result.tracking_window_start)
        we = int(result.tracking_window_end)
        raw_win = raw[ws : we + 1]
        ncc_win = ncc[ws : we + 1]
        if raw_win.size == 0 or not np.all(np.isfinite(raw_win)):
            return None
        smoothed = re_smooth_trajectories(raw_win, ncc_win, result.kernels, smoothness)

        n_frames = raw.shape[0]
        tracked = np.full_like(raw, np.nan)
        tracked[ws : we + 1] = smoothed

        ps = pixel_spacing
        endo_indices = [i for i, k in enumerate(result.kernels) if k.layer == "endo"]
        epi_indices = [i for i, k in enumerate(result.kernels) if k.layer == "epi"]
        local_ed = result.ed_index - result.tracking_window_start
        local_es = result.es_index - result.tracking_window_start
        ed_ncc = ncc_win[local_ed].copy() if local_ed < len(ncc_win) else np.ones(ncc.shape[1])

        window_long = compute_weighted_longitudinal_strain_gl(smoothed, local_ed, ps, endo_indices, ed_ncc)
        if result.drift_compensation_applied:
            window_long = apply_drift_compensation(window_long, local_ed, local_es)
        from echo_personal_tool.application.workers.speckle_worker import _embed_window_curve

        longitudinal = _embed_window_curve(
            window_long,
            n_frames,
            result.tracking_window_start,
            result.tracking_window_end,
        )

        n_pairs = min(len(endo_indices), len(epi_indices))
        if n_pairs > 0:
            window_radial = compute_weighted_radial_strain_gl(
                smoothed,
                local_ed,
                ps,
                endo_indices[:n_pairs],
                epi_indices[:n_pairs],
                ed_ncc,
            )
            radial = _embed_window_curve(
                window_radial,
                n_frames,
                result.tracking_window_start,
                result.tracking_window_end,
            )
        else:
            radial = np.full(n_frames, np.nan)

        return replace(
            result,
            longitudinal=longitudinal,
            radial=radial,
            gls=compute_gls(window_long, local_ed, local_es),
            tracked_positions_all=tracked,
            tracked_es_positions=smoothed[local_es].copy()
            if local_es < smoothed.shape[0]
            else result.tracked_es_positions,
            tracked_ed_positions=smoothed[local_ed].copy()
            if local_ed < smoothed.shape[0]
            else result.tracked_ed_positions,
        )


def show_speckle_result(v: Any, result: object) -> None:
    """Display the speckle-tracking overlay from a StrainResult."""
    from echo_personal_tool.domain.models.speckle import StrainResult

    if not isinstance(result, StrainResult):
        return
    v._speckle_result = result
    v._refresh_speckle_overlay_for_current_frame()
    v._speckle_overlay.show()

    if result.raw_tracked_positions is not None:
        v._ste_sensitivity.set_smoothness(1.0)
        v._ste_sensitivity.show()
        v._position_ste_overlay()
    else:
        v._ste_sensitivity.hide()
