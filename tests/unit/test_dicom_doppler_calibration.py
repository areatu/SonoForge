"""DICOM Doppler calibration from ultrasound region tags."""

from __future__ import annotations

import os
from pathlib import Path

import pydicom
from pydicom.dataset import Dataset

from echo_personal_tool.domain.models.doppler_roi import DopplerKind
from echo_personal_tool.infrastructure.dicom_doppler_calibration import (
    _generic_region_candidate,
    try_parse_from_dataset,
)


def _doppler_region(
    *,
    dtype: int = 2,
    delta_x: float = 0.024,
    delta_y: float = 0.5,
    units_x: int = 3,
    units_y: int = 6,
    width: int = 1000,
    height: int = 400,
) -> Dataset:
    region = Dataset()
    region.RegionSpatialFormat = 1
    region.RegionDataType = dtype
    region.RegionLocationMinX0 = 0
    region.RegionLocationMinY0 = 50
    region.RegionLocationMaxX1 = width
    region.RegionLocationMaxY1 = 50 + height
    region.PhysicalDeltaX = delta_x
    region.PhysicalDeltaY = delta_y
    region.PhysicalUnitsXDirection = units_x
    region.PhysicalUnitsYDirection = units_y
    region.ReferencePixelPhysicalValueX = 0
    region.ReferencePixelPhysicalValueY = 0
    return region


def test_parse_spectral_dtype_3_pw_time_only_when_velocity_units_missing() -> None:
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _doppler_region(dtype=3, units_y=3, delta_y=0.024),
    ]
    state = try_parse_from_dataset(ds)
    assert state is not None
    assert state.from_dicom_tags
    assert state.has_time_scale_from_dicom()
    assert state.time_span_ms is not None
    assert abs(state.time_span_ms - 1000.0 * 0.024 * 1000.0) < 0.1
    assert state.velocity_span_cm_s == 200.0


def test_parse_prefers_pw_over_tissue_region() -> None:
    tissue = _doppler_region(dtype=0x11, units_y=3, delta_y=0.068)
    spectral = _doppler_region(dtype=3, delta_x=0.03, units_y=3, delta_y=0.03)
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [tissue, spectral]
    state = try_parse_from_dataset(ds)
    assert state is not None
    assert state.has_time_scale_from_dicom()
    assert abs(state.time_span_ms - 1000.0 * 0.03 * 1000.0) < 0.1


def test_color_flow_region_not_treated_as_spectral() -> None:
    """Color Flow (dtype=2) should not be used for spectral Doppler calibration."""
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _doppler_region(dtype=2, units_y=3, delta_y=0.024),
    ]
    state = try_parse_from_dataset(ds)
    assert state is None


def test_parse_velocity_only_no_time() -> None:
    """Velocity-only DICOM (PhysicalDeltaY in cm/s, no valid PhysicalDeltaX)."""
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _doppler_region(dtype=3, delta_x=0.0, units_x=3, delta_y=0.5, units_y=6),
    ]
    state = try_parse_from_dataset(ds)
    assert state is not None
    assert state.from_dicom_tags
    assert state.velocity_from_dicom_tags
    assert state.has_velocity_scale_from_dicom()
    # time_span_ms may be None or 0 since delta_x=0
    assert state.velocity_span_cm_s > 0


def test_parse_velocity_and_time() -> None:
    """Both velocity and time DICOM tags present."""
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _doppler_region(dtype=3, delta_x=0.024, units_x=3, delta_y=0.5, units_y=6),
    ]
    state = try_parse_from_dataset(ds)
    assert state is not None
    assert state.has_time_scale_from_dicom()
    assert state.has_velocity_scale_from_dicom()
    assert state.velocity_span_cm_s > 0
    assert state.time_span_ms > 0


def test_parse_velocity_only_vendor_mis_tag() -> None:
    """Vendor mis-tagged velocity units (units_y=7 treated as cm/s)."""
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _doppler_region(dtype=3, delta_x=0.0, units_x=3, delta_y=0.3, units_y=7),
    ]
    state = try_parse_from_dataset(ds)
    assert state is not None
    assert state.velocity_from_dicom_tags
    assert state.has_velocity_scale_from_dicom()


def _samsung_like_region(
    *,
    dtype: int = 3,
    units_x: int = 3,
    units_y: int = 6,
    width: int = 1000,
    height: int = 400,
    ref_pixel_y0: float | None = None,
) -> Dataset:
    """Build a Samsung-like region: has bounds + units + optional ReferencePixelY0, but NO deltas."""
    region = Dataset()
    region.RegionSpatialFormat = 3
    region.RegionDataType = dtype
    region.RegionLocationMinX0 = 0
    region.RegionLocationMinY0 = 50
    region.RegionLocationMaxX1 = width
    region.RegionLocationMaxY1 = 50 + height
    region.PhysicalUnitsXDirection = units_x
    region.PhysicalUnitsYDirection = units_y
    if ref_pixel_y0 is not None:
        region.ReferencePixelY0 = ref_pixel_y0
    return region


def test_samsung_partial_region_returns_candidate() -> None:
    """Samsung RS85-like: has bounds + units but NO PhysicalDeltaX/Y → partial ROI+baseline."""
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _samsung_like_region(dtype=3),
    ]
    state = try_parse_from_dataset(ds)
    assert state is not None, "Partial region (bounds only) should produce a candidate"
    assert state.from_dicom_tags is True
    assert state.roi.width > 0
    assert state.roi.height > 0
    assert not state.velocity_from_dicom_tags


def test_samsung_baseline_from_reference_pixel_y0() -> None:
    """Samsung ReferencePixelY0 is region-relative → baseline = MinY0 + RefY0."""
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _samsung_like_region(dtype=3, ref_pixel_y0=180.0),
    ]
    state = try_parse_from_dataset(ds)
    assert state is not None
    assert state.baseline_y_px == 50.0 + 180.0


def test_tag_baseline_at_roi_top_edge_is_rejected() -> None:
    """ReferencePixelY0=0 puts baseline at ROI top edge → unreliable, ignored."""
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _samsung_like_region(dtype=3, ref_pixel_y0=0.0),
    ]
    state = try_parse_from_dataset(ds)
    assert state is not None
    # Without a frame, fallback is ROI center (50 + 400/2).
    assert state.baseline_y_px == 50.0 + 200.0


def test_tag_baseline_at_roi_bottom_edge_is_rejected() -> None:
    """ReferencePixelY0 landing at ROI bottom edge → unreliable, ignored."""
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _samsung_like_region(dtype=3, ref_pixel_y0=400.0),
    ]
    state = try_parse_from_dataset(ds)
    assert state is not None
    assert state.baseline_y_px == 50.0 + 200.0


def test_samsung_partial_with_units_but_no_deltas_no_time_velocity() -> None:
    """No deltas → time_span_ms=0 (not 1000), velocity uses default."""
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _samsung_like_region(dtype=3, units_x=3, units_y=6),
    ]
    state = try_parse_from_dataset(ds)
    assert state is not None
    assert state.from_dicom_tags is True
    assert state.time_from_dicom_tags is False
    assert state.time_span_ms == 0.0
    assert state.has_time_scale_from_dicom() is False
    assert state.roi.width > 0
    assert state.roi.height > 0


def test_full_dicom_has_time_from_dicom_tags() -> None:
    """When deltas are present, time_from_dicom_tags should be True."""
    ds = Dataset()
    ds.SequenceOfUltrasoundRegions = [
        _doppler_region(dtype=3, delta_x=0.024, units_x=3, delta_y=0.5, units_y=6),
    ]
    state = try_parse_from_dataset(ds)
    assert state is not None
    assert state.time_from_dicom_tags is True
    assert state.velocity_from_dicom_tags is True
    assert state.has_time_scale_from_dicom() is True
    assert state.has_velocity_scale_from_dicom() is True


def test_parse_user_download_dicom_when_available() -> None:
    root = Path(os.environ.get("ECHO_TEST_DICOM_DIR", ""))
    if not root.exists():
        return
    doppler_files = []
    for path in root.rglob("*.dcm"):
        ds = pydicom.dcmread(path, stop_before_pixels=True, force=True)
        for region in ds.get("SequenceOfUltrasoundRegions") or []:
            dt = int(region.get("RegionDataType", 0) or 0)
            sf = int(region.get("RegionSpatialFormat", 0) or 0)
            # Spectral Doppler: SpatialFormat=3 or DataType in PW/CW/TDI
            if sf == 3 or dt in (3, 4, 0x10, 0x11):
                doppler_files.append(path)
                break
    if not doppler_files:
        return
    state = try_parse_from_dataset(pydicom.dcmread(doppler_files[0], force=True))
    assert state is not None
    assert state.has_time_scale_from_dicom() or state.has_velocity_scale_from_dicom()


# ── vendor profile priority and frame-based fallback validation ──────────────

import numpy as np  # noqa: E402


def _ge_vivid_dataset() -> Dataset:
    """A GE Vivid E95 dataset the vendor profile can answer (real tag layout)."""
    ds = Dataset()
    ds.Manufacturer = "GE Vingmed Ultrasound"
    ds.ManufacturerModelName = "Vivid E95"
    ds.Rows = 708
    ds.Columns = 1180
    region = Dataset()
    region.RegionSpatialFormat = 3
    region.RegionDataType = 3
    region.RegionLocationMinX0 = 20
    region.RegionLocationMinY0 = 212
    region.RegionLocationMaxX1 = 580
    region.RegionLocationMaxY1 = 671
    region.ReferencePixelY0 = 90
    region.ReferencePixelPhysicalValueY = 0.0
    region.PhysicalDeltaX = 0.005
    region.PhysicalUnitsXDirection = 4
    region.PhysicalDeltaY = 0.376316
    region.PhysicalUnitsYDirection = 7
    ds.SequenceOfUltrasoundRegions = [region]
    return ds


def test_vendor_profile_wins_over_the_generic_region_path() -> None:
    state = try_parse_from_dataset(_ge_vivid_dataset())

    assert state is not None
    # GE's inverted convention is the profile's job, not the generic parser's.
    assert state.velocity_sign == -1
    assert state.baseline_y_px == 302.0


def test_a_failing_vendor_profile_falls_back_to_the_generic_path(monkeypatch) -> None:
    """A profile that raises must not cost us the generic DICOM result."""
    from echo_personal_tool.infrastructure import dicom_doppler_calibration as codec

    def explode(*args, **kwargs):
        raise RuntimeError("profile blew up")

    monkeypatch.setattr(codec, "try_parse_with_vendor_profile", explode)
    state = try_parse_from_dataset(_ge_vivid_dataset())

    assert state is not None
    assert state.roi.width > 0


def _fallback_dataset(*, ref_pixel_y0: float = 180.0) -> Dataset:
    """Samsung-like SF=1 region with B-mode-ish bounds and no physical deltas."""
    region = Dataset()
    region.RegionSpatialFormat = 1
    region.RegionDataType = 2
    region.RegionLocationMinX0 = 0
    region.RegionLocationMinY0 = 50
    region.RegionLocationMaxX1 = 200
    region.RegionLocationMaxY1 = 450
    region.PhysicalUnitsXDirection = 3
    region.PhysicalUnitsYDirection = 6
    region.ReferencePixelY0 = ref_pixel_y0
    ds = Dataset()
    ds.Rows = 500
    ds.Columns = 220
    ds.SequenceOfUltrasoundRegions = [region]
    return ds


def _spectrogram_frame() -> np.ndarray:
    """A dark spectral band under light velocity grid lines: looks like Doppler."""
    frame = np.full((500, 220), 30, dtype=np.uint8)
    frame[300:320, 10:190] = 230  # horizontal grid lines in the ROI
    frame[340:420, 10:190] = 235  # a second line, band between stays dark
    return frame


def _fallback_candidate(frame):
    dataset = _fallback_dataset()
    region = dataset.SequenceOfUltrasoundRegions[0]
    return _generic_region_candidate(dataset, region, frame, DopplerKind.SPECTRAL)


def test_a_frame_with_no_grid_lines_is_rejected() -> None:
    """Dark enough to be Doppler, but with no velocity ruler: still refused.

    The frame is deliberately dark in the spectral band, so the brightness check
    would accept it - the grid check is the only thing standing in the way.
    """
    frame = np.full((500, 220), 240, dtype=np.uint8)  # bright tissue on top
    frame[350:450, 10:190] = 20  # a dark, Doppler-like band below it

    assert _fallback_candidate(frame) is None
    # Without a frame at all the same region is accepted, so the rejection above
    # really comes from the frame checks and not from the region being unusable.
    assert _fallback_candidate(None) is not None


def test_a_bright_fallback_roi_is_rejected_as_b_mode() -> None:
    # Grid lines present, but the whole frame is bright tissue rather than a dark
    # spectral band above the ruler (the check compares the band against the top).
    frame = np.full((500, 220), 245, dtype=np.uint8)
    frame[300:320, 10:190] = 250
    frame[340:420, 10:190] = 250

    assert _fallback_candidate(frame) is None


def test_a_dark_spectral_band_with_grid_lines_passes_the_frame_guard() -> None:
    """The band/ grid checks accept this frame; the region still yields no scale.

    With units but no physical deltas the candidate carries neither a time nor a
    velocity scale, so it is not returned - the guard's effect is that the region
    is not *rejected* before the scale is even computed.
    """
    candidate = _fallback_candidate(_spectrogram_frame())

    assert candidate is not None
    assert candidate.roi.height > 0
    assert not candidate.time_from_dicom_tags
    # ... and the public entry point therefore falls through to the tick fallback.
    assert try_parse_from_dataset(_fallback_dataset(), frame=_spectrogram_frame()) is None


def test_a_region_with_a_scale_wins_over_an_earlier_partial_one() -> None:
    """Two SF=3 regions: the first has bounds only, the second carries a time scale.

    The loop must keep the first as a fallback but still return the second,
    instead of settling for the first candidate it saw.
    """
    partial = Dataset()
    partial.RegionSpatialFormat = 3
    partial.RegionDataType = 3
    partial.RegionLocationMinX0 = 0
    partial.RegionLocationMinY0 = 50
    partial.RegionLocationMaxX1 = 300
    partial.RegionLocationMaxY1 = 250
    partial.PhysicalUnitsXDirection = 3
    partial.PhysicalUnitsYDirection = 6

    # Same width as the partial one: sorting is by priority then width, so equal
    # widths keep document order and the partial region is looked at first.
    scaled = Dataset()
    scaled.RegionSpatialFormat = 3
    scaled.RegionDataType = 3
    scaled.RegionLocationMinX0 = 0
    scaled.RegionLocationMinY0 = 300
    scaled.RegionLocationMaxX1 = 300
    scaled.RegionLocationMaxY1 = 500
    scaled.PhysicalDeltaX = 0.024
    scaled.PhysicalUnitsXDirection = 3
    scaled.PhysicalDeltaY = 0.5
    scaled.PhysicalUnitsYDirection = 6

    ds = Dataset()
    ds.Rows = 600
    ds.Columns = 620
    ds.SequenceOfUltrasoundRegions = [partial, scaled]

    state = try_parse_from_dataset(ds)

    assert state is not None
    assert state.has_time_scale_from_dicom(), "the scaled region is the answer"
    assert state.roi.y0 == 300.0, "not the partial region seen first"


def test_a_failing_samsung_tick_fallback_yields_no_calibration(monkeypatch) -> None:
    """The tick fallback is the last resort; if it raises, the answer is None."""
    from echo_personal_tool.infrastructure import dicom_doppler_calibration as codec

    def explode(*args, **kwargs):
        raise RuntimeError("tick detector blew up")

    monkeypatch.setattr(codec, "try_parse_samsung_tick_calibration", explode)
    # No region produces a candidate: bounds are missing, so the loop is empty.
    region = Dataset()
    region.RegionSpatialFormat = 1
    region.RegionDataType = 2
    ds = Dataset()
    ds.Rows = 500
    ds.SequenceOfUltrasoundRegions = [region]

    assert try_parse_from_dataset(ds, frame=np.zeros((500, 220), dtype=np.uint8)) is None
