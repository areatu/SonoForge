"""Unit tests for rendering a decoded frame (seam 43).

``presentation.viewer.frame_display.show_frame`` resolves the color/grayscale
display mode per instance, applies the PHI mask and optional despeckle, picks
levels and refreshes the frame-dependent layout, caches and overlays.  The
fake viewer records every interaction; the pixel work runs on real numpy.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.presentation.viewer.frame_display import show_frame

pytestmark = pytest.mark.gui


class FakeImageItem:
    def __init__(self) -> None:
        self.images: list = []
        self.levels: list = []

    def setImage(self, image, autoLevels=False) -> None:  # noqa: N803
        self.images.append((np.asarray(image), autoLevels))

    def setLevels(self, levels) -> None:
        self.levels.append(tuple(levels))


def _viewer(frame: np.ndarray, **kw) -> SimpleNamespace:
    v = SimpleNamespace()
    v.hidden: list[int] = []
    v._vessel_sensitivity = SimpleNamespace(hide=lambda: v.hidden.append(1))
    v._phi_filter = SimpleNamespace(apply=lambda f, mask: f)
    v._phi_mask_source_path = lambda: ""
    instance = None
    if kw.get("with_instance", True):
        instance = SimpleNamespace(
            media_format=kw.get("media_format"),
            sop_instance_uid="uid-1",
            path=kw.get("path", "/tmp/frame.dcm"),
        )
    v._current_state = (
        SimpleNamespace(instance=instance, current_frame_index=kw.get("frame_index", 2))
        if kw.get("with_state", True)
        else None
    )
    pool_calls: dict = {"resolved": 0, "invalidated": 0}
    v.pool_calls = pool_calls
    v._pixel_pool = SimpleNamespace(
        frame_confirms_color=lambda key, f: bool(kw.get("confirms_color", False)),
        display_mode_key=kw.get("pool_key", "old"),
        resolve_display_mode=lambda f: (
            pool_calls.__setitem__("resolved", pool_calls["resolved"] + 1) or kw.get("resolve_result", (False, False))
        ),
    )
    display_calls: dict = {"invalidate": 0, "levels": 0, "paths": [], "enabled": [], "synced": []}
    v.display_calls = display_calls
    v.display = SimpleNamespace(
        invalidate_cached_levels=lambda: display_calls.__setitem__("invalidate", display_calls["invalidate"] + 1),
        update_levels=lambda: display_calls.__setitem__("levels", display_calls["levels"] + 1),
        set_current_path=lambda path: display_calls["paths"].append(path),
        set_enabled=lambda flag: display_calls["enabled"].append(flag),
        sync_external_enabled=lambda: display_calls["synced"].append(1),
    )
    v._is_color_frame = False
    v._window_level_enabled = bool(kw.get("window_level", False))
    v._despeckle_enabled = bool(kw.get("despeckle", False))
    v._color_display_active = bool(kw.get("color_display", False))
    v._color_source_rgb = None
    v._image_item = FakeImageItem()
    v._current_frame = None
    ranges: list = []
    v.ranges = ranges
    v._view = SimpleNamespace(setRange=lambda **kwargs: ranges.append(kwargs))
    v._refresh_frame_panel_layout = lambda: v.ranges.append("layout")
    v.doppler = SimpleNamespace(configure_axis_for_frame=lambda: v.ranges.append("axis"))
    v._invalidate_edge_map_cache = lambda: v.ranges.append("edge-cache")
    mmode_column_ready: list = []
    v.mmode_column_ready = SimpleNamespace(emit=lambda *a: mmode_column_ready.append(a))
    v.mmode_column_ready_calls = mmode_column_ready
    line_item = kw.get("mmode_line")
    v.mmode = SimpleNamespace(line_item=line_item)
    v._update_debug_overlay = lambda: v.ranges.append("debug")
    v.zoom = SimpleNamespace(apply_mode=lambda: v.ranges.append("zoom"))
    return v


def test_a_gray_frame_gets_data_min_max_levels() -> None:
    frame = np.zeros((8, 10), dtype=np.uint8)
    frame[2, 3] = 200
    v = _viewer(frame)
    show_frame(v, frame)
    # data-driven levels: vmin=0, vmax=200
    assert v._image_item.levels == [(0.0, 200.0)]
    assert v._image_item.images[0][1] is False
    assert v.display_calls["enabled"] == [False]


def test_a_constant_frame_gets_a_guarded_max() -> None:
    frame = np.full((6, 6), 7, dtype=np.uint8)
    v = _viewer(frame)
    show_frame(v, frame)
    assert v._image_item.levels == [(7, 8)]  # vmin == vmax → vmax bumped


def test_window_level_enables_the_display_owner() -> None:
    frame = np.zeros((4, 4), dtype=np.uint8)
    v = _viewer(frame, window_level=True, resolve_result=(False, True), pool_key="same")
    show_frame(v, frame)
    assert v.display_calls["levels"] == 1
    assert v.display_calls["enabled"] == [True]


def test_the_display_mode_is_resolved_per_instance() -> None:
    frame = np.zeros((4, 4), dtype=np.uint8)
    v = _viewer(frame, pool_key="other-file")
    show_frame(v, frame)
    assert v.pool_calls["resolved"] == 1
    assert v.display_calls["invalidate"] == 1
    assert v._pixel_pool.display_mode_key == "uid-1"


def test_a_confirming_pool_skips_the_resolution() -> None:
    frame = np.zeros((4, 4), dtype=np.uint8)
    v = _viewer(frame, confirms_color=True, pool_key="other-file")
    show_frame(v, frame)
    assert v.pool_calls["resolved"] == 0
    assert v.display_calls["invalidate"] == 0
    assert v._is_color_frame is True and v._window_level_enabled is False


def test_the_color_display_passes_rgb_to_the_image_item() -> None:
    frame = np.zeros((4, 4, 3), dtype=np.uint8)
    v = _viewer(frame, color_display=True)
    show_frame(v, frame)
    image, auto_levels = v._image_item.images[0]
    assert image.shape == (4, 4, 3)
    assert auto_levels is False
    assert v._color_source_rgb is not None


def test_despeckle_runs_when_enabled() -> None:
    frame = np.zeros((4, 4), dtype=np.uint8)
    v = _viewer(frame, despeckle=True)
    show_frame(v, frame)
    assert v._current_frame is not None
    assert v._current_frame.shape == (4, 4)


def test_the_view_range_follows_the_frame_geometry() -> None:
    frame = np.zeros((8, 10), dtype=np.uint8)
    v = _viewer(frame)
    show_frame(v, frame)
    assert v.ranges[0] == {"xRange": (0, 10), "yRange": (0, 8), "padding": 0}
    assert "layout" in v.ranges
    assert "axis" in v.ranges
    assert "edge-cache" in v.ranges
    assert "debug" in v.ranges
    assert v.ranges[-1] == "zoom"


def test_a_complete_mmode_line_emits_the_column() -> None:
    frame = np.zeros((20, 20), dtype=np.uint8)
    line = SimpleNamespace(is_complete=True, get_endpoints=lambda: ((2.0, 3.0), (6.0, 7.0)))
    v = _viewer(frame, mmode_line=line, frame_index=5)
    show_frame(v, frame)
    ((col, frame_idx),) = v.mmode_column_ready_calls
    assert col.shape[0] == 256
    assert frame_idx == 5


def test_an_incomplete_mmode_line_emits_nothing() -> None:
    frame = np.zeros((20, 20), dtype=np.uint8)
    line = SimpleNamespace(is_complete=False, get_endpoints=lambda: ((2.0, 3.0), (6.0, 7.0)))
    v = _viewer(frame, mmode_line=line)
    show_frame(v, frame)
    assert v.mmode_column_ready_calls == []


def test_the_instance_path_reaches_the_display_owner() -> None:
    frame = np.zeros((4, 4), dtype=np.uint8)
    v = _viewer(frame, path="/tmp/a.dcm")
    show_frame(v, frame)
    assert v.display_calls["paths"] == [Path("/tmp/a.dcm")]


def test_without_state_the_path_is_none() -> None:
    frame = np.zeros((4, 4), dtype=np.uint8)
    v = _viewer(frame, with_state=False)
    show_frame(v, frame)
    assert v.display_calls["paths"] == [None]
    assert v.hidden == [1]


def test_the_fast_gray_path_uses_data_levels() -> None:
    from echo_personal_tool.presentation.viewer.frame_display import show_frame_fast

    frame = np.zeros((8, 10), dtype=np.uint8)
    frame[1, 1] = 90
    v = _viewer(frame)
    show_frame_fast(v, frame)
    assert v._image_item.images[-1][0].shape == (8, 10)
    assert v._image_item.levels[-1] == (0.0, 90.0)
    assert v.display_calls["levels"] == 0  # not the W/L owner path


def test_the_fast_window_level_path_skips_the_first_setimage() -> None:
    from echo_personal_tool.presentation.viewer.frame_display import show_frame_fast

    frame = np.zeros((8, 10), dtype=np.uint8)
    v = _viewer(frame, window_level=True, resolve_result=(False, True), pool_key="same")
    images_before = len(v._image_item.images)
    show_frame_fast(v, frame)
    assert len(v._image_item.images) == images_before  # LUT upload owned by the display
    assert v.display_calls["levels"] == 1


def test_the_fast_color_path_sets_rgb_and_gray() -> None:
    from echo_personal_tool.presentation.viewer.frame_display import show_frame_fast

    frame = np.zeros((4, 4, 3), dtype=np.uint8)
    v = _viewer(frame, color_display=True)
    show_frame_fast(v, frame)
    assert v._color_source_rgb.shape == (4, 4, 3)
    assert v._current_frame is not None
    assert v._image_item.levels == [(0, 255)]


def test_the_fast_path_syncs_the_external_wl_toggle() -> None:
    from echo_personal_tool.presentation.viewer.frame_display import show_frame_fast

    frame = np.zeros((4, 4), dtype=np.uint8)
    v = _viewer(frame)
    show_frame_fast(v, frame)
    assert v.display_calls["synced"] == [1]


def test_the_fast_path_emits_the_mmode_column() -> None:
    from echo_personal_tool.presentation.viewer.frame_display import show_frame_fast

    frame = np.zeros((20, 20), dtype=np.uint8)
    line = SimpleNamespace(is_complete=True, get_endpoints=lambda: ((1.0, 2.0), (5.0, 6.0)))
    v = _viewer(frame, mmode_line=line, frame_index=7)
    show_frame_fast(v, frame)
    ((col, frame_idx),) = v.mmode_column_ready_calls
    assert col.shape[0] == 256
    assert frame_idx == 7


def test_the_fast_path_invalidates_levels_on_instance_change() -> None:
    from echo_personal_tool.presentation.viewer.frame_display import show_frame_fast

    frame = np.zeros((4, 4), dtype=np.uint8)
    v = _viewer(frame, pool_key="other-file")
    show_frame_fast(v, frame)
    assert v.pool_calls["resolved"] == 1
    assert v.display_calls["invalidate"] == 1
    assert v._pixel_pool.display_mode_key == "uid-1"


def _scroll_viewer(*, frame, preserve_range=False, window_level=False) -> SimpleNamespace:
    calls: list = []
    return SimpleNamespace(
        calls=calls,
        _current_frame=frame,
        _window_level_enabled=window_level,
        zoom=SimpleNamespace(preserve_range=preserve_range),
        _view=SimpleNamespace(setRange=lambda **kwargs: calls.append(("range", kwargs))),
        display=SimpleNamespace(update_levels=lambda: calls.append("levels")),
        _refresh_frame_panel_layout=lambda: calls.append("layout"),
        doppler=SimpleNamespace(configure_axis_for_frame=lambda: calls.append("axis")),
        _invalidate_edge_map_cache=lambda: calls.append("edge-cache"),
    )


def test_refresh_after_scroll_fits_the_frame_and_restores_its_dependents() -> None:
    from echo_personal_tool.presentation.viewer.frame_display import refresh_after_scroll

    v = _scroll_viewer(frame=np.zeros((6, 9), dtype=np.uint8), window_level=True)
    refresh_after_scroll(v)
    assert v.calls == [
        ("range", {"xRange": (0, 9), "yRange": (0, 6), "padding": 0}),
        "levels",
        "layout",
        "axis",
        "edge-cache",
    ]


def test_refresh_after_scroll_keeps_a_zoomed_range() -> None:
    from echo_personal_tool.presentation.viewer.frame_display import refresh_after_scroll

    v = _scroll_viewer(frame=np.zeros((6, 9, 3), dtype=np.uint8), preserve_range=True)
    refresh_after_scroll(v)
    assert v.calls == ["layout", "axis", "edge-cache"]


def test_refresh_after_scroll_without_a_frame_does_nothing() -> None:
    from echo_personal_tool.presentation.viewer.frame_display import refresh_after_scroll

    v = _scroll_viewer(frame=None, window_level=True)
    refresh_after_scroll(v)
    assert v.calls == []
