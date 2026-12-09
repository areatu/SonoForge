"""The measurement layer the export workers burn into DICOM/MP4 frames.

The layer is what the physician already sees on the monitor: the caliper lines
with their labels, the contour traces and the results-overlay rows.  These tests
pin the properties the export depends on — a frame with nothing to draw is
untouched, the layer really lands on the pixels, and the layer of *frame N* is
the layer of frame N (a caliper on frame 3 must not paint frame 4).
"""

from __future__ import annotations

import numpy as np

from echo_personal_tool.application.controller.burn_in import (
    STROKE_COLOR,
    TEXT_PLATE_COLOR,
    BurnInSource,
    burn_in,
    frame_to_rgb,
    group_by_frame,
    group_contours_by_frame,
    recolor,
    source_for,
)
from echo_personal_tool.domain.models.contour import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement


def _grey(height: int = 120, width: int = 200, value: int = 120) -> np.ndarray:
    return np.full((height, width), value, dtype=np.uint8)


def _caliper(frame_index: int = 0) -> LinearMeasurement:
    return LinearMeasurement(
        "GB-L",
        190.0,
        45.0,
        frame_index=frame_index,
        start=(10.0, 60.0),
        end=(190.0, 60.0),
    )


def _contour(frame_index: int = 0) -> Contour:
    return Contour(
        "ED",
        "A4C",
        "LV",
        points=[(60.0, 20.0), (120.0, 30.0), (100.0, 90.0)],
        frame_index=frame_index,
        sop_instance_uid="sop-1",
    )


# ── nothing to draw ────────────────────────────────────────────────


def test_a_frame_without_a_layer_is_returned_as_the_same_object() -> None:
    """No caliper, no contour, no row: an export of such a clip is a plain copy."""
    frame = _grey()
    assert burn_in(frame) is frame


def test_a_source_without_anything_is_empty() -> None:
    assert BurnInSource().empty is True
    assert source_for(measurements=()).empty is True


def test_a_source_with_a_single_caliper_is_not_empty() -> None:
    source = source_for(measurements=[_caliper()])
    assert source.empty is False
    assert source.has_frame(0) is True
    assert source.has_frame(1) is False


# ── the layer lands on the pixels ──────────────────────────────────


def test_a_caliper_paints_its_line_onto_the_frame() -> None:
    out = burn_in(_grey(), measurements=[_caliper()])
    assert out.shape == (120, 200)
    # The stroke is drawn from (x=10, y=60) to (x=190, y=60) — the middle of
    # the line must change, and a pixel well above it must stay the frame's own
    # grey.
    assert tuple(int(channel) for channel in _pixel(out, 100, 60)) != (120, 120, 120)
    assert _pixel(out, 100, 30).tolist() == [120, 120, 120]


def test_the_caliper_stroke_is_the_cyan_of_the_viewer() -> None:
    out = burn_in(_grey(), measurements=[_caliper()], color=True)
    pixel = _pixel(out, 100, 60)
    assert np.abs(pixel.astype(int) - np.array(STROKE_COLOR[:3])).max() <= 8


def test_a_contour_paints_its_trace() -> None:
    out = burn_in(_grey(), contours=[_contour()])
    changed = np.argwhere(out != out[0, 0])
    assert len(changed) > 0


def test_overlay_rows_paint_a_plate_in_the_lower_left_corner() -> None:
    out = burn_in(_grey(), overlay_lines=["ФВ ЛЖ: 60.0 %"], color=True)
    assert out.shape[:2] == (120, 200)
    corner = _pixel(out, out.shape[1] - 5, 5)
    assert corner.tolist() == [120, 120, 120]  # the right edge stays clear
    bottom_left = _colour(out)[out.shape[0] - 20 :, :80]
    # The plate is dark; a readable row means many dark pixels there.
    assert (bottom_left.reshape(-1, 3).max(axis=1) < 60).sum() > 50
    plate = np.array(TEXT_PLATE_COLOR)
    assert np.abs(bottom_left.reshape(-1, 3).astype(int) - plate).min() < 40


def test_a_grey_source_keeps_one_channel_and_gains_contrast() -> None:
    """A MONOCHROME2 DICOM cannot hold the cyan layer; the luminance stays legible."""
    out = burn_in(_grey(), measurements=[_caliper()])
    assert out.ndim == 2
    assert int(out[60, 100]) != 120  # the stroke reads differently from the frame
    assert int(out[60, 100]) > 140  # ...and it is *brighter*, not darker


def test_a_colour_destination_keeps_the_cyan_layer() -> None:
    """MP4 can carry colour — the layer is kept as the monitor shows it."""
    out = burn_in(_grey(), measurements=[_caliper()], color=True)
    assert out.ndim == 3
    assert np.abs(_pixel(out, 100, 60).astype(int) - np.array(STROKE_COLOR[:3])).max() <= 8


def test_a_wide_dtype_frame_is_stretched_before_drawing() -> None:
    frame = np.full((120, 200), 3000, dtype=np.uint16)
    out = burn_in(frame, measurements=[_caliper()])
    assert out.dtype == np.uint8


# ── the layer is per frame ────────────────────────────────────────


def test_calipers_are_grouped_by_their_frame() -> None:
    grouped = group_by_frame([_caliper(3), _caliper(3), _caliper(7)])
    assert sorted(grouped) == [3, 7]
    assert len(grouped[3]) == 2


def test_a_legacy_caliper_without_a_frame_is_printed_on_the_first_frame() -> None:
    legacy = LinearMeasurement("GB-L", 190.0, 45.0, start=(10.0, 60.0), end=(190.0, 60.0))
    assert sorted(group_by_frame([legacy])) == [0]


def test_contours_are_grouped_by_their_frame() -> None:
    grouped = group_contours_by_frame([_contour(2), _contour(5)])
    assert sorted(grouped) == [2, 5]


def test_the_layer_of_a_frame_only_paints_that_frame() -> None:
    source = source_for(measurements=[_caliper(3)])
    frame = _grey()
    assert source.burn(frame, 4) is frame  # frame 4 has no caliper
    painted = source.burn(frame, 3)
    assert painted is not frame
    assert painted[60, 100].tolist() != [120, 120, 120]


def test_the_overlay_is_painted_on_every_frame() -> None:
    """The results block is study-wide: frame 9 of a hundred lists the same rows."""
    source = source_for(measurements=[], overlay_lines=["ФВ ЛЖ: 60.0 %"])
    out = source.burn(_grey(), 9)
    assert (out.reshape(-1, 3).astype(int).max(axis=1) < 60).sum() > 50


def test_recolor_turns_the_layer_into_rgb_and_is_idempotent() -> None:
    source = source_for(measurements=[_caliper()])
    coloured = recolor(source)
    assert coloured.color is True
    assert recolor(coloured) is coloured


def test_frame_to_rgb_matches_the_source_size() -> None:
    assert frame_to_rgb(_grey(40, 50)).shape == (40, 50)


def test_the_banner_and_the_overlay_both_fit_a_small_frame() -> None:
    """A 64-pixel postage stamp must not raise: the font is trimmed, not the frame."""
    tiny = _grey(40, 64)
    out = burn_in(tiny, overlay_lines=["ФВ ЛЖ: 60.0 % (biplane Simpson)"] * 3)
    assert out.shape[:2] == (40, 64)


def _colour(frame: np.ndarray) -> np.ndarray:
    """The frame as HxWx3, whatever depth it has (grey is replicated)."""
    return frame if frame.ndim == 3 else np.repeat(frame[..., None], 3, axis=2)


def _pixel(frame: np.ndarray, column: int, row: int) -> np.ndarray:
    """One RGB value at image coordinates (x=column, y=row)."""
    return _colour(frame)[row, column]
