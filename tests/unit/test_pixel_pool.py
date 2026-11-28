"""Unit tests for the viewer pixel pool seam.

``PixelPool`` owns the viewer's on-screen pixels (grayscale frame, colour
source), the sticky colour-clip memory, the per-instance display-mode key
and the edge-map cache; ``fast_grayscale`` is the playback conversion.
The viewer widget keeps only render sequencing, so these tests pin the
pool's decisions and cache identities directly.
"""

from __future__ import annotations

import numpy as np
import pytest

from echo_personal_tool.presentation.viewer.pixel_pool import (
    _COLOR_INSTANCE_MEMORY,
    PixelPool,
    fast_grayscale,
)


@pytest.fixture()
def pool() -> PixelPool:
    return PixelPool()


# ── display mode resolution ──────────────────────────────────────────


def test_resolve_display_mode_gray_frame(pool: PixelPool) -> None:
    color, wl = pool.resolve_display_mode(np.zeros((8, 8), dtype=np.uint8))
    assert color is False
    assert wl is True


def test_resolve_display_mode_packed_gray_stays_gray(pool: PixelPool) -> None:
    """Equal channels are «no colour»: a packed B-mode frame keeps window/level."""
    frame = np.full((8, 8, 3), 120, dtype=np.uint8)
    assert pool.resolve_display_mode(frame) == (False, True)


def test_resolve_display_mode_color_frame_disables_window_level(pool: PixelPool) -> None:
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    frame[:, :, 0] = 200
    color, wl = pool.resolve_display_mode(frame)
    assert color is True
    assert wl is False


# ── sticky colour memory ─────────────────────────────────────────────


def test_colour_confirms_only_color_frames(pool: PixelPool) -> None:
    gray = np.zeros((8, 8), dtype=np.uint8)
    assert pool.frame_confirms_color("clip", gray) is False
    color = np.zeros((8, 8, 3), dtype=np.uint8)
    color[:, :, 0] = 200
    assert pool.frame_confirms_color("clip", color) is True


def test_colour_is_sticky_per_instance(pool: PixelPool) -> None:
    color = np.zeros((8, 8, 3), dtype=np.uint8)
    color[:, :, 0] = 200
    assert pool.frame_confirms_color("clip", color) is True
    # A later frame of the same clip without a jet stays colour.
    dim = np.zeros((8, 8, 3), dtype=np.uint8)
    assert pool.frame_confirms_color("clip", dim) is True
    # Another clip still re-detects.
    assert pool.frame_confirms_color("other", dim) is False


def test_colour_memory_is_bounded(pool: PixelPool) -> None:
    color = np.zeros((8, 8, 3), dtype=np.uint8)
    color[:, :, 0] = 200
    for index in range(_COLOR_INSTANCE_MEMORY + 8):
        assert pool.frame_confirms_color(f"clip-{index}", color) is True
    assert len(pool._color_instances) <= _COLOR_INSTANCE_MEMORY  # noqa: SLF001


# ── edge map cache ───────────────────────────────────────────────────


def test_edge_map_without_frame_is_none(pool: PixelPool) -> None:
    assert pool.edge_map(None, None, False) is None


def test_edge_map_caches_by_frame_identity_and_levels(pool: PixelPool) -> None:
    frame = np.zeros((32, 32), dtype=np.uint8)
    first = pool.edge_map(frame, None, False)
    assert first is not None
    assert pool.edge_map(frame, None, False) is first
    # New levels rebuild.
    rebuilt = pool.edge_map(frame, (40.0, 200.0), False)
    assert rebuilt is not None and rebuilt is not first
    # A colour frame with the same levels rebuilds too.
    assert pool.edge_map(frame, (40.0, 200.0), True) is not rebuilt


def test_edge_map_new_frame_rebuilds(pool: PixelPool) -> None:
    first_frame = np.zeros((32, 32), dtype=np.uint8)
    second_frame = np.full((32, 32), 90, dtype=np.uint8)
    first = pool.edge_map(first_frame, None, False)
    second = pool.edge_map(second_frame, None, False)
    assert first is not None and second is not None
    assert first is not second


def test_invalidate_edge_map_forces_rebuild(pool: PixelPool) -> None:
    frame = np.zeros((32, 32), dtype=np.uint8)
    first = pool.edge_map(frame, None, False)
    pool.invalidate_edge_map()
    second = pool.edge_map(frame, None, False)
    assert first is not None and second is not None
    assert first is not second


# ── playback grayscale conversion ────────────────────────────────────


def test_fast_grayscale_passes_2d_through_identity() -> None:
    frame = np.zeros((8, 8), dtype=np.uint8)
    assert fast_grayscale(frame, "bgr") is frame


def test_fast_grayscale_honours_channel_order() -> None:
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    frame[:, :, 0] = 200  # red in RGB order, blue in BGR order
    as_rgb = fast_grayscale(frame, "rgb")
    as_bgr = fast_grayscale(frame, "bgr")
    assert as_rgb.shape == (8, 8)
    assert as_rgb.dtype == np.uint8
    assert as_rgb.mean() > as_bgr.mean()
    # The result is writable (OpenCV contract relied on by playback).
    as_rgb[0, 0] = 5


def test_fast_grayscale_single_channel_3d_takes_first_plane() -> None:
    frame = np.full((8, 8, 1), 77, dtype=np.uint8)
    out = fast_grayscale(frame, "bgr")
    assert out.shape == (8, 8)
    assert int(out.mean()) == 77
