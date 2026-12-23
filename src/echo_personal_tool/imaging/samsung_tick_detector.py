"""Samsung tick mark detection for sweep speed calibration.

Empirically calibrated on Samsung RS85 captures: the time-axis ruler is a
horizontal line near the bottom of the frame (y ~= 868-872 for 884-row frames)
with small vertical ticks whose spacing is LINEAR in the sweep frequency:

    spacing_px = frequency_hz / 5        (i.e. k_constant = 0.2 px per Hz)

Detector locates the row band that yields the most uniform periodic column
structure across the whole frame, so it does not depend on a hard-coded ruler
position and stays robust to banner text and the full-width Doppler axis line.

Samsung Doppler frames also have velocity scales on the left and right sides
with horizontal ticks. These are used to refine ROI boundaries.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import numpy as np

logger = logging.getLogger(__name__)

# Detection parameters
_BAND_HEIGHT = 7  # rows examined as a vertical tick window
_MIN_VERTICAL_HITS = 2  # bright pixels a column must stack within the band
_MAX_TICK_WIDTH_PX = 6  # reject wide structures (axis line, text glyphs)
_CLUSTER_GAP_PX = 3  # merge columns closer than this into one tick
_MIN_SPACING_PX = 4  # ticks spaced closer than this are treated as one
_MIN_TICKS = 5  # fewer detected ticks => unreliable (B-mode can have 2-3 false ticks)
_BRIGHTNESS_THRESHOLD = 40  # grayscale level considered "on"
_SCAN_STEP_PX = 2  # row stride while searching for the best band
_FULL_CONFIDENCE_TICK_COUNT = 20
# Samsung places the time-scale ruler at a fixed height from the bottom of the
# frame; detection is restricted to the bottom slice of the image.
_BOTTOM_SCAN_FRACTION = 0.25

# The spectral Doppler band sits ABOVE the time ruler and is DARK (near-black
# background with a bright envelope).  B-mode frames are bright tissue, so a
# "ruler" detected over a bright region is almost certainly a false positive
# (banner text, sector boundary, measurement labels).  These constants drive
# the darkness gate in ``spectral_band_is_dark``.
_SPECTRAL_BAND_MAX_MEAN = 45.0  # absolute darkness of the spectral band
_SPECTRAL_BAND_HEIGHT_FRACTION = 0.30  # how much of the frame above the ruler to test
_SPECTRAL_BAND_COL_FRACTION = 0.25  # central column band used for the darkness test
_BRIGHT_TOP_MIN_MEAN = 50.0  # top-of-frame brightness that enables the relative check
_SPECTRAL_TO_TOP_MAX_RATIO = 0.6  # spectral band must be < 60% of the bright top


@dataclass
class TickDetectionResult:
    """Result of tick mark detection."""

    tick_positions: list[float]
    spacing_px: float
    confidence: float
    band_y: float = 0.0  # y position of the detected tick band (center)


def _tick_score(
    gray: np.ndarray,
    y0: int,
    band_height: int,
    *,
    invert: bool = False,
    brightness_threshold: int | None = None,
) -> tuple | None:
    """Score a horizontal band as a candidate tick ruler.

    When *invert* is False (default), detects bright ticks on a dark
    background.  When *invert* is True, detects dark gaps on a bright
    ruler — Samsung RS85 places a bright horizontal band with periodic
    dark gaps that encode the time scale.

    Returns (score, uniformity, median_gap, tick_centers) or None if the band
    does not hold a plausible ruler.
    """
    threshold = _BRIGHTNESS_THRESHOLD if brightness_threshold is None else brightness_threshold
    h, w = gray.shape
    y1 = min(h, y0 + band_height)
    band = gray[y0:y1, :]
    if invert:
        cnt = (band < threshold).sum(axis=0)
    else:
        cnt = (band > threshold).sum(axis=0)
    cols = np.where(cnt >= _MIN_VERTICAL_HITS)[0]
    if len(cols) < _MIN_TICKS:
        return None

    # Cluster consecutive columns into individual ticks via center-of-mass
    centers: list[float] = []
    start = cols[0]
    prev = cols[0]
    for x in cols[1:]:
        if x - prev > _CLUSTER_GAP_PX:
            width = prev - start + 1
            if width <= _MAX_TICK_WIDTH_PX:
                centers.append((start + prev) / 2.0)
            start = x
        prev = x
    width = prev - start + 1
    if width <= _MAX_TICK_WIDTH_PX:
        centers.append((start + prev) / 2.0)

    centers.sort()
    if len(centers) < _MIN_TICKS:
        return None

    gaps = np.diff(centers)
    gaps = gaps[gaps > _MIN_SPACING_PX]
    if len(gaps) < _MIN_TICKS - 1:
        return None

    median_gap = float(np.median(gaps))
    std_gap = float(np.std(gaps))
    uniformity = 1.0 - min(std_gap / median_gap, 1.0) if median_gap > 0 else 0.0
    count_factor = min(len(centers) / _FULL_CONFIDENCE_TICK_COUNT, 1.0)
    score = uniformity * count_factor
    return score, uniformity, median_gap, centers


def spectral_band_is_dark(
    gray: np.ndarray,
    band_y: float,
    *,
    check_wide_region: bool = False,
) -> bool:
    """True when the region above the tick ruler looks like a Doppler spectral band.

    The spectral display is a DARK area (near-black background with a bright
    signal envelope); B-mode tissue is bright.  Testing the central part of the
    frame just above the ruler separates real Doppler rulers from false tick
    detections on B-mode frames (banner text, sector boundary, labels).

    Two cases are handled:

    - A bright B-mode top: the band above the ruler must be clearly darker than
      the top of the frame (relative check).
    - An overall dark frame (cropped Doppler frames, synthetic tests): a purely
      absolute darkness check on the spectral band is used.

    Samsung Doppler frames vary in layout:
    - Standard: wide spectral band filling ~30-45% of the frame above the ruler.
    - Compressed: narrow Doppler band (~10% of frame) near the ruler, with
      B-mode tissue above it.  A wide scan would include the bright B-mode
      tissue and reject the ruler.  A narrow scan (bottom 10% of frame)
      catches only the spectral band.
    """
    h, w = gray.shape
    if band_y <= 0:
        return False
    y1 = int(band_y)
    x0 = int(w * _SPECTRAL_BAND_COL_FRACTION)
    x1 = int(w * (1.0 - _SPECTRAL_BAND_COL_FRACTION))
    if x1 <= x0:
        x0, x1 = 0, w
    top = gray[int(h * 0.05) : int(h * 0.35), x0:x1]
    if top.size == 0:
        return False
    top_mean = float(np.mean(top))

    # --- Wide region check (standard layout) ---
    y0_wide = max(int(h * _SPECTRAL_BAND_COL_FRACTION + h * 0.10), int(band_y - h * _SPECTRAL_BAND_HEIGHT_FRACTION))
    if y1 > y0_wide:
        region_wide = gray[y0_wide:y1, x0:x1]
        band_mean_wide = float(np.mean(region_wide))
        if top_mean > _BRIGHT_TOP_MIN_MEAN:
            if band_mean_wide < top_mean * _SPECTRAL_TO_TOP_MAX_RATIO:
                return True
        elif band_mean_wide < _SPECTRAL_BAND_MAX_MEAN:
            return True

    # --- Narrow fallback (compressed layout) ---
    # Check just the bottom 10% of the frame above the ruler.  Samsung
    # Doppler frames place the spectral band directly above the time ruler;
    # if it's dark there, the ruler is real even when B-mode tissue sits
    # higher up.
    y0_narrow = max(0, int(band_y - h * 0.10))
    if y1 > y0_narrow:
        region_narrow = gray[y0_narrow:y1, x0:x1]
        band_mean_narrow = float(np.mean(region_narrow))
        if band_mean_narrow < _SPECTRAL_BAND_MAX_MEAN:
            return True

    # --- Distant dark band (dual-spectrum layout) ---
    # Samsung RS85 dual-spectrum frames have B-mode tissue in the top, a dark
    # spectral band in the middle (~40-55% of frame height), and the time ruler
    # further down (~75-80%).  The wide/narrow checks above only look at the
    # region directly above the ruler and miss the distant dark band.  Scan the
    # bottom 60% of the frame for a contiguous dark strip; if one spans >= 8%
    # of the frame height, the ruler is real.
    scan_top = int(h * 0.35)
    scan_bottom = int(band_y)
    if scan_bottom - scan_top > h * 0.1:
        strip = gray[scan_top:scan_bottom, x0:x1]
        if strip.size > 0:
            col_means = np.mean(strip, axis=1)
            dark_rows = col_means < _SPECTRAL_BAND_MAX_MEAN
            if dark_rows.any():
                # Find longest contiguous dark run
                best_run = 0
                current_run = 0
                for is_dark in dark_rows:
                    if is_dark:
                        current_run += 1
                        best_run = max(best_run, current_run)
                    else:
                        current_run = 0
                min_dark_height = int(h * 0.08)
                if best_run >= min_dark_height:
                    return True

    # --- Wide region check for inverted detections (bright ruler, dark gaps) ---
    # When check_wide_region=True, verify a dark band exists in the middle
    # third of the frame.  B-mode frames have bright tissue everywhere;
    # a real Doppler dual-spectrum layout always has a dark spectral band
    # between the B-mode top and the bright ruler at the bottom.
    if check_wide_region:
        mid_top = int(h * 0.30)
        mid_bot = int(h * 0.70)
        if mid_bot > mid_top:
            strip = gray[mid_top:mid_bot, x0:x1]
            if strip.size > 0:
                col_means = np.mean(strip, axis=1)
                dark_rows = col_means < _SPECTRAL_BAND_MAX_MEAN
                if dark_rows.any():
                    best_run = 0
                    current_run = 0
                    for is_dark in dark_rows:
                        if is_dark:
                            current_run += 1
                            best_run = max(best_run, current_run)
                        else:
                            current_run = 0
                    if best_run >= int(h * 0.08):
                        return True
            # No dark band in the middle third -> not a Doppler layout
            return False

    return False


def detect_ticks(
    pixel_array: np.ndarray,
    roi_bottom_fraction: float | None = None,
    channel_order: str = "rgb",
    require_dark_band: bool = True,
    brightness_threshold: int | None = None,
) -> TickDetectionResult:
    """Detect vertical tick marks in the time scale region.

    Scans the whole frame for the row band with the most uniform periodic
    column structure, which corresponds to the sweep-speed time ruler.

    Args:
        pixel_array: RGB or grayscale image as numpy array.
        roi_bottom_fraction: Deprecated, accepted for backwards compatibility.
        channel_order: Color channel order for 3D input: "rgb" (default) or
            "bgr".
        require_dark_band: Require the usual dark-band guard. Callers that
            already validated a Samsung Doppler ROI may disable this guard
            when the composite frame contains bright B-mode above the panel.
        brightness_threshold: Grayscale level considered "on". Defaults to
            ``_BRIGHTNESS_THRESHOLD``. A higher value keeps only the bright
            major ticks and ignores dim colored noise.

    Returns:
        TickDetectionResult with positions, spacing, and confidence.
    """
    if pixel_array.ndim not in (2, 3):
        raise ValueError(f"Expected 2D or 3D array, got shape {pixel_array.shape}")
    if pixel_array.size == 0:
        raise ValueError("Input array is empty")

    if pixel_array.ndim == 3:
        if channel_order == "bgr":
            gray = 0.114 * pixel_array[..., 0] + 0.587 * pixel_array[..., 1] + 0.299 * pixel_array[..., 2]
        else:
            gray = 0.299 * pixel_array[..., 0] + 0.587 * pixel_array[..., 1] + 0.114 * pixel_array[..., 2]
    else:
        gray = pixel_array.copy()
    gray = np.asarray(gray, dtype=np.float32)

    h = gray.shape[0]
    best: tuple | None = None
    best_y0 = 0
    best_inverted = False
    scan_top = int(h * (1.0 - _BOTTOM_SCAN_FRACTION))
    for invert in (False, True):
        for y0 in range(scan_top, max(scan_top + 1, h - _BAND_HEIGHT + 1), _SCAN_STEP_PX):
            cand = _tick_score(
                gray,
                y0,
                _BAND_HEIGHT,
                invert=invert,
                brightness_threshold=brightness_threshold,
            )
            if cand is None:
                continue
            if best is None or cand[0] > best[0]:
                best = (cand[0], cand[1], cand[2], cand[3])
                best_y0 = y0
                best_inverted = invert

    if best is None:
        return TickDetectionResult(tick_positions=[], spacing_px=0.0, confidence=0.0)

    _, _, spacing, centers = best
    # band_y is the center of the detected band (where the ticks are)
    band_y = float(best_y0) + _BAND_HEIGHT / 2.0
    # Reject rulers sitting over a bright B-mode-like region: a real Doppler
    # time ruler always has a dark spectral band above it.
    if best_inverted:
        if require_dark_band and not spectral_band_is_dark(gray, band_y, check_wide_region=True):
            logger.debug(
                "Best tick ruler at y=%d rejected: no dark spectral band in middle of frame (inverted)",
                best_y0,
            )
            return TickDetectionResult(tick_positions=[], spacing_px=0.0, confidence=0.0)
    elif require_dark_band and not spectral_band_is_dark(gray, band_y):
        logger.debug(
            "Best tick ruler at y=%d rejected: region above is bright (B-mode-like)",
            best_y0,
        )
        return TickDetectionResult(tick_positions=[], spacing_px=0.0, confidence=0.0)
    logger.debug(
        "Best tick ruler at y=%d (band_y=%.1f): spacing=%.2f, ticks=%d",
        best_y0,
        band_y,
        spacing,
        len(centers),
    )
    return TickDetectionResult(
        tick_positions=centers,
        spacing_px=float(spacing),
        confidence=float(best[1]),
        band_y=band_y,
    )


# ---------------------------------------------------------------------------
# Bottom velocity scale detection (vertical marks on horizontal ruler)
# ---------------------------------------------------------------------------

_MIN_BOTTOM_TICKS = 5
_BOTTOM_TICK_MIN_BRIGHT_ABOVE = 3
_BOTTOM_TICK_MIN_BRIGHT_BELOW = 3
_BOTTOM_TICK_BRIGHTNESS = 100
_BOTTOM_TICK_RULER_BRIGHTNESS = 130
_BOTTOM_TICK_SEARCH_RANGE = 12  # rows above/below ruler to check


def detect_bottom_velocity_scale(
    gray: np.ndarray,
    ruler_y: int,
) -> TickDetectionResult:
    """Detect vertical velocity tick marks crossing a horizontal ruler.

    On Samsung Doppler frames, the horizontal ruler at the bottom has
    periodic vertical marks that encode the velocity scale.  These are
    distinct from the time ruler's vertical ticks: they cross the ruler
    line (bright both above and below), while time ticks are short marks
    below the ruler.

    ``ruler_y`` is a hint (e.g. from detect_ticks band_y); the actual
    ruler line is located as the brightest full-width row within ±60 px.

    Returns TickDetectionResult with tick x-positions, spacing, and confidence.
    """
    h, w = gray.shape
    if ruler_y < 5 or ruler_y >= h - 5:
        return TickDetectionResult(tick_positions=[], spacing_px=0.0, confidence=0.0)

    # Locate actual ruler: brightest full-width row near the hint.
    # The ruler is a continuous bright line spanning >80% of frame width.
    search_lo = max(0, ruler_y - 60)
    search_hi = min(h, ruler_y + 61)
    best_y = ruler_y
    best_score = -1.0
    for y in range(search_lo, search_hi):
        row = gray[y, :]
        bright_frac = float((row > 150).sum()) / w
        if bright_frac > 0.8 and row.mean() > best_score:
            best_score = float(row.mean())
            best_y = y
    ruler_y = best_y

    # Find columns where a vertical bright bar crosses the ruler
    tick_cols: list[int] = []
    for x in range(10, w - 10):
        if gray[ruler_y, x] < _BOTTOM_TICK_RULER_BRIGHTNESS:
            continue
        above = sum(
            1
            for dy in range(3, _BOTTOM_TICK_SEARCH_RANGE + 1)
            if ruler_y - dy >= 0 and gray[ruler_y - dy, x] > _BOTTOM_TICK_BRIGHTNESS
        )
        below = sum(
            1
            for dy in range(3, _BOTTOM_TICK_SEARCH_RANGE + 1)
            if ruler_y + dy < h and gray[ruler_y + dy, x] > _BOTTOM_TICK_BRIGHTNESS
        )
        if above >= _BOTTOM_TICK_MIN_BRIGHT_ABOVE and below >= _BOTTOM_TICK_MIN_BRIGHT_BELOW:
            tick_cols.append(x)

    if len(tick_cols) < _MIN_BOTTOM_TICKS:
        return TickDetectionResult(tick_positions=[], spacing_px=0.0, confidence=0.0)

    # Cluster consecutive columns
    clusters: list[list[int]] = [[tick_cols[0]]]
    for x in tick_cols[1:]:
        if x - clusters[-1][-1] <= 3:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    centers = [float(np.mean(c)) for c in clusters]

    if len(centers) < _MIN_BOTTOM_TICKS:
        return TickDetectionResult(tick_positions=[], spacing_px=0.0, confidence=0.0)

    gaps = np.diff(centers)
    # Filter: keep only gaps close to the median (real velocity ticks are uniform)
    if len(gaps) >= 3:
        med = float(np.median(gaps))
        gaps = gaps[(gaps > med * 0.5) & (gaps < med * 2.0)]
    gaps = gaps[gaps > _MIN_SPACING_PX]
    if len(gaps) < _MIN_BOTTOM_TICKS - 1:
        return TickDetectionResult(tick_positions=[], spacing_px=0.0, confidence=0.0)

    median_gap = float(np.median(gaps))
    std_gap = float(np.std(gaps))
    uniformity = 1.0 - min(std_gap / median_gap, 1.0) if median_gap > 0 else 0.0
    count_factor = min(len(centers) / 15.0, 1.0)
    score = uniformity * count_factor

    logger.debug(
        "Bottom velocity scale: %d ticks, median_gap=%.1f, uniformity=%.2f",
        len(centers),
        median_gap,
        uniformity,
    )
    return TickDetectionResult(
        tick_positions=centers,
        spacing_px=median_gap,
        confidence=float(score),
        band_y=float(ruler_y),
    )


# ---------------------------------------------------------------------------
# Velocity scale detection (vertical scales on left/right sides)
# ---------------------------------------------------------------------------
# Samsung velocity scales are vertical axes on the left and right sides of the
# spectral band with horizontal ticks marking velocity values.
# The scales are NOT at the frame edges - they're just outside the spectral band.

_VELOCITY_TICK_MIN_HEIGHT = 2  # minimum bright pixels in a row for a tick
_VELOCITY_TICK_MAX_HEIGHT = 8  # reject wide horizontal structures
_VELOCITY_TICK_CLUSTER_GAP = 4  # merge rows closer than this
_VELOCITY_MIN_TICKS = 4  # fewer ticks => unreliable (need real velocity scale)
_VELOCITY_BRIGHTNESS_THRESHOLD = 40
_VELOCITY_SEARCH_WIDTH_PX = 30  # search width around each scale
_VELOCITY_MIN_UNIFORMITY = 0.7  # minimum uniformity for reliable scale


@dataclass
class VelocityScaleResult:
    """Detected velocity scale on one side of the frame."""

    tick_rows: list[float]
    top_y: float
    bottom_y: float
    axis_top_y: float  # top of the axis line (full velocity scale height)
    axis_bottom_y: float  # bottom of the axis line
    x_center: float
    confidence: float


def _detect_vertical_scale_at_x(
    gray: np.ndarray,
    x_center: int,
    search_half_width: int = _VELOCITY_SEARCH_WIDTH_PX,
    y_range: tuple[int, int] | None = None,
) -> VelocityScaleResult | None:
    """Detect a vertical velocity scale near x_center.

    Looks for a vertical axis line with horizontal ticks extending from it.
    The scale is a thin vertical bright line with periodic horizontal marks.

    Args:
        y_range: Optional (y0, y1) to limit vertical search. When provided,
            the axis-brightness threshold uses the band height instead of
            full frame height, fixing detection on narrow spectral bands.
    """
    h, w = gray.shape
    x0 = max(0, x_center - search_half_width)
    x1 = min(w, x_center + search_half_width + 1)

    if y_range is not None:
        y0, y1 = y_range
        y0 = max(0, y0)
        y1 = min(h - 1, y1)
        search_h = y1 - y0 + 1
    else:
        y0, y1 = 0, h - 1
        search_h = h

    strip = gray[y0 : y1 + 1, x0:x1]

    if strip.size == 0:
        return None

    # Look for the vertical axis line: a column with many bright pixels
    col_bright = (strip > _VELOCITY_BRIGHTNESS_THRESHOLD).sum(axis=0)
    # Use search height for threshold, not full frame height, so narrow
    # spectral bands (e.g. 86 px in an 800 px frame) are still detected.
    axis_candidates = np.where(col_bright > search_h * 0.20)[0]

    if len(axis_candidates) == 0:
        return None

    # Use the center of the axis region
    axis_x_local = int(np.mean(axis_candidates))
    axis_x_global = x0 + axis_x_local

    # Find the full vertical extent of the axis line.
    # The axis is a continuous vertical bright column; find its top and bottom.
    axis_col = strip[:, axis_x_local]
    axis_bright_rows = np.where(axis_col > _VELOCITY_BRIGHTNESS_THRESHOLD)[0]
    if len(axis_bright_rows) == 0:
        return None
    # Cluster consecutive bright rows to find the main axis extent
    axis_clusters: list[list[int]] = [[axis_bright_rows[0]]]
    for r in axis_bright_rows[1:]:
        if r - axis_clusters[-1][-1] <= 3:
            axis_clusters[-1].append(r)
        else:
            axis_clusters.append([r])
    # Use the longest cluster as the axis extent
    longest_cluster = max(axis_clusters, key=len)
    axis_top_y = float(y0 + longest_cluster[0])
    axis_bottom_y = float(y0 + longest_cluster[-1])

    # Now look for horizontal ticks extending from the axis
    # A tick is a short horizontal bright segment starting at the axis
    # Look for rows where there's a bright pixel at the axis and a few pixels away
    tick_rows = []
    for y in range(y0, y1 + 1):
        # Check if there's a bright pixel at the axis
        if gray[y, axis_x_global] <= _VELOCITY_BRIGHTNESS_THRESHOLD:
            continue
        # Look for bright pixels extending to the right (for left scale) or left (for right scale)
        # We check both directions to be generic
        has_extension = False
        # Check right side
        for dx in range(3, min(15, w - axis_x_global)):
            if gray[y, axis_x_global + dx] > _VELOCITY_BRIGHTNESS_THRESHOLD:
                has_extension = True
                break
        if not has_extension:
            # Check left side
            for dx in range(3, min(15, axis_x_global)):
                if gray[y, axis_x_global - dx] > _VELOCITY_BRIGHTNESS_THRESHOLD:
                    has_extension = True
                    break
        if has_extension:
            tick_rows.append(float(y))

    if len(tick_rows) < _VELOCITY_MIN_TICKS:
        return None

    # Cluster consecutive rows into ticks
    clusters: list[list[float]] = [[tick_rows[0]]]
    for r in tick_rows[1:]:
        if r - clusters[-1][-1] <= _VELOCITY_TICK_CLUSTER_GAP:
            clusters[-1].append(r)
        else:
            clusters.append([r])

    # Get center of each cluster
    tick_centers = [float(sum(c) / len(c)) for c in clusters]
    # Filter out ticks that are too thick
    tick_centers = [tc for tc, c in zip(tick_centers, clusters) if len(c) <= _VELOCITY_TICK_MAX_HEIGHT]

    if len(tick_centers) < _VELOCITY_MIN_TICKS:
        return None

    # Compute vertical extent and uniformity
    top_y = min(tick_centers)
    bottom_y = max(tick_centers)
    gaps = np.diff(tick_centers)
    if len(gaps) == 0:
        return None
    median_gap = float(np.median(gaps))
    std_gap = float(np.std(gaps))
    uniformity = 1.0 - min(std_gap / median_gap, 1.0) if median_gap > 0 else 0.0

    if uniformity < _VELOCITY_MIN_UNIFORMITY:
        return None

    count_factor = min(len(tick_centers) / 10.0, 1.0)
    confidence = uniformity * count_factor

    return VelocityScaleResult(
        tick_rows=tick_centers,
        top_y=top_y,
        bottom_y=bottom_y,
        axis_top_y=axis_top_y,
        axis_bottom_y=axis_bottom_y,
        x_center=float(axis_x_global),
        confidence=confidence,
    )


def detect_velocity_scales(
    pixel_array: np.ndarray,
    band_x_range: tuple[float, float] | None = None,
    band_y: float | None = None,
    channel_order: str = "rgb",
) -> tuple[VelocityScaleResult | None, VelocityScaleResult | None]:
    """Detect left and right velocity scales flanking the spectral band.

    Args:
        pixel_array: RGB or grayscale image.
        band_x_range: Optional (x0, x1) of the spectral band. If provided,
            scales are searched just outside this range. Otherwise searches
            the outer 20% of frame width.
        band_y: Optional y-center of the time scale (bottom of spectral band).
            If provided, velocity scale search is limited to the vertical extent
            of the spectral band rather than the full frame height.
        channel_order: Color channel order for 3D input.

    Returns:
        Tuple of (left_scale, right_scale). Each is None if not detected.
    """
    if pixel_array.ndim not in (2, 3):
        return None, None
    if pixel_array.size == 0:
        return None, None

    if pixel_array.ndim == 3:
        if channel_order == "bgr":
            gray = 0.114 * pixel_array[..., 0] + 0.587 * pixel_array[..., 1] + 0.299 * pixel_array[..., 2]
        else:
            gray = 0.299 * pixel_array[..., 0] + 0.587 * pixel_array[..., 1] + 0.114 * pixel_array[..., 2]
    else:
        gray = pixel_array.copy()
    gray = np.asarray(gray, dtype=np.float32)

    h, w = gray.shape

    if band_x_range is not None:
        band_x0, band_x1 = band_x_range
        # Left scale: just to the left of the band
        left_x_center = max(_VELOCITY_SEARCH_WIDTH_PX, int(band_x0) - _VELOCITY_SEARCH_WIDTH_PX)
        # Right scale: just to the right of the band
        right_x_center = min(w - _VELOCITY_SEARCH_WIDTH_PX - 1, int(band_x1) + _VELOCITY_SEARCH_WIDTH_PX)
    else:
        # Search near frame edges — Samsung velocity axes sit at the very
        # border (x≈5 / x≈w-5), not at 10%/90% width.
        left_x_center = int(w * 0.05)
        right_x_center = int(w * 0.95)

    # Limit vertical search to spectral band height when band_y is known.
    # Without this, the axis-brightness threshold (20% of search height) can
    # trigger false detections on bright B-mode areas for standard frames.
    # For compressed frames, the velocity axis extends well above band_y, so
    # we expand the search to 2× the distance from top to band_y.
    if band_y is not None and band_y > 0:
        y_max = min(h - 1, max(int(band_y) + _VELOCITY_SEARCH_WIDTH_PX, int(band_y * 2)))
        y_range = (0, y_max)
    else:
        y_range = (0, h - 1)

    left_scale = _detect_vertical_scale_at_x(gray, left_x_center, y_range=y_range)
    right_scale = _detect_vertical_scale_at_x(gray, right_x_center, y_range=y_range)

    return left_scale, right_scale


@dataclass
class SamsungDopplerScales:
    """Complete set of detected scales for a Samsung Doppler frame."""

    time_scale: TickDetectionResult
    left_velocity_scale: VelocityScaleResult | None
    right_velocity_scale: VelocityScaleResult | None
    bottom_velocity_scale: TickDetectionResult | None = None
    refined_roi: tuple[float, float, float, float] | None = field(default=None)
    # refined_roi is (x0, y0, x1, y1) or None if detection failed


def detect_samsung_doppler_scales(
    pixel_array: np.ndarray,
    channel_order: str = "rgb",
) -> SamsungDopplerScales:
    """Detect all Doppler scales and compute refined ROI for Samsung frames.

    Detects:
    - Time scale at bottom (vertical ticks) for sweep frequency
    - Left velocity scale (horizontal ticks) for left ROI boundary
    - Right velocity scale (horizontal ticks) for right ROI boundary

    Returns SamsungDopplerScales with refined ROI boundaries based on scales.
    """
    time_scale = detect_ticks(pixel_array, channel_order=channel_order)
    left_scale, right_scale = detect_velocity_scales(
        pixel_array,
        band_x_range=_time_band_x_range(time_scale),
        band_y=time_scale.band_y,
        channel_order=channel_order,
    )
    bottom_scale = _bottom_velocity_scale(pixel_array, time_scale, channel_order)
    refined_roi = _refined_roi_from_scales(
        pixel_array, time_scale, left_scale, right_scale, bottom_scale, channel_order
    )
    return SamsungDopplerScales(
        time_scale=time_scale,
        left_velocity_scale=left_scale,
        right_velocity_scale=right_scale,
        bottom_velocity_scale=bottom_scale,
        refined_roi=refined_roi,
    )


def _time_band_x_range(time_scale: TickDetectionResult) -> tuple[float, float] | None:
    """Horizontal extent of the spectral band, inferred from the time ruler."""
    if time_scale.confidence < 0.3 or len(time_scale.tick_positions) < 2:
        return None
    band_x_min = min(time_scale.tick_positions)
    band_x_max = max(time_scale.tick_positions)
    margin = (band_x_max - band_x_min) * 0.15
    return (band_x_min - margin, band_x_max + margin)


def _gray_channel(pixel_array: np.ndarray, channel_order: str) -> np.ndarray:
    """Collapse a colour frame to luminance, honouring the channel order."""
    if pixel_array.ndim != 3:
        return np.asarray(pixel_array, dtype=np.float32)
    if channel_order == "bgr":
        return np.asarray(0.114 * pixel_array[..., 0] + 0.587 * pixel_array[..., 1] + 0.299 * pixel_array[..., 2])
    return np.asarray(0.299 * pixel_array[..., 0] + 0.587 * pixel_array[..., 1] + 0.114 * pixel_array[..., 2])


def _bottom_velocity_scale(
    pixel_array: np.ndarray,
    time_scale: TickDetectionResult,
    channel_order: str,
) -> TickDetectionResult | None:
    """Vertical marks on the horizontal ruler: Samsung's primary velocity scale.

    Worth looking for only when the time ruler itself was found, because the
    marks sit on the ruler row.
    """
    if time_scale.confidence < 0.3 or time_scale.band_y <= 0:
        return None
    gray = _gray_channel(pixel_array, channel_order)
    return detect_bottom_velocity_scale(np.asarray(gray, dtype=np.float32), ruler_y=int(time_scale.band_y))


def _has_time_scale(time_scale: TickDetectionResult) -> bool:
    """Real Doppler rulers carry 10-30+ ticks; five is the floor for a usable one."""
    return time_scale.confidence >= 0.4 and len(time_scale.tick_positions) >= 5


def _scale_is_usable(scale: VelocityScaleResult | None) -> bool:
    return scale is not None and scale.confidence >= 0.4 and len(scale.tick_rows) >= 4


def _bottom_scale_is_usable(scale: TickDetectionResult | None) -> bool:
    return scale is not None and scale.confidence >= 0.3 and len(scale.tick_positions) >= 5


def _refined_roi_from_scales(
    pixel_array: np.ndarray,
    time_scale: TickDetectionResult,
    left_scale: VelocityScaleResult | None,
    right_scale: VelocityScaleResult | None,
    bottom_scale: TickDetectionResult | None,
    channel_order: str,
) -> tuple[float, float, float, float] | None:
    """Refined ROI, or None when the frame does not carry a valid Doppler panel.

    A time scale AND at least one velocity scale are required. The velocity scale
    can be the left/right vertical axes OR the bottom horizontal one.
    """
    has_left = _scale_is_usable(left_scale)
    has_right = _scale_is_usable(right_scale)
    has_bottom = _bottom_scale_is_usable(bottom_scale)
    if not _has_time_scale(time_scale) or not (has_left or has_right or has_bottom):
        return None

    h, w = pixel_array.shape[:2]
    bottom_y = time_scale.band_y
    left_x = _left_boundary(time_scale, left_scale, has_left)
    right_x = _right_boundary(time_scale, right_scale, has_right, float(w))
    top_y = _top_boundary(left_scale, has_left, right_scale, has_right, bottom_y)
    left_x, right_x, top_y = _constrain_roi(left_x, right_x, top_y, bottom_y, float(w), float(h))
    bottom_y = min(bottom_y, float(h))

    if not (right_x > left_x and bottom_y > top_y):
        return None
    if not _roi_band_is_dark(pixel_array, channel_order, bottom_y, has_bottom, bottom_scale):
        return None
    logger.debug("Refined ROI from scales: (%.1f, %.1f, %.1f, %.1f)", left_x, top_y, right_x, bottom_y)
    return (left_x, top_y, right_x, bottom_y)


def _left_boundary(time_scale: TickDetectionResult, left_scale: VelocityScaleResult | None, has_left: bool) -> float:
    if has_left and left_scale is not None:
        return left_scale.x_center + 5  # Just inside the scale
    if time_scale.tick_positions:
        return min(time_scale.tick_positions) - 10
    return 0.0


def _right_boundary(
    time_scale: TickDetectionResult,
    right_scale: VelocityScaleResult | None,
    has_right: bool,
    frame_width: float,
) -> float:
    if has_right and right_scale is not None:
        return right_scale.x_center - 5  # Just inside the scale
    if time_scale.tick_positions:
        return max(time_scale.tick_positions) + 10
    return frame_width


def _top_boundary(
    left_scale: VelocityScaleResult | None,
    has_left: bool,
    right_scale: VelocityScaleResult | None,
    has_right: bool,
    bottom_y: float,
) -> float:
    """Top of the highest velocity-scale AXIS LINE, not of its ticks.

    The axis line extends through the full spectral band height, while ticks may
    not reach the very top/bottom.
    """
    candidates = []
    if has_left and left_scale is not None:
        candidates.append(left_scale.axis_top_y)
    if has_right and right_scale is not None:
        candidates.append(right_scale.axis_top_y)
    if candidates:
        return min(candidates)
    # Should not happen since we require at least one scale
    return bottom_y * 0.3


def _constrain_roi(
    left_x: float,
    right_x: float,
    top_y: float,
    bottom_y: float,
    frame_width: float,
    frame_height: float,
) -> tuple[float, float, float]:
    """Apply the three Samsung panel constraints: width, height and lower half.

    1. Width must be >= 90% of frame width.
    2. Height must be 30%-70% of frame height.
    3. The panel lives in the lower half of the frame.
    """
    min_width = frame_width * 0.9
    roi_width = right_x - left_x
    if roi_width < min_width:
        deficit = min_width - roi_width
        left_x -= deficit / 2
        right_x += deficit / 2
        left_x = max(0.0, left_x)
        right_x = min(frame_width, right_x)

    roi_height = bottom_y - top_y
    min_height = frame_height * 0.3
    max_height = frame_height * 0.7
    if roi_height < min_height:
        top_y = bottom_y - min_height  # expand upward, bottom stays on the ruler
    elif roi_height > max_height:
        top_y = bottom_y - max_height  # shrink from the top, bottom stays put

    if top_y < frame_height * 0.5:
        top_y = frame_height * 0.5
    return left_x, right_x, top_y


def _roi_band_is_dark(
    pixel_array: np.ndarray,
    channel_order: str,
    bottom_y: float,
    has_bottom_scale: bool,
    bottom_scale: TickDetectionResult | None,
) -> bool:
    """The refined ROI must sit over a dark spectral band, not bright B-mode tissue.

    The darkness check is skipped when the bottom velocity scale confirms the
    ruler: Samsung dual-spectrum frames have B-mode tissue above the ruler, but
    the velocity scale marks prove the panel is real.
    """
    if has_bottom_scale and bottom_scale is not None and bottom_scale.confidence >= 0.4:
        return True
    gray = _gray_channel(pixel_array, channel_order)
    if spectral_band_is_dark(np.asarray(gray, dtype=np.float32), bottom_y):
        return True
    logger.debug("Refined ROI rejected: region above the time ruler is bright (B-mode-like)")
    return False
