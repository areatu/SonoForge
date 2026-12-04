"""Rendering a decoded frame into the view (extracted from ViewerWidget).

The slow path (:func:`show_frame`) runs on frame change: it re-resolves the
color/grayscale display mode per *instance* (per file, not per frame — the
pool keys by instance UID so a series keeps its mode), applies the PHI mask
and optional despeckle, picks levels (W/L when enabled, else data min/max),
lays out the panel geometry and refreshes everything that depends on the
frame identity (edge-map cache, M-mode column, debug overlay, zoom mode).
After a burst of fast-path frames, :func:`refresh_after_scroll` restores the
view range, levels and panel layout without reprocessing the pixels.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

from echo_personal_tool.domain.services.mmode_extractor import extract_mmode_column
from echo_personal_tool.imaging.display import to_display_rgb, to_grayscale_array
from echo_personal_tool.presentation.viewer.pixel_pool import fast_grayscale


def show_frame(v: Any, pixels: np.ndarray) -> None:
    """Render a 2D grayscale (H, W) or color BGR (H, W, 3) array."""
    v._vessel_sensitivity.hide()
    frame = np.asarray(pixels)
    frame = v._phi_filter.apply(frame, v._phi_mask_source_path())
    media_format = (
        v._current_state.instance.media_format
        if v._current_state is not None and v._current_state.instance is not None
        else None
    )
    # Cache display mode per INSTANCE (file), not per frame.
    instance_uid = None
    if v._current_state is not None and v._current_state.instance is not None:
        instance_uid = v._current_state.instance.sop_instance_uid
    instance_key = instance_uid or id(frame)
    if v._pixel_pool.frame_confirms_color(instance_key, frame):
        v._is_color_frame, v._window_level_enabled = True, False
        v._pixel_pool.display_mode_key = instance_key
    elif v._pixel_pool.display_mode_key != instance_key:
        v._is_color_frame, v._window_level_enabled = v._pixel_pool.resolve_display_mode(frame)
        v._pixel_pool.display_mode_key = instance_key
        # Invalidate cached levels when switching to a new file/instance
        v.display.invalidate_cached_levels()
    channel_order = "rgb" if media_format == "dicom" else "bgr"
    v._current_frame = to_grayscale_array(frame)
    if v._despeckle_enabled:
        from echo_personal_tool.imaging.display import despeckle_frame

        v._current_frame = despeckle_frame(v._current_frame)

    if v._color_display_active:
        v._color_source_rgb = to_display_rgb(frame, channel_order=channel_order)
        v._image_item.setImage(v._color_source_rgb, autoLevels=False)
        if v._window_level_enabled:
            v.display.update_levels()
        else:
            v._image_item.setLevels((0, 255))
    else:
        v._color_source_rgb = None
        gray = v._current_frame
        v._image_item.setImage(gray, autoLevels=False)
        if v._window_level_enabled:
            v.display.update_levels()
        else:
            vmin = float(gray.min()) if gray.size else 0.0
            vmax = float(gray.max()) if gray.size else 255.0
            if vmin == vmax:
                vmax = vmin + 1.0
            v._image_item.setLevels((vmin, vmax))
        new_path = (
            Path(v._current_state.instance.path)
            if v._current_state and v._current_state.instance and v._current_state.instance.path
            else None
        )
        v.display.set_current_path(new_path)
    v.display.set_enabled(v._window_level_enabled)
    if v._current_frame is not None:
        height, width = v._current_frame.shape[:2]
        v._view.setRange(xRange=(0, width), yRange=(0, height), padding=0)
        v._refresh_frame_panel_layout()
        v.doppler.configure_axis_for_frame()
        v._invalidate_edge_map_cache()
        if v.mmode.line_item is not None and v.mmode.line_item.is_complete:
            start, end = v.mmode.line_item.get_endpoints()
            # Convert view coords (invertY=True) to image coords (Y=0 at top)
            h = v._current_frame.shape[0]
            start_img = (start[0], h - start[1])
            end_img = (end[0], h - end[1])
            col = extract_mmode_column(v._current_frame, start_img, end_img, num_samples=256)
            frame_idx = v._current_state.current_frame_index if v._current_state else 0
            v.mmode_column_ready.emit(col, frame_idx)
    v._update_debug_overlay()
    v.zoom.apply_mode()


def show_frame_fast(v: Any, pixels: np.ndarray) -> None:
    """Fast render for playback: skip layout/doppler/panel detection."""
    frame = np.asarray(pixels)
    frame = v._phi_filter.apply(frame, v._phi_mask_source_path())
    media_format = (
        v._current_state.instance.media_format
        if v._current_state is not None and v._current_state.instance is not None
        else None
    )
    # Cache display mode per INSTANCE (file), not per frame.
    # Using id(frame) caused re-detection every frame → color/grayscale flickering.
    instance_uid = None
    if v._current_state is not None and v._current_state.instance is not None:
        instance_uid = v._current_state.instance.sop_instance_uid
    instance_key = instance_uid or id(frame)
    if v._pixel_pool.frame_confirms_color(instance_key, frame):
        v._is_color_frame, v._window_level_enabled = True, False
        v._pixel_pool.display_mode_key = instance_key
    elif v._pixel_pool.display_mode_key != instance_key:
        v._is_color_frame, v._window_level_enabled = v._pixel_pool.resolve_display_mode(frame)
        v._pixel_pool.display_mode_key = instance_key
        # Invalidate cached levels when switching to a new file
        v.display.invalidate_cached_levels()
    channel_order = "rgb" if media_format == "dicom" else "bgr"

    # The levels cache belongs to the display owner: stamping it per frame
    # made the W/L cache permanently fresh or stale (two key orders disagreed).
    # No cache keyed on the frame's memory address either: decoded/PHI-masked
    # frames are temporaries, so recycled addresses false-hit.
    if v._color_display_active:
        v._color_source_rgb = to_display_rgb(frame, channel_order=channel_order)
        v._current_frame = to_grayscale_array(frame)
        v._image_item.setImage(v._color_source_rgb, autoLevels=False)
        if v._window_level_enabled:
            v.display.update_levels()
        else:
            v._image_item.setLevels((0, 255))
    else:
        v._color_source_rgb = None
        v._current_frame = fast_grayscale(frame, channel_order)
        if v._despeckle_enabled:
            from echo_personal_tool.imaging.display import despeckle_frame

            v._current_frame = despeckle_frame(v._current_frame)
        if v._window_level_enabled:
            # W/L path: the display owner will call setImage with the LUT result.
            # Skip redundant 1st setImage to avoid double GPU texture upload.
            v.display.update_levels()
        else:
            v._image_item.setImage(v._current_frame, autoLevels=False)
            vmin = float(v._current_frame.min()) if v._current_frame.size else 0.0
            vmax = float(v._current_frame.max()) if v._current_frame.size else 255.0
            if vmin == vmax:
                vmax = vmin + 1.0
            v._image_item.setLevels((vmin, vmax))
    v.display.sync_external_enabled()
    if v._current_frame is not None and v.mmode.line_item is not None and v.mmode.line_item.is_complete:
        start, end = v.mmode.line_item.get_endpoints()
        # Convert view coords (invertY=True) to image coords (Y=0 at top)
        h = v._current_frame.shape[0]
        start_img = (start[0], h - start[1])
        end_img = (end[0], h - end[1])
        col = extract_mmode_column(v._current_frame, start_img, end_img, num_samples=256)
        frame_idx = v._current_state.current_frame_index if v._current_state else 0
        v.mmode_column_ready.emit(col, frame_idx)


def refresh_after_scroll(v: Any) -> None:
    """Restore layout/overlays after a fast scroll without reprocessing pixels.

    A zoomed-in view (custom factor or 100 %/200 %) keeps its range; otherwise
    the whole frame is fitted again.  Levels, panel layout, the Doppler axis
    and the edge-map cache follow the frame that is now on screen.
    """
    if v._current_frame is None:
        return
    height, width = v._current_frame.shape[:2]
    if not v.zoom.preserve_range:
        v._view.setRange(xRange=(0, width), yRange=(0, height), padding=0)
    if v._window_level_enabled:
        v.display.update_levels()
    v._refresh_frame_panel_layout()
    v.doppler.configure_axis_for_frame()
    v._invalidate_edge_map_cache()
