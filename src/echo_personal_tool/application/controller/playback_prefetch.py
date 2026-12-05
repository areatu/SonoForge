"""Playback / decode seams extracted from AppController (seam 147).

Each function takes the controller as ``self: Any`` and mutates it in place; the
thin ``AppController`` methods are delegates that forward with the original
signatures. Worker classes are passed by the caller so existing
``monkeypatch.setattr('...app_controller.*Worker', ...)`` tests keep working.
"""

from __future__ import annotations

import logging
from functools import partial
from pathlib import Path
from time import perf_counter
from typing import Any

from PySide6.QtCore import Qt

from echo_personal_tool.application.controller.playback_constants import (
    _FREEZE_DIAG,
    _SMALL_CINE_MAX_FRAMES,
    _diag_log,
)
from echo_personal_tool.application.decode_gate import DecodePriority
from echo_personal_tool.application.workers.frame_loader_worker import FrameLoaderWorker
from echo_personal_tool.domain.models.viewer_state import ViewerState

logger = logging.getLogger(__name__)


# ── seam 147: _prefetch_leading_scan_frames ───────────────────────────────
def prefetch_leading_scan_frames(
    self: Any, path: Path, total: int, frame_loader_worker_cls: type = FrameLoaderWorker
) -> None:
    scan_count = min(8, total)
    batch = [i for i in range(scan_count) if not self._frame_cache.is_loaded(i)]
    if not batch:
        leading = self._detect_leading_static_from_cache(path, total)
        self._leading_static_frames[path] = leading
        return
    self._prefetch_request_id += 1
    request_id = self._prefetch_request_id
    self._prefetch_load_id = request_id
    self._prefetch_load_count = len(batch)
    worker = frame_loader_worker_cls(
        path,
        frame_index=batch[0],
        media_format=self._current_instance.media_format if self._current_instance else "dicom",
        parent=self,
        total_frames=total,
        batch_size=len(batch),
    )
    worker.signals.batch_finished.connect(
        partial(self._on_leading_scan_batch_loaded, request_id, path, total), Qt.ConnectionType.QueuedConnection
    )

    worker.signals.failed.connect(
        partial(self._on_leading_scan_failed, request_id, path, total), Qt.ConnectionType.QueuedConnection
    )
    self._retain_worker(worker)
    worker.signals.batch_finished.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    self._start_frame_loader(worker, DecodePriority.BACKGROUND)


# ── seam 147: _request_frame_if_needed ───────────────────────────────
def request_frame_if_needed(self: Any, state: ViewerState, frame_loader_worker_cls: type = FrameLoaderWorker) -> None:
    if self._current_instance is None or self._current_instance.path is None:
        return
    if self._current_instance.media_format in ("dicom", "mp4"):
        if self._frame_cache.is_ready(self._current_instance.path):
            if self._loaded_frame_index != state.current_frame_index:
                if self._emit_cached_frame(state.current_frame_index):
                    if state.scroll_navigation and not state.is_playing:
                        self._mark_scroll_active()
                        self._maybe_start_scroll_neighbors(state.current_frame_index)
                    return
            else:
                return
        if (
            self._frame_cache.source_path is not None
            and self._frame_cache.source_path == Path(self._current_instance.path).resolve()
            and self._frame_cache.frame_count() > 0
        ):
            max_idx = self._frame_cache.frame_count() - 1
            idx = min(state.current_frame_index, max_idx)
            if self._loaded_frame_index != idx:
                if self._emit_cached_frame(idx):
                    if state.scroll_navigation and not state.is_playing:
                        self._mark_scroll_active()
                        self._maybe_start_scroll_neighbors(idx)
                    return
            else:
                return
        if self._pending_decode_id != 0:
            return
    if self._current_instance.media_format in ("dicom", "mp4") and self._pending_decode_id != 0:
        return
    if (
        self._loaded_source_path == self._current_instance.path
        and self._loaded_frame_index == state.current_frame_index
        and self._pending_load_id == 0
    ):
        return
    if (
        self._pending_load_id != 0
        and self._pending_source_path == self._current_instance.path
        and self._pending_frame_index == state.current_frame_index
    ):
        # Stale pending-load guard: force-clear if the worker hung.
        if perf_counter() - self._scroll_load_started_at < self._PREFETCH_TIMEOUT_SEC:
            return
        if _FREEZE_DIAG:
            _diag_log.warning(
                "[request_frame] STALE pending_load_id=%d after %.1fs, clearing",
                self._pending_load_id,
                perf_counter() - self._scroll_load_started_at,
            )
        self._pending_load_id = 0

    if self._current_instance.media_format in ("dicom", "mp4") and self._frame_cache.frame_count() > 0:
        scroll = state.scroll_navigation and not state.is_playing
        self._start_scroll_target_load(state.current_frame_index, scroll=scroll)
        return

    self._batch_target_frame = state.current_frame_index
    self._load_request_id += 1
    request_id = self._load_request_id
    self._pending_load_id = request_id
    self._pending_source_path = self._current_instance.path
    self._pending_frame_index = state.current_frame_index

    worker = frame_loader_worker_cls(
        self._current_instance.path,
        frame_index=state.current_frame_index,
        media_format=self._current_instance.media_format,
        parent=self,
        total_frames=self._frame_cache.frame_count(),
        batch_size=0,
    )
    worker.signals.finished.connect(
        partial(
            self._on_frame_loaded,
            request_id,
            self._current_instance.path,
            state.current_frame_index,
        ),
        Qt.ConnectionType.QueuedConnection,
    )

    worker.signals.failed.connect(partial(self._on_frame_load_failed, request_id), Qt.ConnectionType.QueuedConnection)
    self._retain_worker(worker)
    worker.signals.finished.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    self._start_frame_loader(worker, DecodePriority.INTERACTIVE)


# ── seam 147: _start_scroll_target_load ───────────────────────────────
def start_scroll_target_load(
    self: Any, target: int, *, scroll: bool = False, frame_loader_worker_cls: type = FrameLoaderWorker
) -> None:
    if self._current_instance is None or self._current_instance.path is None:
        return
    if scroll and not self._state_manager.snapshot.is_playing:
        self._mark_scroll_active()
    self._invalidate_prefetch()
    self._scroll_neighbor_load_id = 0
    self._batch_target_frame = target
    if _FREEZE_DIAG:
        _diag_log.warning(
            "[scroll_start] target=%d scroll=%d old_scroll_load=%d",
            target,
            scroll,
            self._scroll_load_id,
        )
    self._load_request_id += 1
    request_id = self._load_request_id
    self._scroll_load_id = request_id
    self._scroll_load_started_at = perf_counter()
    self._pending_load_id = request_id
    self._pending_source_path = self._current_instance.path
    self._pending_frame_index = target

    worker = frame_loader_worker_cls(
        self._current_instance.path,
        frame_index=target,
        media_format=self._current_instance.media_format,
        parent=self,
        total_frames=self._frame_cache.frame_count(),
        batch_size=1,
    )
    self._batch_load_id = request_id
    worker.signals.batch_finished.connect(
        partial(self._on_scroll_target_loaded, request_id, self._current_instance.path),
        Qt.ConnectionType.QueuedConnection,
    )

    worker.signals.failed.connect(partial(self._on_frame_load_failed, request_id), Qt.ConnectionType.QueuedConnection)
    self._retain_worker(worker)
    worker.signals.batch_finished.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    self._start_frame_loader(worker, DecodePriority.INTERACTIVE)


# ── seam 147: _maybe_start_scroll_neighbors ───────────────────────────────
def maybe_start_scroll_neighbors(self: Any, center: int, frame_loader_worker_cls: type = FrameLoaderWorker) -> None:
    if self._state_manager.snapshot.is_playing:
        return
    if self._current_instance is None or self._current_instance.path is None:
        return
    if self._current_instance.media_format not in ("dicom", "mp4"):
        return
    if not self._frame_cache.is_ready(self._current_instance.path):
        return
    if self._scroll_neighbor_load_id != 0:
        return

    cfg = self._playback_config
    total = self._frame_cache.frame_count()

    # Detect scroll direction: compare with previous scroll frame
    prev = getattr(self, "_prev_scroll_frame", center)
    scroll_forward = center >= prev
    self._prev_scroll_frame = center

    if scroll_forward:
        ahead = self._frame_cache.loaded_ahead(center)
        if ahead >= cfg.scroll_batch_size:
            return
        start = center + 1
        while start < total and self._frame_cache.is_loaded(start):
            start += 1
        if start >= total:
            return
        target_ahead = cfg.scroll_batch_size if ahead >= cfg.min_buffer else min(cfg.min_buffer, cfg.scroll_batch_size)
        slots_needed = target_ahead - ahead
        batch_size = min(slots_needed, total - start)
    else:
        behind = self._frame_cache.loaded_before(center)
        if behind >= cfg.scroll_batch_size:
            return
        start = center - 1
        while start >= 0 and self._frame_cache.is_loaded(start):
            start -= 1
        if start < 0:
            return
        target_behind = (
            cfg.scroll_batch_size if behind >= cfg.min_buffer else min(cfg.min_buffer, cfg.scroll_batch_size)
        )
        slots_needed = target_behind - behind
        batch_size = min(slots_needed, start + 1)
        start = start - batch_size + 1

    if batch_size <= 0:
        return

    self._load_request_id += 1
    request_id = self._load_request_id
    self._scroll_neighbor_load_id = request_id

    worker = frame_loader_worker_cls(
        self._current_instance.path,
        frame_index=start,
        media_format=self._current_instance.media_format,
        parent=self,
        total_frames=total,
        batch_size=batch_size,
    )
    worker.signals.batch_finished.connect(
        partial(self._on_scroll_neighbors_loaded, request_id, self._current_instance.path),
        Qt.ConnectionType.QueuedConnection,
    )

    worker.signals.failed.connect(partial(self._on_frame_load_failed, request_id), Qt.ConnectionType.QueuedConnection)
    self._retain_worker(worker)
    worker.signals.batch_finished.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    self._start_frame_loader(worker, DecodePriority.NEIGHBORS)


# ── seam 147: _prefetch_playback_buffer ───────────────────────────────
def prefetch_playback_buffer(self: Any, center: int, frame_loader_worker_cls: type = FrameLoaderWorker) -> None:
    if self._current_instance is None or self._current_instance.path is None:
        return
    if not self._state_manager.snapshot.is_playing:
        return
    if perf_counter() < self._prefetch_cooldown_until:
        return
    if self._prefetch_load_id != 0:
        # Stale prefetch guard: if the worker hasn't completed within the timeout,
        # force-clear it to prevent a playback stall. The timeout scales with the frames
        # that run asked for (see _prefetch_timeout_sec).
        stale_sec = perf_counter() - self._prefetch_load_started_at
        if stale_sec < self._prefetch_timeout_sec():
            if _FREEZE_DIAG:
                _diag_log.warning(
                    "[prefetch] center=%d BLOCKED by pending_load_id=%d (%.1fs old)",
                    center,
                    self._prefetch_load_id,
                    stale_sec,
                )
            return
        if _FREEZE_DIAG:
            _diag_log.warning(
                "[prefetch] STALE timeout! clearing pending_load_id=%d after %.1fs",
                self._prefetch_load_id,
                stale_sec,
            )
        self._prefetch_load_id = 0

    total = self._frame_cache.frame_count()
    if total <= 0:
        return

    # Small-cine optimization: short clips that fit under the memory cap
    # are prefetched in full. This keeps every frame cached so loop
    # wrap-around and backward scrubbing never hit an un-cached frame
    # (which would force a slow keyframe seek and stall playback).
    if self._playback_warmup_pending:
        # Publish only the frames needed to start, not a whole short cine. A
        # worker emits at the end of its batch, so a 59-frame request hid even
        # the first 3 already-decoded frames from the waiting player.
        ahead = self._frame_cache.loaded_ahead(center)
        needed = self._startup_buffer_frames() - ahead
        if needed <= 0:
            return  # timer consumes warmup before we launch background refill
        start = (center + 1 + ahead) % total
        batch = min(needed, total - start)  # continue across wrap in next batch
    elif total <= _SMALL_CINE_MAX_FRAMES and self._frame_cache.can_fit_full_cine():
        unloaded = [i for i in range(total) if not self._frame_cache.is_loaded(i)]
        if not unloaded:
            return
        start = unloaded[0]
        batch = len(unloaded)
    else:
        target = self._prefetch_target_frames()
        ahead = self._frame_cache.loaded_ahead(center)
        if ahead >= target:
            return
        # Refill hysteresis. Topping the buffer up by one frame per tick costs one
        # thread-pool round-trip per displayed frame: 246 single-frame runs in 6 s of
        # 720p playback, each paying submit + decode gate + queued signal delivery for
        # ~2 ms of actual decoding. Waiting for the low-water mark and refilling to the
        # target in one run does the same decode work with ~7x fewer runs, and the
        # runway left at the mark still covers that refill many times over while
        # decoding keeps up with playback (when it does not, the batch shrinks - see
        # _min_prefetch_batch).
        if ahead >= max(1, target // 2):
            return
        start = (center + 1 + ahead) % total
        if start == center:
            return
        # Floor the run at a quarter second of playback. min(batch_size, radius - ahead)
        # produced 1-2 frame runs: 368 decode runs for 368 displayed frames on a
        # 120-frame 720p cine, i.e. one thread-pool round-trip amortised over a single
        # ~2 ms decode. `target - ahead` still bounds the run, so the floor cannot push
        # frames past what the cache retains.
        batch = min(
            max(self._min_prefetch_batch(), self._adaptive_batch_size),
            target - ahead,
            total,
        )
        if batch <= 0:
            return

    self._prefetch_request_id += 1
    request_id = self._prefetch_request_id
    self._prefetch_load_id = request_id
    self._prefetch_load_count = batch
    self._prefetch_load_started_at = perf_counter()
    self._prefetch_batch_start = perf_counter()

    worker = frame_loader_worker_cls(
        self._current_instance.path,
        frame_index=start,
        media_format=self._current_instance.media_format,
        parent=self,
        total_frames=total,
        batch_size=batch,
    )
    worker.signals.batch_finished.connect(
        partial(self._on_prefetch_batch_loaded, request_id, self._current_instance.path),
        Qt.ConnectionType.QueuedConnection,
    )

    worker.signals.failed.connect(partial(self._on_prefetch_failed, request_id), Qt.ConnectionType.QueuedConnection)
    # Worker-side decode cost: the signal that drives prefetch batch sizing.
    if hasattr(worker.signals, "batch_decoded"):
        worker.signals.batch_decoded.connect(
            partial(self._on_prefetch_decode_timing, request_id),
            Qt.ConnectionType.QueuedConnection,
        )
    self._retain_worker(worker)
    worker.signals.batch_finished.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    if _FREEZE_DIAG:
        _diag_log.warning(
            "[prefetch_submit] req=%d start=%d batch=%d active_threads=%d",
            request_id,
            start,
            batch,
            self._thread_pool.activeThreadCount(),
        )
    self._start_frame_loader(worker, DecodePriority.PLAYBACK)
