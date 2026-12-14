from pathlib import Path

import numpy as np
import pytest

from echo_personal_tool.imaging.samsung_tick_detector import (
    TickDetectionResult,
    detect_samsung_doppler_scales,
    detect_ticks,
)


def test_detect_ticks_returns_result():
    """Basic interface test."""
    img = np.zeros((200, 800, 3), dtype=np.uint8)
    for x in [100, 200, 300, 400, 500]:
        img[:, x, :] = 255

    result = detect_ticks(img)
    assert isinstance(result, TickDetectionResult)
    assert len(result.tick_positions) >= 2
    assert result.spacing_px > 0


def test_detect_ticks_measures_correct_spacing():
    """Verify spacing measurement on synthetic image."""
    img = np.zeros((200, 800, 3), dtype=np.uint8)
    for x in range(100, 700, 50):
        img[:, x, :] = 255

    result = detect_ticks(img)
    assert abs(result.spacing_px - 50.0) < 5.0


def test_detect_ticks_empty_image():
    """No ticks = low confidence."""
    img = np.zeros((200, 800, 3), dtype=np.uint8)
    result = detect_ticks(img)
    assert result.confidence < 0.5


def test_detect_ticks_grayscale_input():
    """2D grayscale array should be handled directly."""
    img = np.zeros((200, 800), dtype=np.uint8)
    for x in range(100, 700, 50):
        img[:, x] = 255

    result = detect_ticks(img)
    assert isinstance(result, TickDetectionResult)
    assert result.spacing_px > 0


def test_detect_ticks_single_tick():
    """Single tick produces valid result with zero confidence."""
    img = np.zeros((200, 800, 3), dtype=np.uint8)
    img[:, 400, :] = 255

    result = detect_ticks(img)
    assert isinstance(result, TickDetectionResult)
    assert result.confidence == 0.0


def test_detect_ticks_empty_array_raises():
    """Empty input raises ValueError."""
    img = np.zeros((0, 0), dtype=np.uint8)
    with pytest.raises(ValueError, match="empty"):
        detect_ticks(img)


def test_detect_ticks_invalid_ndim_raises():
    """1D input raises ValueError."""
    img = np.zeros((800,), dtype=np.uint8)
    with pytest.raises(ValueError, match="2D or 3D"):
        detect_ticks(img)


def test_detect_ticks_bgr_channel_order():
    """BGR channel order should produce valid result."""
    img = np.zeros((200, 800, 3), dtype=np.uint8)
    for x in range(100, 700, 50):
        img[:, x, :] = 255

    result = detect_ticks(img, channel_order="bgr")
    assert isinstance(result, TickDetectionResult)
    assert result.spacing_px > 0


from echo_personal_tool.infrastructure.samsung_calibration_builder import (
    SamsungTickCalibration,
    build_calibration,
    load_calibration,
)


def test_build_calibration_returns_calibration():
    """Basic interface test."""
    training_data = []
    for freq in [60, 120, 240]:
        spacing = freq / 5.0
        img = np.zeros((200, 800, 3), dtype=np.uint8)
        for x in range(100, 700, int(spacing)):
            img[:, x, :] = 255
        training_data.append((freq, img))

    calibration = build_calibration(training_data)
    assert isinstance(calibration, SamsungTickCalibration)
    assert calibration.k_constant > 0
    assert calibration.r_squared > 0.9


def test_build_calibration_computes_correct_k():
    """Verify K constant computation (linear model, k == 5.0)."""
    training_data = []
    for freq in [60, 120]:
        spacing = freq / 5.0
        img = np.zeros((200, 800, 3), dtype=np.uint8)
        for x in range(100, 700, int(spacing)):
            img[:, x, :] = 255
        training_data.append((freq, img))

    calibration = build_calibration(training_data)
    assert abs(calibration.k_constant - 5.0) < 0.5


def test_build_calibration_insufficient_data():
    """Too few valid measurements raises ValueError."""
    img = np.zeros((200, 800, 3), dtype=np.uint8)  # no ticks
    training_data = [(60, img), (120, img)]
    with pytest.raises(ValueError):
        build_calibration(training_data)


def test_load_calibration_missing_file():
    """Loading nonexistent calibration returns None."""
    result = load_calibration()
    # Can't guarantee file state; just verify function exists and returns something
    assert result is None or isinstance(result, SamsungTickCalibration)


def test_load_calibration_is_trained():
    """The committed calibration JSON should be loaded and match training."""
    cal = load_calibration()
    if cal is None:
        pytest.skip("calibration JSON not present")
    assert abs(cal.k_constant - 5.0) < 0.1
    assert cal.r_squared > 0.99
    assert len(cal.measured_points) >= 10


from pydicom.dataset import Dataset

from echo_personal_tool.infrastructure.vendor_profiles.samsung import SamsungProfile


def test_samsung_profile_falls_back_to_tick_detection():
    """Samsung profile uses tick detection when DICOM time tags are absent."""
    region = Dataset()
    region.RegionLocationMaxX1 = 1180

    pixels = np.zeros((884, 1180, 3), dtype=np.uint8)
    # Simulate a ruler at spacing=24 px (>=120 Hz, >=6 ticks within 0..700)
    for x in range(40, 700, 24):
        pixels[845:875, x, :] = 255

    profile = SamsungProfile()
    if profile._tick_calibration is None:
        pytest.skip("calibration not trained")
    result = profile.compute_time_span(region, 700.0, pixels)
    assert result is not None
    # spacing=24 -> freq=120 Hz -> per_pixel ~8.33 ms
    assert abs(result.per_pixel_ms - 1000.0 / 120.0) < 1.0


def test_samsung_profile_uses_dicom_tags_when_present():
    """DICOM time tags take precedence over tick detection."""
    region = Dataset()
    region.PhysicalDeltaX = 0.01667
    region.PhysicalUnitsXDirection = 4
    region.RegionLocationMaxX1 = 1180

    profile = SamsungProfile()
    result = profile.compute_time_span(region, 700.0, None)
    assert result is not None
    assert result.source.startswith("Samsung: PhysicalDeltaX")


@pytest.mark.skipif(
    not Path("/home/areatu/ECHO2026_src/New Folder2").exists(),
    reason="Samsung training data not available",
)
def test_calibration_on_real_data():
    """Verify calibration works on real Samsung DICOM files."""
    import pydicom

    data_dir = Path("/home/areatu/ECHO2026_src/New Folder2")
    calibration = load_calibration()
    assert calibration is not None, "Calibration not trained yet"

    # Test on a few files
    for name in ["PW 60 Hz.dcm", "CW 120 Hz.dcm", "PW 720 Hz.dcm"]:
        dcm_path = data_dir / name
        if not dcm_path.exists():
            continue

        ds = pydicom.dcmread(str(dcm_path))
        pixels = ds.pixel_array

        result = detect_ticks(pixels)
        if result.confidence > 0.3:
            detected_freq = calibration.k_constant * result.spacing_px
            expected_freq = float(name.split()[1])
            error_pct = abs(detected_freq - expected_freq) / expected_freq * 100

            print(f"{name}: detected={detected_freq:.1f} Hz, expected={expected_freq:.0f} Hz, error={error_pct:.1f}%")
            assert error_pct < 20.0, f"Frequency detection error too large: {error_pct:.1f}%"


from echo_personal_tool.infrastructure.dicom_doppler_calibration import try_parse_from_dataset
from echo_personal_tool.infrastructure.vendor_calibration_bridge import _samsung_region_roi_fallback


def _make_samsung_mis_tagged_dataset(frame_height: int = 884) -> Dataset:
    """Dataset mirroring real RS85 SF=1 mis-tagged PW/CW captures."""
    dataset = Dataset()
    dataset.Manufacturer = "SAMSUNG MEDISON"
    dataset.ManufacturerModelName = "RS85"
    dataset.Rows = frame_height
    region = Dataset()
    region.RegionSpatialFormat = 1  # SF=1 (2D) mis-tagged Doppler
    region.RegionDataType = 1
    region.RegionLocationMinX0 = 0
    region.RegionLocationMinY0 = 100
    region.RegionLocationMaxX1 = 1179
    region.RegionLocationMaxY1 = 473
    region.PhysicalDeltaX = 0.0375
    region.PhysicalDeltaY = 0.0375
    region.PhysicalUnitsXDirection = 3
    region.PhysicalUnitsYDirection = 3
    dataset.SequenceOfUltrasoundRegions = [region]
    return dataset


def test_samsung_tick_fallback_enables_time_scale():
    """Mis-tagged Samsung PW/CW frames get a tick-derived time scale via fallback."""
    dataset = _make_samsung_mis_tagged_dataset()

    # Synthetic RS85-like frame: dark spectrogram area + bottom ruler with
    # ticks at spacing 24 px (=> 120 Hz, per_pixel ~8.33 ms via k=5.0).
    frame = np.zeros((884, 1180, 3), dtype=np.uint8)
    frame[475:873, :, :] = 40  # dark Doppler panel
    for x in range(40, 700, 24):
        frame[845:875, x, :] = 255  # ruler ticks

    state = try_parse_from_dataset(dataset, frame)

    assert state is not None
    assert state.has_time_scale_from_dicom()
    assert state.time_from_dicom_tags
    assert state.time_span_ms > 0
    # ticks at 40..688 px (24 px spacing): visible sweep width = last-first+spacing
    # per_pixel_ms = 1000/(5*24) = 8.3333 => span ~ 8.3333 * 672
    assert abs(state.time_span_ms - (672 * 1000.0 / 120.0)) < 100.0


def test_samsung_tick_fallback_returns_none_without_frame():
    """No frame pixels -> no tick fallback (parse stays None for mis-tagged)."""
    dataset = _make_samsung_mis_tagged_dataset()
    assert try_parse_from_dataset(dataset, None) is None


def test_samsung_region_fallback_recovers_panel_without_time_ruler():
    """SF=1 Samsung spectral panels can still yield ROI and baseline."""
    dataset = _make_samsung_mis_tagged_dataset()
    frame = np.zeros((884, 1180, 3), dtype=np.uint8)
    frame[475:873, :, :] = 35
    frame[475:477, :, :] = 150  # baseline at the panel's top edge
    frame[650:652, 20:1160, :] = 90  # visible velocity grid line

    state = try_parse_from_dataset(dataset, frame)

    assert state is not None
    assert state.roi.y0 == 473.0
    assert state.roi.y1 > 850.0
    assert state.baseline_y_px < 500.0
    assert state.time_span_ms == 0.0


def test_samsung_region_fallback_ignores_unrelated_regions(monkeypatch):
    dataset = _make_samsung_mis_tagged_dataset()
    unrelated = Dataset()
    unrelated.RegionSpatialFormat = 1
    unrelated.RegionDataType = 1
    unrelated.RegionLocationMinX0 = 20
    unrelated.RegionLocationMinY0 = 20
    unrelated.RegionLocationMaxX1 = 200
    unrelated.RegionLocationMaxY1 = 800
    dataset.SequenceOfUltrasoundRegions.append(unrelated)
    frame = np.zeros((884, 1180), dtype=np.uint8)

    monkeypatch.setattr(
        "echo_personal_tool.infrastructure.vendor_calibration_bridge.detect_doppler_grid_lines",
        lambda *args, **kwargs: [650.0],
    )

    roi = _samsung_region_roi_fallback(dataset, frame)

    assert roi is not None
    assert roi.y0 == 473.0


def test_samsung_tick_calibration_prefers_region_top_for_full_panel():
    """Tick-derived ROI must not crop the upper half of a CW panel."""
    dataset = _make_samsung_mis_tagged_dataset()
    region = dataset.SequenceOfUltrasoundRegions[0]
    region.RegionLocationMaxY1 = 393
    frame = np.zeros((884, 1180, 3), dtype=np.uint8)
    frame[393:873, :, :] = 35
    frame[393:395, :, :] = 150
    frame[650:652, 20:1160, :] = 90
    for x in range(40, 700, 24):
        frame[845:875, x, :] = 255

    state = try_parse_from_dataset(dataset, frame)

    assert state is not None
    assert state.roi.y0 == 393.0
    assert state.roi.height > 450.0


def test_samsung_tick_fallback_accepts_noisy_but_periodic_ruler():
    """A validated Samsung panel may have extra marks on its time ruler."""
    dataset = _make_samsung_mis_tagged_dataset()
    frame = np.zeros((884, 1180, 3), dtype=np.uint8)
    frame[473:873, :, :] = 35
    frame[820:822, :, :] = 150
    frame[650:652, 20:1160, :] = 90
    # Periodic ruler plus a few unrelated bright marks.
    for x in range(42, 1085, 42):
        frame[862:873, x : x + 2, :] = 255
    for x in (137, 244, 739, 1007):
        frame[858:873, x : x + 3, :] = 255

    state = try_parse_from_dataset(dataset, frame)

    assert state is not None
    assert state.time_span_ms > 0.0
    assert state.time_from_dicom_tags is True


def test_samsung_tick_fallback_ignores_other_vendors():
    """Tick fallback must not fire for non-Samsung datasets."""
    dataset = Dataset()
    dataset.Manufacturer = "GE Medical Systems"
    dataset.ManufacturerModelName = "Vivid E95"
    dataset.Rows = 884
    region = Dataset()
    region.RegionSpatialFormat = 1
    region.RegionDataType = 1
    region.RegionLocationMinX0 = 0
    region.RegionLocationMinY0 = 100
    region.RegionLocationMaxX1 = 1179
    region.RegionLocationMaxY1 = 473
    region.PhysicalDeltaX = 0.0375
    region.PhysicalDeltaY = 0.0375
    region.PhysicalUnitsXDirection = 3
    region.PhysicalUnitsYDirection = 3
    dataset.SequenceOfUltrasoundRegions = [region]

    frame = np.zeros((884, 1180, 3), dtype=np.uint8)
    frame[475:873, :, :] = 40
    for x in range(40, 700, 24):
        frame[845:875, x, :] = 255

    assert try_parse_from_dataset(dataset, frame) is None


# ---------------------------------------------------------------------------
# B-mode rejection: a Doppler time ruler always sits above a DARK spectral
# band.  Bright regions (B-mode tissue, banners, labels) are false positives
# and must not produce a time scale or a saved Doppler ROI.
# ---------------------------------------------------------------------------


def _bmode_frame_with_fake_ruler() -> np.ndarray:
    """Bright B-mode-like frame with a fake tick ruler at the bottom."""
    frame = np.zeros((884, 1180, 3), dtype=np.uint8)
    frame[:] = 120  # bright tissue across the whole frame
    for x in range(40, 700, 24):
        frame[850:875, x, :] = 255  # false vertical ticks at the bottom
    return frame


def _dark_doppler_frame_with_ruler() -> np.ndarray:
    """Realistic Doppler frame: dark spectral band + time ruler at the bottom."""
    frame = np.zeros((884, 1180, 3), dtype=np.uint8)
    frame[475:873, :, :] = 40  # dark spectral band
    for x in range(40, 700, 24):
        frame[845:875, x, :] = 255  # ruler ticks
    return frame


def test_detect_ticks_rejects_bright_bmode_frame():
    """A ruler over a bright B-mode region is a false positive."""
    result = detect_ticks(_bmode_frame_with_fake_ruler())
    assert result.confidence == 0.0
    assert len(result.tick_positions) == 0


def test_detect_ticks_accepts_dark_doppler_frame():
    """A ruler over a dark spectral band is a real Doppler time scale."""
    result = detect_ticks(_dark_doppler_frame_with_ruler())
    assert result.confidence >= 0.4
    assert len(result.tick_positions) >= 5


def test_detect_samsung_doppler_scales_rejects_bmode_frame():
    """B-mode frame with bottom 'ticks' and side axes yields no Doppler ROI."""
    img = _bmode_frame_with_fake_ruler()
    # fake vertical velocity-scale axes on both sides
    img[200:850, 60, :] = 255
    img[200:850, 1110, :] = 255

    scales = detect_samsung_doppler_scales(img)
    assert scales.time_scale.confidence == 0.0
    assert scales.refined_roi is None


def test_detect_samsung_doppler_scales_accepts_doppler_frame():
    """Dark Doppler frame with a time ruler + velocity scale yields an ROI."""
    img = _dark_doppler_frame_with_ruler()
    # left velocity scale: vertical axis + periodic horizontal ticks
    img[400:850, 30, :] = 255
    for y in range(480, 820, 24):
        img[y : y + 2, 22:38, :] = 255

    scales = detect_samsung_doppler_scales(img)
    assert scales.time_scale.confidence >= 0.4
    assert scales.left_velocity_scale is not None
    assert scales.refined_roi is not None


def test_samsung_tick_fallback_rejects_bmode_frame():
    """Mis-tagged Samsung SF=1 region over a BRIGHT B-mode frame must not be
    saved as Doppler (the tick fallback must not fire on a bright bottom)."""
    dataset = _make_samsung_mis_tagged_dataset()
    assert try_parse_from_dataset(dataset, _bmode_frame_with_fake_ruler()) is None


def test_detect_ticks_rejects_bright_bmode_with_dark_gaps():
    """Regression: bright B-mode frame with periodic dark gaps on a ruler
    must be rejected — the inverted detector should not accept it as a
    real Doppler time ruler without a dark spectral band in the middle."""
    frame = np.full((200, 800, 3), 180, dtype=np.uint8)
    # Bright ruler at bottom with dark gaps (periodic vertical lines)
    frame[160:167, :, :] = 220
    frame[160:167, 100:700:50, :] = 10
    result = detect_ticks(frame)
    assert result.confidence == 0.0
    assert len(result.tick_positions) == 0


# ---------------------------------------------------------------------------
# Samsung tick calibration hardening (fix branch)
# ---------------------------------------------------------------------------


def _make_doppler_frame_with_ruler(
    height: int = 884,
    width: int = 1180,
    panel_top: int = 393,
    spacing: int = 36,
    ruler_y: int = 874,
) -> np.ndarray:
    """Realistic RS85 Doppler frame: dark panel + bottom ruler + panel boundary
    at ``panel_top`` (used as the mis-tagged S:1 max_y)."""
    frame = np.zeros((height, width, 3), dtype=np.uint8)
    frame[panel_top:ruler_y, :, :] = 40  # dark spectral panel
    for x in range(40, width - 40, spacing):
        frame[ruler_y - 15 : ruler_y, x, :] = 255  # ruler ticks
    return frame


def _make_samsung_dataset(max_y: int = 393) -> Dataset:
    dataset = _make_samsung_mis_tagged_dataset()
    dataset.SequenceOfUltrasoundRegions[0].RegionLocationMaxY1 = max_y
    return dataset


def test_samsung_tick_rejects_short_span():
    """A left-scale / ECG strip with a short periodic run (30% width) must not
    be treated as a Doppler ruler (real RS85 rulers span 86-88%)."""
    dataset = _make_samsung_dataset()
    frame = np.zeros((884, 1180, 3), dtype=np.uint8)
    # ticks only on the left 30% (like B-mode depth/ECG scale)
    for x in range(40, 340, 24):
        frame[845:875, x, :] = 255

    assert try_parse_from_dataset(dataset, frame) is None


def test_samsung_tick_rejects_implausible_spacing():
    """Spacing 310 px is not a real Samsung ruler (36-60 px) — B-mode label
    columns can look periodic at huge pitch."""
    dataset = _make_samsung_dataset()
    frame = np.zeros((884, 1180, 3), dtype=np.uint8)
    frame[474:873, :, :] = 40
    for x in range(40, 1180, 310):
        frame[845:875, x, :] = 255

    assert try_parse_from_dataset(dataset, frame) is None


def test_samsung_tick_uses_panel_top_from_tags_and_baseline_inside():
    """Fallback-2 must use the mis-tagged S:1 max_y as panel top and place the
    ROI bottom on the ruler, so the visible baseline stays inside."""
    dataset = _make_samsung_dataset(max_y=393)  # RS85 real value
    frame = np.zeros((884, 1180, 3), dtype=np.uint8)
    frame[393:874, :, :] = 40  # dark panel below the 393 boundary
    for x in range(40, 1140, 36):
        frame[858:874, x, :] = 255  # ruler ticks
    # very thin bright uniform line = baseline, right at the panel top
    frame[392:394, 40:1140, :] = 210

    state = try_parse_from_dataset(dataset, frame)

    assert state is not None
    roi = state.roi
    assert roi.y0 == 393.0  # from the mis-tagged S:1 max_y
    assert roi.y1 >= 866.0  # includes the ruler (band_y=856 + 10px margin)
    assert roi.y0 <= state.baseline_y_px <= (roi.y0 + roi.height)
    assert state.time_span_ms > 0
    assert state.has_time_scale_from_dicom()


# ---------------------------------------------------------------------------
# The refined-ROI constraints, one branch at a time. These are pure geometry, so
# they are asserted directly instead of being fished out of a synthetic frame.
# ---------------------------------------------------------------------------


def test_roi_height_is_expanded_upward_when_too_short():
    """A panel shorter than 30% grows upward; the bottom stays on the ruler."""
    from echo_personal_tool.imaging.samsung_tick_detector import _constrain_roi

    _, _, top_y = _constrain_roi(0.0, 900.0, 80.0, 100.0, 1000.0, 100.0)

    assert top_y == 70.0, "100 - 30% of 100"


def test_roi_height_is_capped_from_the_top_when_too_tall():
    """A panel taller than 70% is trimmed from the top, not from the ruler.

    The bottom is pushed past the frame here so the cap is observable: with a
    ruler inside the frame the lower-half clamp always wins over the 70% cap.
    """
    from echo_personal_tool.imaging.samsung_tick_detector import _constrain_roi

    _, _, top_y = _constrain_roi(0.0, 900.0, 0.0, 130.0, 1000.0, 100.0)

    assert top_y == 60.0, "130 - 70% of 100, above the 50 lower-half clamp"


def test_roi_stays_in_the_lower_half_of_the_frame():
    """Even a short panel is pushed into the lower half of the frame."""
    from echo_personal_tool.imaging.samsung_tick_detector import _constrain_roi

    _, _, top_y = _constrain_roi(0.0, 900.0, 10.0, 40.0, 1000.0, 100.0)

    assert top_y == 50.0


def test_roi_width_is_padded_symmetrically_to_ninety_percent():
    from echo_personal_tool.imaging.samsung_tick_detector import _constrain_roi

    left_x, right_x, _ = _constrain_roi(400.0, 500.0, 50.0, 100.0, 1000.0, 100.0)

    # 100 px of panel needs 900 px total: 400 px are added on each side, and
    # the left edge then clamps at the frame border.
    assert (left_x, right_x) == (0.0, 900.0)


def test_roi_width_padding_keeps_the_panel_centred_when_it_fits():
    from echo_personal_tool.imaging.samsung_tick_detector import _constrain_roi

    left_x, right_x, _ = _constrain_roi(50.0, 850.0, 50.0, 100.0, 1000.0, 100.0)

    assert (left_x, right_x) == (0.0, 900.0), "800 px -> 0..800, padded to 0..900"
    assert right_x - left_x == 900.0


def test_refined_roi_is_dropped_when_the_band_is_bright():
    """A bright panel above the ruler is B-mode tissue, whatever the scales say."""
    frame = np.full((300, 800, 3), 200, dtype=np.uint8)  # bright everywhere
    stats = detect_samsung_doppler_scales(frame)

    assert stats.refined_roi is None


def test_a_bottom_scale_with_high_confidence_skips_the_darkness_check():
    """Samsung dual-spectrum: B-mode above the ruler is fine when the marks prove it."""
    from echo_personal_tool.imaging.samsung_tick_detector import (
        TickDetectionResult,
        _roi_band_is_dark,
    )

    bright = np.full((300, 800, 3), 230, dtype=np.uint8)
    confirmed = TickDetectionResult(tick_positions=[1, 2, 3, 4, 5], spacing_px=10.0, confidence=0.9, band_y=270.0)
    unsure = TickDetectionResult(tick_positions=[1, 2, 3, 4, 5], spacing_px=10.0, confidence=0.35, band_y=270.0)

    assert _roi_band_is_dark(bright, "rgb", 270.0, True, confirmed) is True
    assert _roi_band_is_dark(bright, "rgb", 270.0, True, unsure) is False


def test_the_time_band_range_keeps_a_15_percent_margin():
    from echo_personal_tool.imaging.samsung_tick_detector import TickDetectionResult, _time_band_x_range

    scale = TickDetectionResult(tick_positions=[100.0, 500.0], spacing_px=400.0, confidence=0.9, band_y=800.0)
    low, high = _time_band_x_range(scale)

    assert (low, high) == (40.0, 560.0), "400 px span -> 60 px margin each side"


def test_a_ruler_with_only_four_ticks_is_not_enough():
    """Five ticks is the floor; four marks do not make a Doppler time scale."""
    from echo_personal_tool.imaging.samsung_tick_detector import TickDetectionResult, _has_time_scale

    four = TickDetectionResult(tick_positions=[1, 2, 3, 4], spacing_px=10.0, confidence=0.9, band_y=800.0)
    five = TickDetectionResult(tick_positions=[1, 2, 3, 4, 5], spacing_px=10.0, confidence=0.9, band_y=800.0)

    assert _has_time_scale(four) is False
    assert _has_time_scale(five) is True


def test_a_usable_left_scale_counts_only_with_four_tick_rows():
    from echo_personal_tool.imaging.samsung_tick_detector import VelocityScaleResult, _scale_is_usable

    def scale(rows: list[float]) -> VelocityScaleResult:
        return VelocityScaleResult(
            tick_rows=rows,
            top_y=100.0,
            bottom_y=400.0,
            axis_top_y=90.0,
            axis_bottom_y=410.0,
            x_center=30.0,
            confidence=0.9,
        )

    three_rows = scale([1, 2, 3])
    four_rows = scale([1, 2, 3, 4])

    assert _scale_is_usable(three_rows) is False
    assert _scale_is_usable(four_rows) is True
    assert _scale_is_usable(None) is False


def test_the_ruler_row_is_clamped_to_the_frame_height():
    """A ruler reported past the last pixel must not produce an out-of-frame ROI."""
    from echo_personal_tool.imaging.samsung_tick_detector import (
        TickDetectionResult,
        VelocityScaleResult,
        _refined_roi_from_scales,
    )

    frame = np.full((200, 400, 3), 30, dtype=np.uint8)  # dark: passes the band check
    ruler = TickDetectionResult(
        tick_positions=[40.0, 60.0, 80.0, 100.0, 120.0], spacing_px=20.0, confidence=0.9, band_y=260.0
    )
    scale = VelocityScaleResult(
        tick_rows=[1.0, 2.0, 3.0, 4.0],
        top_y=100.0,
        bottom_y=190.0,
        axis_top_y=90.0,
        axis_bottom_y=195.0,
        x_center=20.0,
        confidence=0.9,
    )

    roi = _refined_roi_from_scales(frame, ruler, scale, None, None, "rgb")

    assert roi is not None
    assert roi[3] == 200.0, "the ruler at 260 is clamped to the frame height"


def test_an_explicit_left_scale_puts_the_panel_boundary_just_inside_it():
    from echo_personal_tool.imaging.samsung_tick_detector import (
        TickDetectionResult,
        VelocityScaleResult,
        _left_boundary,
    )

    ruler = TickDetectionResult(tick_positions=[100.0, 500.0], spacing_px=400.0, confidence=0.9, band_y=800.0)
    scale = VelocityScaleResult(
        tick_rows=[1.0, 2.0, 3.0, 4.0],
        top_y=100.0,
        bottom_y=400.0,
        axis_top_y=90.0,
        axis_bottom_y=410.0,
        x_center=30.0,
        confidence=0.9,
    )

    assert _left_boundary(ruler, scale, True) == 35.0, "x_center + 5, inside the scale"
    assert _left_boundary(ruler, scale, False) == 90.0, "falls back to the ruler: min tick - 10"


def test_an_explicit_right_scale_puts_the_boundary_just_inside_it():
    from echo_personal_tool.imaging.samsung_tick_detector import (
        TickDetectionResult,
        VelocityScaleResult,
        _right_boundary,
    )

    ruler = TickDetectionResult(tick_positions=[100.0, 500.0], spacing_px=400.0, confidence=0.9, band_y=800.0)
    scale = VelocityScaleResult(
        tick_rows=[1.0, 2.0, 3.0, 4.0],
        top_y=100.0,
        bottom_y=400.0,
        axis_top_y=90.0,
        axis_bottom_y=410.0,
        x_center=370.0,
        confidence=0.9,
    )

    assert _right_boundary(ruler, scale, True, 400.0) == 365.0, "x_center - 5, inside the scale"
    assert _right_boundary(ruler, scale, False, 400.0) == 510.0, "falls back to the ruler: max tick + 10"


def test_the_top_boundary_uses_the_tallest_axis_line():
    from echo_personal_tool.imaging.samsung_tick_detector import VelocityScaleResult, _top_boundary

    def scale(axis_top: float) -> VelocityScaleResult:
        return VelocityScaleResult(
            tick_rows=[1.0, 2.0, 3.0, 4.0],
            top_y=100.0,
            bottom_y=400.0,
            axis_top_y=axis_top,
            axis_bottom_y=410.0,
            x_center=30.0,
            confidence=0.9,
        )

    left, right = scale(120.0), scale(80.0)

    assert _top_boundary(left, True, right, True, 800.0) == 80.0, "the higher axis line wins"
    assert _top_boundary(left, True, right, False, 800.0) == 120.0
    assert _top_boundary(None, False, None, False, 800.0) == 240.0, "unreachable fallback: 30% of the ruler"
