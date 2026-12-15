"""Vendor-aware DICOM calibration bridge.

Integrates vendor profiles with the existing calibration pipeline.
Replaces vendor-specific workarounds in dicom_doppler_calibration.py
with profile-based dispatch.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import cast

import numpy as np
from pydicom.dataset import Dataset

from echo_personal_tool.domain.models.doppler_roi import (
    DopplerCalibrationState,
    DopplerKind,
    DopplerSpectrogramRoi,
)
from echo_personal_tool.domain.services.doppler_baseline import detect_baseline_y
from echo_personal_tool.domain.services.doppler_baseline_evidence import detect_baseline_robust
from echo_personal_tool.domain.services.doppler_calibration import calibration_from_roi_and_baseline
from echo_personal_tool.domain.services.doppler_grid_detector import detect_doppler_grid_lines
from echo_personal_tool.domain.services.roi_validator import validate_doppler_roi
from echo_personal_tool.domain.services.spectrogram_detector import detect_spectrogram_roi
from echo_personal_tool.domain.services.ultrasound_region_physics import (
    is_maybe_doppler_from_units,
    is_mmode_region,
    is_spectral_doppler_region,
)
from echo_personal_tool.imaging.samsung_tick_detector import (
    SamsungDopplerScales,
    TickDetectionResult,
    detect_samsung_doppler_scales,
    detect_ticks,
)
from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure
from echo_personal_tool.infrastructure.samsung_calibration_builder import SamsungTickCalibration
from echo_personal_tool.infrastructure.vendor_profiles.base import (
    Vendor,
    VendorProfile,
)
from echo_personal_tool.infrastructure.vendor_profiles.detector import detect_vendor
from echo_personal_tool.infrastructure.vendor_profiles.registry import get_profile_for_dataset

logger = logging.getLogger(__name__)


def _region_bounds(region: Dataset) -> tuple[float, float, float, float] | None:
    """Extract region bounding box."""
    min_x = region.get("RegionLocationMinX0")
    min_y = region.get("RegionLocationMinY0")
    max_x = region.get("RegionLocationMaxX1")
    max_y = region.get("RegionLocationMaxY1")
    if None in (min_x, min_y, max_x, max_y):
        return None
    return float(min_x), float(min_y), float(max_x), float(max_y)


def _matching_ge_spectral_bounds(
    regions: Sequence[Dataset] | None,
    selected_bounds: tuple[float, float, float, float],
) -> list[tuple[float, float, float, float]]:
    _, y0, _, y1 = selected_bounds
    candidates: list[tuple[float, float, float, float]] = []
    for region in regions or []:
        bounds = _region_bounds(region)
        if bounds is None or not is_spectral_doppler_region(region):
            continue
        _, y0_r, _, y1_r = bounds
        if abs(y0_r - y0) <= 2.0 and abs(y1_r - y1) <= 2.0:
            candidates.append(bounds)
    return candidates


def _merge_ge_spectral_regions(
    regions: Sequence[Dataset] | None,
    selected: Dataset,
) -> tuple[float, float, float, float] | None:
    """Join GE spectral regions split by a black scale strip."""
    selected_bounds = _region_bounds(selected)
    if selected_bounds is None:
        return None
    candidates = _matching_ge_spectral_bounds(regions, selected_bounds)
    if len(candidates) < 2:
        return selected_bounds
    return (
        min(bounds[0] for bounds in candidates),
        min(bounds[1] for bounds in candidates),
        max(bounds[2] for bounds in candidates),
        max(bounds[3] for bounds in candidates),
    )


def _samsung_panel_top_from_tags(dataset: Dataset, frame_height: float) -> float | None:
    """Best-guess spectral panel top from mis-tagged Samsung S:1 regions.

    Samsung RS85 mis-tags PW/CW Doppler as S:1 (2D) regions whose ``max_y``
    equals the boundary between the B-mode image and the spectral panel
    (observed 393, 473 on real RS85 captures). Use it when it plausibly lands
    inside the frame (30%-75% height), otherwise ``None`` (caller falls back
    to a pixel heuristic).
    """
    best_max_y: float | None = None
    regions = dataset.get("SequenceOfUltrasoundRegions")
    if not regions:
        return None
    for region in regions:
        if int(region.get("RegionSpatialFormat", 0) or 0) != 1:
            continue  # not the mis-tagged 2D region
        max_y = region.get("RegionLocationMaxY1")
        if max_y is None:
            continue
        max_y_f = float(max_y)
        if 0.30 * frame_height <= max_y_f <= 0.75 * frame_height:
            if best_max_y is None or max_y_f > best_max_y:
                best_max_y = max_y_f
    return best_max_y


def _compute_baseline_with_profile(
    profile: VendorProfile,
    region: Dataset,
    frame_height: int,
    frame_pixels: np.ndarray | None,
    roi: DopplerSpectrogramRoi,
) -> tuple[float, int]:
    """Compute baseline using vendor profile, falling back to pixel detection.

    Returns (baseline_y, velocity_sign): the sign is the vendor's tag-formula
    convention (+1 standard, -1 inverted) and is recorded on the state.
    """
    # 1. Try vendor-specific baseline computation
    try:
        result = profile.compute_baseline(region, frame_height, frame_pixels)
        if result.confidence >= 0.5:
            logger.debug(
                "Using vendor baseline: vendor=%s, y=%.1f, conf=%.2f, source=%s",
                profile.vendor.value,
                result.baseline_y,
                result.confidence,
                result.source,
            )
            return result.baseline_y, result.velocity_sign
    except Exception as e:  # reviewed boundary  # noqa: BLE001
        logger.debug("Vendor baseline computation failed: %s", type(e).__name__)

    # 2. Fallback: center of ROI, standard convention
    return roi.y0 + roi.height / 2.0, 1


def _vendor_profile_context(
    dataset: Dataset,
) -> tuple[VendorProfile, Sequence[Dataset], int] | None:
    profile = get_profile_for_dataset(dataset)
    if profile is None:
        logger.debug("No vendor profile available, falling back to generic")
        return None
    regions = dataset.get("SequenceOfUltrasoundRegions")
    if not regions:
        return None
    frame_height = int(dataset.get("Rows", 0) or 0)
    if frame_height <= 0:
        return None
    return profile, regions, frame_height


def _best_vendor_region(regions: Sequence[Dataset]) -> tuple[Dataset, int, float] | None:
    best_region: Dataset | None = None
    best_priority = -1
    best_width = -1.0
    for region in regions:
        data_type = int(region.get("RegionDataType", 0) or 0)
        if is_spectral_doppler_region(region):
            priority = 4 if data_type == 3 else 3
        elif is_maybe_doppler_from_units(region):
            priority = 1
        else:
            continue
        bounds = _region_bounds(region)
        width = bounds[2] - bounds[0] if bounds is not None else 0.0
        # Equal priority: GE writes two SF=3 regions — the velocity scale strip
        # and the spectrum. Prefer the wider one (the actual spectrogram).
        if priority > best_priority or (priority == best_priority and width > best_width):
            best_priority = priority
            best_width = width
            best_region = region
    if best_region is None:
        return None
    return best_region, best_priority, best_width


def _vendor_region_roi(
    profile: VendorProfile,
    regions: Sequence[Dataset],
    best_region: Dataset,
    best_priority: int,
) -> DopplerSpectrogramRoi | None:
    bounds = _region_bounds(best_region)
    if bounds is None:
        return None
    if profile.vendor is Vendor.GE:
        merged = _merge_ge_spectral_regions(regions, best_region)
        if merged is not None:
            bounds = merged
    x0, y0, x1, y1 = bounds
    roi = DopplerSpectrogramRoi(
        x0=x0,
        y0=y0,
        width=max(1.0, x1 - x0),
        height=max(1.0, y1 - y0),
    )
    logger.debug(
        "[ROI-TRACE] vendor_profile: roi=(%.0f,%.0f,%.0f,%.0f) size=(%.0fx%.0f) priority=%d sf=%d",
        roi.x0,
        roi.y0,
        roi.x0 + roi.width,
        roi.y0 + roi.height,
        roi.width,
        roi.height,
        best_priority,
        int(best_region.get("RegionSpatialFormat", 0) or 0),
    )
    return roi


def _vendor_fallback_frame_valid(frame: np.ndarray) -> bool:
    """Require both time and velocity rulers for a units-only region match."""
    arr = np.asarray(frame)
    if arr.ndim < 2:
        return True
    scales = detect_samsung_doppler_scales(arr)
    has_time_ticks = scales.time_scale.confidence >= 0.4 and len(scales.time_scale.tick_positions) >= 5
    velocity_scales = (scales.left_velocity_scale, scales.right_velocity_scale)
    has_velocity_scale = any(
        scale is not None and scale.confidence >= 0.4 and len(scale.tick_rows) >= 4 for scale in velocity_scales
    )
    valid = has_time_ticks and has_velocity_scale
    logger.debug(
        "[ROI-TRACE] vendor_profile: %s — time_ticks=%s velocity_scale=%s",
        "validated" if valid else "REJECTED",
        has_time_ticks,
        has_velocity_scale,
    )
    return valid


def _vendor_baseline(
    profile: VendorProfile,
    region: Dataset,
    frame_height: int,
    frame: np.ndarray | None,
    roi: DopplerSpectrogramRoi,
) -> tuple[float, int]:
    baseline_y, velocity_sign = _compute_baseline_with_profile(profile, region, frame_height, frame, roi)
    if profile.vendor is not Vendor.GE:
        return baseline_y, velocity_sign
    # GE screen exports may encode ReferencePixelY0 relative to the left
    # split region, while the visible zero line belongs to the merged
    # spectral panel. Prefer a confirmed pixel line over that tag.
    if frame is not None:
        detected = detect_baseline_y(frame, roi)
        if roi.y0 < detected < roi.y1:
            baseline_y = detected
    if not roi.y0 < baseline_y < roi.y1:
        baseline_y = roi.y0 + roi.height / 2.0
    return baseline_y, velocity_sign


def try_parse_with_vendor_profile(
    dataset: Dataset,
    frame: np.ndarray | None = None,
    *,
    kind: DopplerKind = DopplerKind.SPECTRAL,
) -> DopplerCalibrationState | None:
    """Parse Doppler calibration using vendor-aware profiles.

    This function replaces the vendor-specific workarounds in
    dicom_doppler_calibration.py with profile-based dispatch.

    Args:
        dataset: DICOM dataset with SequenceOfUltrasoundRegions.
        frame: Optional pixel array for visual baseline detection.
        kind: Doppler kind (SPECTRAL or TISSUE).

    Returns:
        DopplerCalibrationState or None if calibration fails.
    """
    # 1. Detect vendor and resolve the best spectral region.
    context = _vendor_profile_context(dataset)
    if context is None:
        return None
    profile, regions, frame_height = context
    selected = _best_vendor_region(regions)
    if selected is None:
        return None
    best_region, best_priority, _best_width = selected
    roi = _vendor_region_roi(profile, regions, best_region, best_priority)
    if roi is None:
        return None

    # Validate: if region was matched via units fallback (not strict spectral
    # Doppler), verify the frame actually has Doppler characteristics using
    # visual tick detection (time ticks + velocity scale ticks). Samsung
    # B-mode frames can have SF=1 with cm/s units that pass unit-based detection.
    # Strict spectral Doppler (priority >= 3) is always accepted.
    if best_priority <= 1 and frame is not None and not _vendor_fallback_frame_valid(frame):
        return None

    # 4. Compute velocity span using vendor profile
    velocity_result = profile.compute_velocity_span(best_region, roi.height)
    velocity_span = velocity_result.span_cm_s if velocity_result else None

    # 5. Compute time span using vendor profile
    time_result = profile.compute_time_span(best_region, roi.width, frame)
    time_span_ms = time_result.span_ms if time_result else None

    # 6. Compute baseline using vendor profile
    baseline_y, velocity_sign = _vendor_baseline(profile, best_region, frame_height, frame, roi)

    # 7. Build calibration state
    data_type = int(best_region.get("RegionDataType", 0) or 0)
    region_kind = DopplerKind.TISSUE if data_type in (0x10, 0x11) else kind

    candidate = calibration_from_roi_and_baseline(
        roi,
        baseline_y,
        velocity_span_cm_s=velocity_span if velocity_span is not None else 0.0,
        time_span_ms=time_span_ms if time_span_ms is not None else 0.0,
        kind=region_kind,
    )

    return DopplerCalibrationState(
        roi=candidate.roi,
        baseline_y_px=candidate.baseline_y_px,
        time_origin_ms=candidate.time_origin_ms,
        time_span_ms=candidate.time_span_ms,
        velocity_span_cm_s=candidate.velocity_span_cm_s,
        kind=candidate.kind,
        from_dicom_tags=True,
        time_from_dicom_tags=time_result is not None,
        velocity_from_dicom_tags=velocity_result is not None,
        velocity_sign=velocity_sign,
    )


def _evidence_baseline(arr: np.ndarray, roi: DopplerSpectrogramRoi) -> float | None:
    """Evidence-fusion baseline (bright line + envelope foot cues).

    Returns the fused baseline Y or None when the estimate is unconvincing
    (low confidence or outside the ROI).
    """
    try:
        estimate = detect_baseline_robust(arr, roi)
    except Exception as exc:  # a failed estimate yields no calibration  # noqa: BLE001
        log_boundary_failure(logger, "vendor_calibration.baseline", exc, code="invalid", level=logging.DEBUG)
        return None
    if estimate is None or estimate.confidence < 0.5:
        return None
    y = float(estimate.y)
    if not (roi.y0 <= y <= roi.y1):
        return None
    return y


def get_vendor_info(dataset: Dataset) -> dict[str, str | Vendor | None]:
    """Get vendor information from dataset for debugging/logging.

    Returns:
        Dictionary with vendor, profile class, and detection source.
    """
    from echo_personal_tool.infrastructure.vendor_profiles.detector import detect_vendor

    vendor = detect_vendor(dataset)
    profile = get_profile_for_dataset(dataset)

    return {
        "vendor": vendor,
        "profile": profile.__class__.__name__ if profile else None,
        "manufacturer": str(dataset.get("Manufacturer", "")),
        "model": str(dataset.get("ManufacturerModelName", "")),
    }


def _samsung_effective_kind(dataset: Dataset, kind: DopplerKind) -> DopplerKind:
    # TDI/Tissue Doppler uses a compact 4 cm/s-style ruler, not the wide PW/CW
    # scale. Preserve the region's kind when the caller used the generic
    # spectral default.
    regions = dataset.get("SequenceOfUltrasoundRegions")
    if regions and any(int(region.get("RegionDataType", 0) or 0) in (0x10, 0x11) for region in regions):
        return DopplerKind.TISSUE
    return kind


def _samsung_has_mmode_region(dataset: Dataset) -> bool:
    for region in dataset.get("SequenceOfUltrasoundRegions") or []:
        if is_mmode_region(region):
            logger.debug("Samsung tick calibration: M-mode region detected, skipping")
            return True
    return False


def _samsung_tick_context(
    dataset: Dataset,
    frame: np.ndarray | None,
    kind: DopplerKind,
) -> tuple[np.ndarray, DopplerKind, SamsungTickCalibration, int] | None:
    """Validate the Samsung/frame context shared by both tick-calibration paths."""
    if frame is None or detect_vendor(dataset) is not Vendor.SAMSUNG:
        return None
    if _samsung_has_mmode_region(dataset):
        return None

    profile = get_profile_for_dataset(dataset)
    tick_calibration = cast(SamsungTickCalibration | None, getattr(profile, "_tick_calibration", None))
    if profile is None or tick_calibration is None:
        return None
    arr = np.asarray(frame)
    # Samsung convention: positive velocity = upward (inverted DICOM).
    velocity_sign = profile.compute_baseline(dataset, arr.shape[0]).velocity_sign
    if arr.ndim not in (2, 3):
        return None
    return arr, _samsung_effective_kind(dataset, kind), tick_calibration, velocity_sign


def _samsung_ticks_readable(result: TickDetectionResult) -> bool:
    return result.confidence >= 0.25 and result.spacing_px > 0.0 and len(result.tick_positions) >= 5


def _samsung_calibration_state(
    candidate: DopplerCalibrationState,
    velocity_sign: int,
    *,
    tagged_time: bool,
) -> DopplerCalibrationState:
    """Build the public state shared by the ruler and region-fallback paths."""
    return DopplerCalibrationState(
        roi=candidate.roi,
        baseline_y_px=candidate.baseline_y_px,
        time_origin_ms=candidate.time_origin_ms,
        time_span_ms=candidate.time_span_ms,
        velocity_span_cm_s=candidate.velocity_span_cm_s,
        kind=candidate.kind,
        from_dicom_tags=tagged_time,
        time_from_dicom_tags=tagged_time,
        velocity_from_dicom_tags=False,
        velocity_sign=velocity_sign,
    )


def _samsung_fallback_baseline(arr: np.ndarray, roi: DopplerSpectrogramRoi) -> float:
    """Baseline for the region fallback: evidence first, pixel detector second."""
    baseline_y = _evidence_baseline(arr, roi)
    if baseline_y is None:
        baseline_y = detect_baseline_y(arr, roi)
    return baseline_y


def _samsung_fallback_without_ticks(
    *,
    dataset: Dataset,
    arr: np.ndarray,
    fallback_roi: DopplerSpectrogramRoi,
    effective_kind: DopplerKind,
    tick_calibration: SamsungTickCalibration,
    velocity_sign: int,
) -> DopplerCalibrationState:
    """Recover timing from a relaxed ruler, or return an untagged manual state."""
    # The dark-band guard can reject a valid composite Doppler frame when
    # bright B-mode content sits above the spectral panel. The ROI/grid
    # validation above is the stronger guard for this vendor-specific
    # fallback, so retry the ruler without the global darkness check.
    relaxed_ticks = detect_ticks(arr, require_dark_band=False)
    if _samsung_ticks_readable(relaxed_ticks):
        positions = relaxed_ticks.tick_positions
        visible_width_px = float(positions[-1] - positions[0]) + relaxed_ticks.spacing_px
        frequency_hz = tick_calibration.k_constant * relaxed_ticks.spacing_px
        time_span_ms = (1000.0 / frequency_hz) * visible_width_px
        baseline_y = _samsung_fallback_baseline(arr, fallback_roi)
        candidate = calibration_from_roi_and_baseline(
            fallback_roi,
            baseline_y,
            velocity_span_cm_s=effective_kind.default_velocity_span_cm_s,
            time_span_ms=time_span_ms,
            kind=effective_kind,
        )
        return _samsung_calibration_state(candidate, velocity_sign, tagged_time=True)

    baseline_y = _samsung_fallback_baseline(arr, fallback_roi)
    # No velocity tags and no readable velocity ruler here: keep the velocity
    # span at 0 so the UI shows the manual-calibration overlay instead of
    # silently measuring with a default span.
    candidate = calibration_from_roi_and_baseline(
        fallback_roi,
        baseline_y,
        velocity_span_cm_s=0.0,
        time_span_ms=0.0,
        kind=effective_kind,
    )
    return _samsung_calibration_state(candidate, velocity_sign, tagged_time=False)


def _samsung_ruler_is_plausible(result: TickDetectionResult, width: int, height: int) -> bool:
    """Ruler sanity: enough ticks, wide span, plausible spacing/band."""
    if len(result.tick_positions) < 5:
        return False
    positions = sorted(result.tick_positions)
    span_frac = (positions[-1] - positions[0]) / float(width) if width > 0 else 0.0
    if span_frac < 0.5:
        return False
    if not (10.0 <= result.spacing_px <= 120.0):
        return False
    return result.band_y >= height * 0.85


def _samsung_retry_ruler(
    arr: np.ndarray,
    tick_result: TickDetectionResult,
    *,
    width: int,
    height: int,
) -> TickDetectionResult:
    """Retry washed-out color rulers with a higher brightness threshold."""
    if _samsung_ruler_is_plausible(tick_result, width, height):
        return tick_result
    retry = detect_ticks(arr, brightness_threshold=90)
    if retry is None or not _samsung_ruler_is_plausible(retry, width, height):
        return tick_result
    # Additional gate for retry: real Samsung rulers span ≥70% of frame width.
    positions = sorted(retry.tick_positions)
    retry_span_frac = (positions[-1] - positions[0]) / float(width) if width > 0 else 0.0
    if retry_span_frac < 0.70:
        logger.debug(
            "Samsung tick: high-threshold retry REJECTED — span %.0f%% < 70%%",
            100.0 * retry_span_frac,
        )
        return tick_result
    logger.debug(
        "Samsung tick: primary ruler implausible (spacing=%.1f), high-threshold retry: spacing=%.1f n=%d",
        tick_result.spacing_px,
        retry.spacing_px,
        len(retry.tick_positions),
    )
    return retry


def _samsung_validate_ruler(tick_result: TickDetectionResult, *, width: int, height: int) -> bool:
    """Apply the final Samsung ruler gates with rejection diagnostics."""
    positions = sorted(tick_result.tick_positions)
    span_x_px = float(positions[-1] - positions[0])
    span_x_frac = span_x_px / float(width) if width > 0 else 0.0
    if span_x_frac < 0.5:
        logger.debug(
            "Samsung tick: REJECTED — ruler spans only %.0f%% of width (%.0fpx of %dpx)",
            100.0 * span_x_frac,
            span_x_px,
            width,
        )
        return False
    if not (10.0 <= tick_result.spacing_px <= 120.0):
        logger.debug(
            "Samsung tick: REJECTED — implausible tick spacing %.1fpx",
            tick_result.spacing_px,
        )
        return False
    if tick_result.band_y < height * 0.85:
        logger.debug(
            "Samsung tick: REJECTED — ruler band_y=%.1f not in bottom 15%% (h=%d)",
            tick_result.band_y,
            height,
        )
        return False
    return True


def _samsung_refined_roi(arr: np.ndarray, scales: SamsungDopplerScales) -> DopplerSpectrogramRoi | None:
    """Validate a visually refined ROI by requiring a velocity grid."""
    if scales.refined_roi is None:
        return None
    x0, y0, x1, y1 = scales.refined_roi
    candidate = DopplerSpectrogramRoi(
        x0=float(x0),
        y0=float(y0),
        width=max(1.0, float(x1 - x0)),
        height=max(1.0, float(y1 - y0)),
    )
    grid_lines = detect_doppler_grid_lines(
        arr,
        x0=int(candidate.x0),
        y0=int(candidate.y0),
        width=int(candidate.width),
        height=int(candidate.height),
    )
    if len(grid_lines) >= 1:
        return candidate
    logger.debug("Samsung tick: no velocity grid in refined ROI, trying fallback")
    return None


def _samsung_tick_roi(
    dataset: Dataset, arr: np.ndarray, tick_result: TickDetectionResult
) -> DopplerSpectrogramRoi | None:
    """Derive a relaxed ROI from validated time ticks and the panel boundary."""
    height, width = arr.shape[:2]
    tick_x0 = min(tick_result.tick_positions)
    tick_x1 = max(tick_result.tick_positions)
    margin_x = tick_result.spacing_px * 2
    band_bottom = tick_result.band_y + 10.0
    panel_top = _samsung_panel_top_from_tags(dataset, float(height))
    if panel_top is None:
        panel_top = max(0.0, band_bottom - height * 0.45)
    panel_top = min(panel_top, height * 0.85)
    x0 = max(0.0, tick_x0 - margin_x)
    y0 = max(0.0, panel_top)
    candidate = DopplerSpectrogramRoi(
        x0=x0,
        y0=y0,
        width=min(float(width), tick_x1 + margin_x) - x0,
        height=band_bottom - y0,
    )
    result = validate_doppler_roi(
        candidate,
        arr,
        check_grid_lines=False,
        min_width_fraction=0.3,
        require_lower_half=False,
    )
    if not result.valid:
        return None
    logger.debug(
        "Samsung tick: using tick-derived ROI (%.0f,%.0f,%.0f,%.0f) band_height=%.0f",
        candidate.x0,
        candidate.y0,
        candidate.x0 + candidate.width,
        candidate.y0 + candidate.height,
        candidate.height,
    )
    return candidate


def _samsung_dark_band_roi(arr: np.ndarray) -> DopplerSpectrogramRoi | None:
    """Last-resort dark-band ROI detection with geometry validation."""
    try:
        detected = detect_spectrogram_roi(arr)
    except Exception as exc:  # reviewed best-effort probe  # noqa: BLE001
        log_boundary_failure(logger, "vendor_calibration.dark_band_roi", exc, code="invalid", level=logging.DEBUG)
        return None
    if detected is None:
        return None
    x0, y0, x1, y1 = detected
    candidate = DopplerSpectrogramRoi(
        x0=float(x0),
        y0=float(y0),
        width=max(1.0, float(x1 - x0)),
        height=max(1.0, float(y1 - y0)),
    )
    result = validate_doppler_roi(candidate, arr, check_grid_lines=False)
    if result.valid:
        return candidate
    logger.debug("Samsung tick dark-band: REJECTED — %s", result.reason)
    return None


def _samsung_resolve_roi(
    dataset: Dataset,
    arr: np.ndarray,
    tick_result: TickDetectionResult,
) -> DopplerSpectrogramRoi | None:
    """Resolve the best available Samsung spectral-panel ROI."""
    # Prefer the DICOM region boundary when it identifies the top of the
    # spectral panel. The tick-derived 45%-height fallback is intentionally
    # conservative, but it cuts off the upper half on Samsung CW captures.
    roi = _samsung_region_roi_fallback(dataset, arr)
    scales = detect_samsung_doppler_scales(arr)
    if roi is None:
        roi = _samsung_refined_roi(arr, scales)
    if roi is None and tick_result.band_y > 0:
        roi = _samsung_tick_roi(dataset, arr, tick_result)
    if roi is None:
        roi = _samsung_dark_band_roi(arr)
    if roi is None:
        logger.debug("Samsung tick: no valid ROI detected, giving up")
    return roi


def _samsung_gray_frame(arr: np.ndarray) -> np.ndarray:
    gray = arr.astype(np.float32)
    if gray.ndim == 3:
        gray = 0.299 * gray[..., 0] + 0.587 * gray[..., 1] + 0.114 * gray[..., 2]
    return gray


def _samsung_plateau_score(
    medians: np.ndarray,
    *,
    start: int,
    stop: int,
    search_start: int,
    bmode_end: int,
    ruler_start: int,
) -> float:
    above = medians[max(0, start - 1)] if start > 0 else medians[start]
    below = medians[min(len(medians) - 1, stop + 1)] if stop < len(medians) - 1 else medians[start]
    gain = medians[start] - (above + below) / 2.0
    mid = (start + stop) / 2.0
    edge_dist = min(mid, len(medians) - 1 - mid) / (len(medians) / 2.0)
    edge_bonus = max(0.0, 1.0 - edge_dist) * 5.0
    in_bmode = stop < bmode_end - search_start
    in_ruler = start > ruler_start - search_start
    return float(gain + edge_bonus + (-50.0 if (in_bmode or in_ruler) else 0.0))


def _samsung_best_plateau_row(
    medians: np.ndarray,
    *,
    search_start: int,
    bmode_end: int,
    ruler_start: int,
) -> tuple[float, float]:
    best_row = -1.0
    best_score = -999.0
    i = 0
    while i < len(medians):
        j = i
        while j + 1 < len(medians) and abs(medians[j + 1] - medians[i]) < 2.0:
            j += 1
        if j - i + 1 >= 2:
            score = _samsung_plateau_score(
                medians,
                start=i,
                stop=j,
                search_start=search_start,
                bmode_end=bmode_end,
                ruler_start=ruler_start,
            )
            if score > best_score:
                best_score = score
                best_row = search_start + (i + j) / 2.0
        i = j + 1
    return best_row, best_score


def _samsung_plateau_baseline(gray: np.ndarray, roi: DopplerSpectrogramRoi) -> float | None:
    """Find the visible baseline as a scored median-brightness plateau."""
    x0 = int(max(0, roi.x0))
    x1 = int(min(gray.shape[1], roi.x0 + roi.width))
    y0 = int(max(0, roi.y0))
    y1 = int(min(gray.shape[0], roi.y0 + roi.height))
    if x1 <= x0 or y1 <= y0:
        return None
    roi_h = y1 - y0
    search_start = int(roi_h * 0.05)
    search_end = int(roi_h * 0.98)
    if search_end <= search_start + 10:
        return None
    bmode_end = int(roi_h * 0.15)
    ruler_start = int(roi_h * 0.95)
    medians = np.array([float(np.median(gray[y0 + i, x0:x1])) for i in range(search_start, search_end)])
    best_row, best_score = _samsung_best_plateau_row(
        medians,
        search_start=search_start,
        bmode_end=bmode_end,
        ruler_start=ruler_start,
    )
    if best_row < 0:
        return None
    baseline_y = float(y0 + best_row) + 0.5
    logger.debug(
        "Samsung tick: baseline from plateau: y=%.1f (score=%.1f)",
        baseline_y,
        best_score,
    )
    return baseline_y


def _samsung_baseline(arr: np.ndarray, roi: DopplerSpectrogramRoi) -> float:
    """Resolve the baseline from evidence, a scored plateau, or pixel detection."""
    baseline_y = _evidence_baseline(arr, roi)
    if baseline_y is not None:
        logger.debug("Samsung tick: baseline from evidence fusion: y=%.1f", baseline_y)
        return baseline_y
    baseline_y = roi.y0 + roi.height / 2.0
    try:
        plateau_y = _samsung_plateau_baseline(_samsung_gray_frame(arr), roi)
        if plateau_y is not None:
            return plateau_y
        detected_baseline = detect_baseline_y(arr, roi)
    except Exception as exc:  # reviewed boundary  # noqa: BLE001
        log_boundary_failure(logger, "vendor_calibration.samsung_baseline", exc, code="invalid", level=logging.DEBUG)
        return baseline_y
    return float(detected_baseline) if detected_baseline is not None else baseline_y


def _samsung_calibration_from_ruler(
    *,
    dataset: Dataset,
    arr: np.ndarray,
    tick_result: TickDetectionResult,
    tick_calibration: SamsungTickCalibration,
    effective_kind: DopplerKind,
    velocity_sign: int,
) -> DopplerCalibrationState | None:
    """Build a tick-derived calibration after the ruler passes all gates."""
    positions = sorted(tick_result.tick_positions)
    visible_width_px = float(positions[-1] - positions[0]) + tick_result.spacing_px
    frequency_hz = tick_calibration.k_constant * tick_result.spacing_px
    time_span_ms = (1000.0 / frequency_hz) * visible_width_px
    roi = _samsung_resolve_roi(dataset, arr, tick_result)
    if roi is None:
        return None
    candidate = calibration_from_roi_and_baseline(
        roi,
        _samsung_baseline(arr, roi),
        velocity_span_cm_s=0.0,
        time_span_ms=time_span_ms,
        kind=effective_kind,
    )
    return _samsung_calibration_state(candidate, velocity_sign, tagged_time=True)


def try_parse_samsung_tick_calibration(
    dataset: Dataset,
    frame: np.ndarray | None = None,
    *,
    kind: DopplerKind = DopplerKind.SPECTRAL,
) -> DopplerCalibrationState | None:
    """Samsung RS85 tick-based time calibration fallback.

    Samsung RS85 mis-tags PW/CW Doppler regions as SF=1 with unusable
    physical deltas, so no tagged time scale exists. When called with a
    frame, the bottom-edge time ruler is detected visually and the sweep
    frequency derived from the tick spacing via the trained linear
    calibration (``frequency_hz = k_constant * spacing_px``).

    Returns a state with ``time_from_dicom_tags=True`` (so the caller's
    time-scale gates enable) using the *visible* ruler extent as the span.
    """
    context = _samsung_tick_context(dataset, frame, kind)
    if context is None:
        return None
    arr, effective_kind, tick_calibration, velocity_sign = context

    tick_result = detect_ticks(arr)
    # A number of Samsung captures contain a real spectral panel but no
    # readable bottom time ruler. Their SF=1 region still ends at the top of
    # the spectral panel, so use that boundary to recover ROI and baseline.
    # This path deliberately requires a Doppler grid line and rejects M-mode
    # above, preventing ordinary B-mode frames from becoming Doppler ROIs.
    if not _samsung_ticks_readable(tick_result):
        fallback_roi = _samsung_region_roi_fallback(dataset, arr)
        if fallback_roi is None:
            return None
        return _samsung_fallback_without_ticks(
            dataset=dataset,
            arr=arr,
            fallback_roi=fallback_roi,
            effective_kind=effective_kind,
            tick_calibration=tick_calibration,
            velocity_sign=velocity_sign,
        )

    height, width = arr.shape[:2]
    tick_result = _samsung_retry_ruler(arr, tick_result, width=width, height=height)
    if not _samsung_validate_ruler(tick_result, width=width, height=height):
        return None
    return _samsung_calibration_from_ruler(
        dataset=dataset,
        arr=arr,
        tick_result=tick_result,
        tick_calibration=tick_calibration,
        effective_kind=effective_kind,
        velocity_sign=velocity_sign,
    )


def _samsung_region_candidate(
    region: Dataset,
    *,
    width: int,
    height: int,
) -> tuple[float, float, float, float, float] | None:
    bounds = _region_bounds(region)
    if bounds is None:
        return None
    x0, y0, x1, y1 = bounds
    if x1 <= x0 or y1 <= y0:
        return None
    spatial = int(region.get("RegionSpatialFormat", 0) or 0)
    data_type = int(region.get("RegionDataType", 0) or 0)
    width_fraction = (x1 - x0) / width if width > 0 else 0.0
    is_doppler_region = is_spectral_doppler_region(region) or is_maybe_doppler_from_units(region)
    # The panel boundary is expected in the middle 30%-75% of the frame;
    # scale strips and lower overlays are not valid spectral-panel tops.
    if not 0.30 * height <= y1 <= 0.75 * height or width_fraction < 0.60:
        return None
    is_mis_tagged_panel = spatial == 1 and data_type in (0, 1, 3, 4, 0x10, 0x11)
    if not (is_doppler_region or is_mis_tagged_panel):
        return None
    return width_fraction, y1, x0, y0, x1


def _samsung_roi_from_region_candidate(
    frame: np.ndarray,
    candidate: tuple[float, float, float, float, float],
) -> DopplerSpectrogramRoi | None:
    height, width = frame.shape[:2]
    _, spectral_top, x0, _, x1 = candidate
    spectral_top = max(0.0, min(float(height - 1), spectral_top))
    spectral_bottom = float(max(1, height - max(8, int(height * 0.015))))
    if spectral_bottom - spectral_top < height * 0.2:
        return None
    roi_x0 = max(0.0, min(float(x0), float(width - 1)))
    roi = DopplerSpectrogramRoi(
        x0=roi_x0,
        y0=spectral_top,
        width=max(1.0, min(float(width), float(x1)) - roi_x0),
        height=spectral_bottom - spectral_top,
    )
    grid_lines = detect_doppler_grid_lines(
        frame,
        x0=int(roi.x0),
        y0=int(roi.y0),
        width=int(roi.width),
        height=int(roi.height),
    )
    if not grid_lines:
        return None
    logger.debug(
        "Samsung region fallback: roi=(%.0f,%.0f,%.0f,%.0f), grid_lines=%d",
        roi.x0,
        roi.y0,
        roi.x1,
        roi.y1,
        len(grid_lines),
    )
    return roi


def _samsung_region_roi_fallback(
    dataset: Dataset,
    frame: np.ndarray,
) -> DopplerSpectrogramRoi | None:
    """Recover a Samsung spectral ROI when the time ruler is unreadable."""
    regions = dataset.get("SequenceOfUltrasoundRegions") or []
    if any(is_mmode_region(region) for region in regions):
        return None
    height, width = frame.shape[:2]
    candidates = [
        candidate
        for region in regions
        if (candidate := _samsung_region_candidate(region, width=width, height=height)) is not None
    ]
    if not candidates:
        return None
    return _samsung_roi_from_region_candidate(frame, max(candidates))
