"""The frame-loaded handler (extracted from MainWindow).

Every decoded frame lands here: playback and scroll take the fast path,
an instance switch swaps atomically (closing the strain window, resetting
the manual ED/ES pins, restoring the Doppler/M-mode of the clip and
resuming the report frame), the plain path shows the frame and the
overlays, the auto-depth calibration may arm on a first frame, the
prepared-anatomy render follows the displayed frame, and the presenter
receives the pixels.  Freeze diagnostics behind ``ECHO_FREEZE_DIAG``.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np

from echo_personal_tool.application.localization import tr
from echo_personal_tool.keyboard_shortcuts import shortcut_label

logger = logging.getLogger(__name__)
_FREEZE_DIAG = os.environ.get("ECHO_FREEZE_DIAG", "0") == "1"
_diag_log = logging.getLogger("echo_freeze_diag")


def on_frame_loaded(w: Any, pixels: object) -> None:
    _ft0 = perf_counter() if _FREEZE_DIAG else 0
    instance_switch = w._click_to_frame_started_at is not None
    if instance_switch:
        elapsed_ms = (perf_counter() - w._click_to_frame_started_at) * 1000.0
        logger.info("click_to_frame_loaded duration_ms=%.2f", elapsed_ms)
        w._click_to_frame_started_at = None
    image = np.asarray(pixels)
    is_playing = w._controller.state_manager.snapshot.is_playing
    scroll_active = w._controller.is_scroll_active()
    slider_nav = w._slider_navigating
    w._slider_navigating = False
    if is_playing or scroll_active:
        w._viewer.show_frame_fast(image)
        cur_idx = w._controller.state_manager.snapshot.current_frame_index
        if w._controller.needs_manual_calibration() and cur_idx in (2, 8, 16):
            if w._controller.try_auto_depth_calibration(image):
                w._viewer.show_calibration_ok_overlay()
    elif instance_switch:
        # Atomic swap, single render: the old fast + deferred-full double
        # render moved viewRange twice per switch (measured 167-1974 px
        # jumps on cross-vendor cuts). The old frame stays until now.
        if w._pending_swap_uid is not None:
            # STE/strain state belongs to the previous clip (same reset
            # as before, just deferred from click time to swap time).
            if w._strain_window is not None:
                w._strain_window.close()
                w._strain_window = None
            w._manual_ed_frame = None
            w._manual_es_frame = None
            w._pending_swap_uid = None
        w._viewer.show_frame(image)
        w._viewer.reposition_overlays()
        # «Открыть кадры» of the report card: the clip just swapped,
        # so a saved frame can be applied to the new instance.
        w.report_coordinator.resume_pending_frame()
        w._viewer.tags_overlay.refresh()
        w._viewer._refresh_frame_overlays()
        if w._controller.needs_manual_calibration():
            w._viewer._auto_calibration_succeeded = False
            if w._controller.try_auto_depth_calibration(image):
                w._viewer.show_calibration_ok_overlay()
            elif w._viewer.start_calibration_caliper():
                w._show_status(tr("status.calibration_click", cancel_key=shortcut_label("cancel_tool")))
        elif (
            getattr(w._viewer, "is_calibration_active", False) is True
            and getattr(w._viewer, "_calibration_kind", None) == "depth"
        ):
            w._viewer._clear_calibration_caliper()
        w._restore_doppler_for_current_instance()
        w._restore_mmode_for_current_instance()
        w._sync_doppler_tool_availability()
        if w._user_preferences.auto_play and not is_playing:
            w._controller.toggle_playback()
    else:
        w._viewer.show_frame(image)
        w._viewer.reposition_overlays()
        w._viewer.tags_overlay.refresh()
        if w._controller.needs_manual_calibration():
            w._viewer._auto_calibration_succeeded = False
            if w._controller.try_auto_depth_calibration(image):
                w._viewer.show_calibration_ok_overlay()
            elif w._viewer.start_calibration_caliper():
                w._show_status(tr("status.calibration_click", cancel_key=shortcut_label("cancel_tool")))
        elif (
            getattr(w._viewer, "is_calibration_active", False) is True
            and getattr(w._viewer, "_calibration_kind", None) == "depth"
        ):
            w._viewer._clear_calibration_caliper()
        w._restore_doppler_for_current_instance()
        w._restore_mmode_for_current_instance()
        w._sync_doppler_tool_availability()
        if w._user_preferences.auto_play and not is_playing and not slider_nav:
            w._controller.toggle_playback()
    state = w._controller.state_manager.snapshot
    w._displayed_frame_source = Path(state.instance.path).resolve() if state.instance and state.instance.path else None
    w._displayed_frame_index = state.current_frame_index
    if w._prepared_anatomy.annotation is not None:
        if w._prepared_source_matches(state):
            w._prepared_display_index = state.current_frame_index
            w._prepared_anatomy.render(state.current_frame_index, w._viewer.frame_shape)
        else:
            w._clear_prepared_anatomy()
    w._presenter.forward_frame(image)
    if _FREEZE_DIAG:
        _diag_log.warning(
            "[frame_display] playing=%s scroll=%s render_ms=%.2f",
            is_playing,
            scroll_active,
            (perf_counter() - _ft0) * 1000,
        )
