"""Playback / decode seams extracted from AppController (seam 146).

Each function takes the controller as ``self: Any`` and mutates it in place; the
thin ``AppController`` methods are delegates that forward with the original
signatures. Worker classes are passed by the caller so existing
``monkeypatch.setattr('...app_controller.*Worker', ...)`` tests keep working.
"""

from __future__ import annotations

import logging
from pathlib import Path
from time import perf_counter
from typing import Any

import numpy as np
from PySide6.QtCore import QTimer

from echo_personal_tool.application.composition import analysis_jobs_of, segmentation_jobs_of, services_of
from echo_personal_tool.application.controller.playback_constants import (
    _CACHE_WARN_BUDGET_FACTOR,
    _FREEZE_DIAG,
    _LEADING_STATIC_DIFF_THRESHOLD,
    _LEADING_STATIC_MAX_FRAMES,
    _LEADING_STATIC_STRIDE,
    _SMALL_CINE_MAX_FRAMES,
    _diag_log,
    _playback_diag,
)
from echo_personal_tool.application.fusion_delivery import observe_publication_owners
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.infrastructure.i18n import tr

logger = logging.getLogger(__name__)


# ── seam 146: set_playing ───────────────────────────────
def set_playing(self: Any, is_playing: bool) -> None:
    if is_playing:
        self._invalidate_prefetch()
        if self._current_instance is not None and self._current_instance.path is not None:
            self._ensure_leading_static_scanned()
            state = self._state_manager.snapshot
            if state.current_frame_index == 0:
                leading = self._leading_static_frames.get(self._current_instance.path.resolve(), 0)
                if leading > 0:
                    target = min(leading + 1, max(0, state.total_frames - 1))
                    if target > 0:
                        self._state_manager.set_frame(target)
        warmup_needed = False
        current = self._state_manager.snapshot.current_frame_index
        if (
            self._current_instance is not None
            and self._current_instance.path is not None
            and self._frame_cache.is_ready(self._current_instance.path)
        ):
            ahead = self._frame_cache.loaded_ahead(current)
            warmup_needed = ahead < self._startup_buffer_frames()
        self._playback_warmup_pending = warmup_needed
    else:
        self._invalidate_prefetch()
        self._playback_warmup_pending = False
        self._playback_poll_pending = False
    self._state_manager.set_playing(is_playing)
    if is_playing:
        # ── Playback diagnostics: start ──
        if _playback_diag is not None:
            total = self._state_manager.snapshot.total_frames
            fps = 1000.0 / self._playback_interval_ms() if self._playback_interval_ms() > 0 else 30.0
            _playback_diag.start(fps_target=fps, frame_count=total)
        current = self._state_manager.snapshot.current_frame_index
        self._prefetch_playback_buffer(current)
        if self._playback_warmup_pending:
            self._reschedule_playback_timer(poll=True)
            return
        self._last_frame_shown_at = perf_counter()
        self._reschedule_playback_timer()
    else:
        # ── Playback diagnostics: stop ──
        if _playback_diag is not None and _playback_diag.enabled:
            _playback_diag.snapshot_memory()
            report = _playback_diag.stop()
            logger.info("Playback diagnostics report:\n%s", report.summary())


# ── seam 146: _advance_playback ───────────────────────────────
def advance_playback(self: Any) -> None:
    _t0 = perf_counter() if _FREEZE_DIAG else 0
    # Taken before any rendering: every frame emitted by this tick stamps
    # _last_frame_shown_at with it, so _reschedule_playback_timer() subtracts the work
    # this tick already did from the next delay (period = max(interval, work)).
    tick_started_at = perf_counter()
    state = self._state_manager.snapshot
    if not state.is_playing:
        return
    if self._pending_decode_id != 0:
        if _FREEZE_DIAG:
            _diag_log.warning("[advance] frame=%s PENDING_DECODE skip", state.current_frame_index)
        return
    if self._playback_warmup_pending:
        cfg = self._playback_config
        current = state.current_frame_index
        if (
            self._current_instance is not None
            and self._current_instance.path is not None
            and self._frame_cache.is_ready(self._current_instance.path)
        ):
            ahead = self._frame_cache.loaded_ahead(current)
            if ahead >= self._startup_buffer_frames():
                self._playback_warmup_pending = False
                # Waiting for the buffer already held the first frame on screen for
                # longer than one interval, so the cadence starts on the next event-loop
                # pass instead of paying a second full interval before the first advance.
                # Poll mode stays armed: the tick decides, and wake-ups still shorten it.
                self._last_frame_shown_at = 0.0
                self._reschedule_playback_timer(poll=True)
                self._wake_playback_timer()
                return
        self._reschedule_playback_timer(poll=True)
        return
    if self._last_frame_shown_at > 0:
        interval_ms = self._playback_interval_ms(state)
        elapsed_ms = (perf_counter() - self._last_frame_shown_at) * 1000.0
        if elapsed_ms < interval_ms - 1:
            self._timer.setInterval(max(1, int(interval_ms - elapsed_ms)))
            return
    if (
        self._current_instance is not None
        and self._current_instance.media_format in ("dicom", "mp4")
        and self._current_instance.path is not None
        and self._frame_cache.is_ready(self._current_instance.path)
    ):
        current = state.current_frame_index
        total = state.total_frames
        if total <= 0:
            return
        next_idx = self._state_manager.loop_next_frame(current)  # A→B armed: wrap the region, not the clip end

        if self._frame_cache.is_loaded(next_idx):
            self._frame_cache.set_current(next_idx)
            with self._own_frame_advance():
                self.step_frame(1)
            self._last_frame_shown_at = tick_started_at
            # ── Playback diagnostics: frame tick ──
            self._diag_frame_tick(next_idx, phase="cache_hit", buffered_frames=self._frame_cache.loaded_ahead(next_idx))
            self._prefetch_playback_buffer(next_idx)
            self._reschedule_playback_timer()
            if _FREEZE_DIAG:
                _diag_log.warning(
                    "[advance] frame=%d→%d cache_hit=True elapsed=%.2fms",
                    current,
                    next_idx,
                    (perf_counter() - _t0) * 1000,
                )
                self._diag_frame_counter += 1
                if self._diag_frame_counter % 50 == 0:
                    # psutil, not /proc/<pid>/status: this diagnostic silently
                    # printed nothing on Windows, the main deployment target.
                    from echo_personal_tool.infrastructure.playback_diagnostics import (
                        peak_rss_mb,
                        process_rss_mb,
                    )

                    _diag_log.warning(
                        "[mem] RSS=%.0f MB peak=%.0f MB",
                        process_rss_mb(),
                        peak_rss_mb(),
                    )
                    _diag_log.warning(
                        "[mem] cache_frames=%d cache_bytes=%.1fMB live_workers=%d",
                        len(self._frame_cache._frame_store),
                        self._frame_cache.memory_bytes() / (1024 * 1024),
                        len(self._live_workers),
                    )
            return

        # Double-next skip: if next frame is missing but next+1 is loaded, skip forward
        next_next = self._state_manager.loop_next_frame(next_idx)
        if self._frame_cache.is_loaded(next_next):
            self._frame_cache.set_current(next_next)
            with self._own_frame_advance():
                self._state_manager.set_frame(next_next)
                self._emit_cached_frame(next_next)
            self._last_frame_shown_at = tick_started_at
            # A displayed frame that never counted as a tick made "frames shown" and
            # the jitter stats disagree with what the user saw.
            self._diag_frame_tick(
                next_next, phase="skip_next", buffered_frames=self._frame_cache.loaded_ahead(next_next)
            )
            self._prefetch_playback_buffer(next_next)
            self._reschedule_playback_timer()
            return

        cfg = self._playback_config
        ahead = self._frame_cache.loaded_ahead(current)
        if ahead > cfg.max_lag_frames:
            skip_to = self._frame_cache.nearest_loaded_ahead(current)
            if skip_to is not None:
                self._frame_cache.set_current(skip_to)
                with self._own_frame_advance():
                    self._state_manager.set_frame(skip_to)
                    self._emit_cached_frame(skip_to)
                self._last_frame_shown_at = tick_started_at
                self._diag_frame_tick(
                    skip_to, phase="lag_skip", buffered_frames=self._frame_cache.loaded_ahead(skip_to)
                )
                self._prefetch_playback_buffer(skip_to)
                self._reschedule_playback_timer()
                return

        self._prefetch_playback_buffer(current)
        self._reschedule_playback_timer(poll=True)
        # ── Playback diagnostics: cache miss ──
        self._diag_frame_tick(current, phase="cache_miss", buffered_frames=ahead)
        if _FREEZE_DIAG:
            _diag_log.warning(
                "[advance] frame=%d cache_miss prefetch_pending elapsed=%.2fms",
                current,
                (perf_counter() - _t0) * 1000,
            )
        return

    if self._pending_load_id != 0:
        self._reschedule_playback_timer(poll=True)
        return
    with self._own_frame_advance():
        self.step_frame(1)
    self._last_frame_shown_at = tick_started_at
    self._reschedule_playback_timer()


# ── seam 146: _on_state_changed ───────────────────────────────
def on_state_changed(self: Any, state: object) -> None:
    if not isinstance(state, ViewerState):
        return
    analysis_jobs_of(self).observe_state(
        state, self._current_instance, self._resolve_study_uid, self._study_load_generation
    )
    segmentation_jobs_of(self).observe_state(
        state,
        self._current_instance,
        self._resolve_study_uid,
        self._study_load_generation,
        self._loaded_frame_index,
    )
    observe_publication_owners(self, state)
    if self._advancing_frame:
        # Playback advanced the frame itself and owns the timer schedule; only make sure
        # the decoded frame request is up to date.
        self._request_frame_if_needed(state)
        return
    self._timer.setInterval(self._playback_interval_ms(state))
    if state.is_playing and not self._pending_decode_id and not self._playback_warmup_pending:
        self._reschedule_playback_timer()
    elif self._timer.isActive():
        self._timer.stop()
    self._request_frame_if_needed(state)
    if not state.is_playing and not self._pending_decode_id:
        QTimer.singleShot(0, self._pump_thumbnail_queue)


# ── seam 146: _on_frame_loaded ───────────────────────────────
def on_frame_loaded(self: Any, request_id: int, path: Path, frame_index: int, pixels: np.ndarray) -> None:
    if request_id != self._pending_load_id:
        if _FREEZE_DIAG:
            _diag_log.warning(
                "[frame_load_single] REJECTED req=%d current_pending=%d frame=%d",
                request_id,
                self._pending_load_id,
                frame_index,
            )
        return
    if self._current_instance is None or self._current_instance.path != path:
        return
    self._pending_load_id = 0
    self._pending_source_path = None
    self._pending_frame_index = None
    self._loaded_source_path = path
    self._loaded_frame_index = frame_index
    self._current_frame_pixels = pixels
    self._frame_cache.put(frame_index, pixels)
    self.frame_loaded.emit(pixels)


# ── seam 146: _on_frame_load_failed ───────────────────────────────
def on_frame_load_failed(self: Any, request_id: int, message: str) -> None:
    if _FREEZE_DIAG:
        _diag_log.warning(
            "[load_failed] req=%d pending=%d scroll=%d",
            request_id,
            self._pending_load_id,
            self._scroll_load_id,
        )
    is_current = False
    if request_id == self._pending_load_id:
        self._pending_load_id = 0
        self._pending_source_path = None
        self._pending_frame_index = None
        is_current = True
    if request_id == self._batch_load_id:
        self._batch_load_id = 0
    if request_id == self._scroll_load_id:
        self._scroll_load_id = 0
    if request_id == self._scroll_neighbor_load_id:
        self._scroll_neighbor_load_id = 0
    # Only clear pixels if the failed request was for the current frame
    if is_current:
        self._current_frame_pixels = None
    self.status_message.emit(tr("status.load_failed", message=message))
    self.frame_load_failed.emit(message)


# ── seam 146: _on_first_frame_ready ───────────────────────────────
def on_first_frame_ready(self: Any, request_id: int, path: Path, first_frame: object) -> None:
    """Show first frame immediately; store in cache for lazy scroll loading."""
    if request_id != self._pending_decode_id:
        return
    if self._current_instance is None:
        return
    current_path = self._current_instance.path
    if current_path is None or Path(path).resolve() != current_path.resolve():
        return
    if not isinstance(first_frame, np.ndarray):
        return
    self._frame_cache.put(0, first_frame)
    self._current_frame_pixels = first_frame
    self._loaded_source_path = path
    self._loaded_frame_index = 0
    self._pending_decode_id = 0
    self._state_manager.set_decode_in_progress(False)
    if self._pending_emit_after_decode:
        self._pending_emit_after_decode = False
        self._state_manager.emit_state()
    self.frame_loaded.emit(first_frame)
    self.status_message.emit(tr("status.first_frame_ready"))
    self.decode_finished.emit()
    if _playback_diag is not None:
        _playback_diag.on_instance_switch_end()


# ── seam 146: _on_scroll_target_loaded ───────────────────────────────
def on_scroll_target_loaded(self: Any, request_id: int, path: Path, frames: list) -> None:
    if request_id != self._scroll_load_id:
        if _FREEZE_DIAG:
            _diag_log.warning(
                "[scroll_target] REJECTED req=%d current_scroll_load=%d frames=%s",
                request_id,
                self._scroll_load_id,
                [idx for idx, _ in frames],
            )
        return
    if self._current_instance is None or self._current_instance.path != path:
        return
    self._scroll_load_id = 0
    self._batch_load_id = 0
    self._pending_load_id = 0
    self._pending_source_path = None
    self._pending_frame_index = None
    target = self._batch_target_frame
    if _FREEZE_DIAG:
        _diag_log.warning(
            "[scroll_target] OK req=%d target=%d frames=%s",
            request_id,
            target,
            [idx for idx, _ in frames],
        )
    emitted = False
    for idx, pixels in frames:
        self._frame_cache.put(idx, pixels)
        if idx == target:
            self._loaded_source_path = path
            self._loaded_frame_index = idx
            self._current_frame_pixels = pixels
            self.frame_loaded.emit(pixels)
            emitted = True
    if not emitted and _FREEZE_DIAG:
        _diag_log.warning(
            "[scroll_target] NO_MATCH! target=%d not in frames=%s",
            target,
            [idx for idx, _ in frames],
        )
    if emitted and _playback_diag is not None:
        # #553: live scrub-target latency (submit -> published), kept apart from the
        # prefetch batch round trip. Superseded targets are cancelled, not counted.
        _playback_diag.on_interactive_decode(
            target,
            (perf_counter() - self._scroll_load_started_at) * 1000.0,
        )
    self._maybe_start_scroll_neighbors(target)


# ── seam 146: _on_dicom_decoded ───────────────────────────────
def on_dicom_decoded(self: Any, request_id: int, path: Path, frames: object) -> None:
    if request_id != self._pending_decode_id:
        return
    if self._current_instance is None:
        return
    current_path = self._current_instance.path
    if current_path is None or Path(path).resolve() != current_path.resolve():
        self._on_dicom_decode_failed(request_id, "DICOM path mismatch")
        return
    if not isinstance(frames, np.ndarray):
        self._on_dicom_decode_failed(request_id, "Decoded frames are invalid")
        return

    leading_static = 0
    if frames.shape[0] > 1:
        ref = frames[0].astype(np.float32, copy=False)
        for idx in range(1, min(frames.shape[0], 16)):
            diff = float(np.mean(np.abs(frames[idx].astype(np.float32, copy=False) - ref)))
            if diff > 1.0:
                break
            leading_static = idx
    self._leading_static_frames[path.resolve()] = leading_static
    # Cap to prevent unbounded growth across sessions
    if len(self._leading_static_frames) > 200:
        self._leading_static_frames.clear()

    self._frame_cache.load(path, frames)
    from echo_personal_tool.infrastructure.dicom_session import get_thread_dicom_session

    get_thread_dicom_session(path).release()
    # A bulk load may legitimately exceed the playback budget (it is the whole cine in
    # one array); warn when it goes past 1.5x, which is where the store stops being
    # bounded by the tuning in _tune_playback_cache(). The old absolute 512 MB
    # threshold was unreachable at the 64 MB default, so the warning never fired.
    if self._frame_cache.memory_bytes() > int(self._frame_cache.memory_budget * _CACHE_WARN_BUDGET_FACTOR):
        size_mb = self._frame_cache.memory_bytes() / (1024 * 1024)
        self.status_message.emit(tr("status.dicom_cache_warning", size_mb=f"{size_mb:.1f}"))

    frame_count = self._frame_cache.frame_count()
    if frame_count != self._state_manager.snapshot.total_frames:
        self._state_manager.set_total_frames(frame_count)

    current_index = self._state_manager.snapshot.current_frame_index
    self._loaded_source_path = path
    self._loaded_frame_index = current_index
    self._pending_decode_id = 0
    self._state_manager.set_decode_in_progress(False)
    self._emit_cached_frame(current_index)
    self.decode_finished.emit()
    self.status_message.emit(tr("system_bar.ready"))


# ── seam 146: _on_prefetch_batch_loaded ───────────────────────────────
def on_prefetch_batch_loaded(self: Any, request_id: int, path: Path, frames: list) -> None:
    if self._current_instance is None or self._current_instance.path != path:
        return
    is_current = request_id == self._prefetch_load_id
    if is_current:
        total_ms = (perf_counter() - self._prefetch_load_started_at) * 1000.0
        self._prefetch_load_id = 0
        self._prefetch_load_count = 0
        if self._current_instance is None or self._current_instance.path != path:
            return
        # Wall-clock cost of the run (submit -> last frame back on the UI thread), kept
        # for diagnostics only. Batch sizing is driven by worker-side decode time
        # instead (_on_prefetch_decode_timing): this number also contains pool queueing
        # and event-loop delivery, so feeding it back shrank batches to 2 frames
        # whenever the UI thread was busy rendering — a loop back into itself.
        batch_elapsed_ms = 0.0
        if self._prefetch_batch_start > 0:
            batch_elapsed_ms = (perf_counter() - self._prefetch_batch_start) * 1000.0
            self._prefetch_batch_start = 0.0
        # ── Playback diagnostics: prefetch round trip ──
        # The worker already recorded this run's decode cost (on_decode_batch); logging
        # it here as well counted every frame twice in the report.
        if _playback_diag is not None and batch_elapsed_ms > 0:
            _playback_diag.on_batch_round_trip(frames[0][0] if frames else 0, len(frames), batch_elapsed_ms)
        if _FREEZE_DIAG:
            _diag_log.warning(
                "[prefetch_batch] req=%d frames=%d batch_ms=%.1f total_ms=%.0f decode_ema=%.2fms/frame batch=%d",
                request_id,
                len(frames),
                batch_elapsed_ms,
                total_ms,
                self._prefetch_ema_decode_ms,
                self._adaptive_batch_size,
            )
    else:
        if _FREEZE_DIAG:
            _diag_log.warning(
                "[prefetch_batch] STALE req=%d (current=%d) frames=%d — caching anyway",
                request_id,
                self._prefetch_load_id,
                len(frames),
            )
    # Always cache frames even for stale requests — they may be
    # needed if playback catches up to that region.
    for idx, pixels in frames:
        self._frame_cache.put(idx, pixels)
    self._wake_playback_timer()
    if self._state_manager.snapshot.is_playing:
        current = self._state_manager.snapshot.current_frame_index
        self._prefetch_playback_buffer(current)


# ── seam 146: _detect_leading_static_from_cache ───────────────────────────────
def detect_leading_static_from_cache(self: Any, path: Path, total: int) -> int:
    """How many frames at the start of the cine are visually identical to frame 0.

    Runs on the main thread when Play is pressed, so it is sampled (see
    _LEADING_STATIC_STRIDE) and short-circuits on byte-identical frames, which is the
    common case for a frozen prefix.
    """
    if not self._frame_cache.is_loaded(0):
        return 0
    stride = _LEADING_STATIC_STRIDE
    ref_full = self._frame_cache.get(0)
    ref_sample = ref_full[::stride, ::stride]
    # int16 already holds a uint8 difference without wrapping; wider dtypes
    # promote to int32. Exact, and far cheaper than the float32 temporaries
    # this replaces.
    diff_dtype = np.promote_types(ref_full.dtype, np.int16)
    leading = 0
    for idx in range(1, min(total, _LEADING_STATIC_MAX_FRAMES)):
        if not self._frame_cache.is_loaded(idx):
            break
        frame = self._frame_cache.get(idx)
        if np.array_equal(frame, ref_full):
            # Byte-identical frames (the usual frozen prefix) are cheaper to
            # memcmp whole than through a strided view, which walks the frame
            # at cache-line granularity.
            leading = idx
            continue
        sample = frame[::stride, ::stride]
        diff = float(np.mean(np.abs(sample.astype(diff_dtype) - ref_sample.astype(diff_dtype))))
        if diff > _LEADING_STATIC_DIFF_THRESHOLD:
            break
        leading = idx
    return leading


# ── seam 146: _on_dicom_decode_failed ───────────────────────────────
def on_dicom_decode_failed(self: Any, request_id: int, message: str) -> None:
    if request_id != self._pending_decode_id:
        return
    self._pending_decode_id = 0
    self._frame_cache.clear()
    self._loaded_source_path = None
    self._loaded_frame_index = None
    self._current_frame_pixels = None
    self._state_manager.set_decode_in_progress(False)
    if self._pending_emit_after_decode:
        self._pending_emit_after_decode = False
        self._state_manager.emit_state()
    self.status_message.emit(tr("status.load_failed", message=message))
    self.frame_load_failed.emit(message)


# ── seam 146: _tune_playback_cache ───────────────────────────────
def tune_playback_cache(self: Any, want_frames: int) -> None:
    """Size the frame cache budget and window for the loaded cine's prefetch target.

    Never exceed the RAM share taken at startup; widen eviction with the budget.
    """
    cache = self._frame_cache
    if want_frames <= 0:
        return
    frame_bytes = int(cache.average_frame_bytes())
    if frame_bytes <= 0:
        return
    total = cache.frame_count()
    if 0 < total <= _SMALL_CINE_MAX_FRAMES:
        # A short cine is worth holding whole: loop wrap, rewind and scrubbing then
        # never decode a frame twice, and require_full_cine() (speckle tracking) stops
        # raising IncompleteCineError at 720p. The RAM cap below still decides whether
        # the machine can afford it.
        want_frames = max(want_frames, total)
    budget = cache.memory_budget
    needed = cache.budget_for_frames(want_frames)
    if needed > budget:
        cache.set_memory_budget(min(needed, self._cache_ram_cap_bytes))
        budget = cache.memory_budget
    if cache.evict_window < want_frames:
        cache.set_evict_window(min(want_frames, max(1, budget // frame_bytes)))
    services = services_of(self)
    cap = services.unified_budget.full_cine_bytes if services is not None else self._cache_ram_cap_bytes
    cache.set_full_cine_reservation_bytes(min(cap, self._cache_ram_cap_bytes))
