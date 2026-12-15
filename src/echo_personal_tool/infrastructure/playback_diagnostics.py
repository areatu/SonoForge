"""Playback FPS and memory diagnostics for multiframe DICOM cine.

Runtime diagnostics for identifying bottlenecks in the playback pipeline:
  - Per-frame timing (decode, cache lookup, render)
  - RSS / numpy array memory breakdown
  - FrameCache utilization and eviction stats
  - Prefetch pipeline health

Enable with ECHO_PLAYBACK_DIAG=1 environment variable.

Usage:
    from echo_personal_tool.infrastructure.playback_diagnostics import diagnostics

    # At playback start:
    diagnostics.start(fps_target=30, frame_count=120)

    # Each frame tick (from _advance_playback):
    diagnostics.on_frame_tick(frame_index, phase="cache_hit")

    # Each decode (from FrameLoaderWorker):
    diagnostics.on_decode_batch(start_idx, count, elapsed_ms)

    # At playback stop / report:
    report = diagnostics.stop()
    # report.summary() -> prints to log
"""

from __future__ import annotations

import logging
import os
import sys
import time
from dataclasses import dataclass, field

import psutil

from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure

logger = logging.getLogger(__name__)

_LOG = logging.getLogger("echo_personal_tool.playback_diag")
_ENABLED = os.environ.get("ECHO_PLAYBACK_DIAG", "0") == "1"

_PROCESS: psutil.Process | None = None


def _process() -> psutil.Process | None:
    """One Process handle for the lifetime of the app (psutil caches nothing itself)."""
    global _PROCESS
    if _PROCESS is None:
        try:
            _PROCESS = psutil.Process()
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "diagnostics.process_handle", exc, code="unavailable", level=logging.DEBUG)
            return None
    return _PROCESS


def process_rss_mb() -> float:
    """Resident set of this process in MB.

    psutil, not ``/proc/<pid>/status``: the diagnostics that read /proc silently reported
    nothing on Windows, the main deployment target, so memory blowups there were invisible.
    """
    proc = _process()
    if proc is None:
        return 0.0
    try:
        return float(proc.memory_info().rss) / 1e6
    except Exception as exc:  # noqa: BLE001
        log_boundary_failure(logger, "diagnostics.rss", exc, code="unavailable", level=logging.DEBUG)
        return 0.0


def peak_rss_mb() -> float:
    """Peak resident set where the OS reports one, else the current RSS.

    Windows exposes it as ``peak_wset``; POSIX through ``resource.ru_maxrss`` - a module
    that does not exist on Windows, which is why the freeze-diagnostic dump used to raise
    ImportError (and stop reporting) exactly there.
    """
    proc = _process()
    if proc is None:
        return 0.0
    try:
        info = proc.memory_info()
    except Exception as exc:  # noqa: BLE001
        log_boundary_failure(logger, "diagnostics.peak_rss_psutil", exc, code="unavailable", level=logging.DEBUG)
        return 0.0
    peak = getattr(info, "peak_wset", 0) or 0
    if peak:
        return peak / 1e6
    try:
        import resource

        ru_maxrss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        # Linux reports KiB, macOS reports bytes; psutil's rss is bytes, so keep MB (1e6).
        peak_bytes = ru_maxrss if sys.platform == "darwin" else ru_maxrss * 1024
        return peak_bytes / 1e6
    except Exception as exc:  # noqa: BLE001
        log_boundary_failure(logger, "diagnostics.peak_rss_resource", exc, code="unavailable", level=logging.DEBUG)
        return 0.0


_rss_mb = process_rss_mb


def _numpy_memory_report() -> dict[str, object]:
    """Snapshot of numpy array memory: total allocated, count, dtype breakdown."""
    try:
        import gc

        import numpy as np

        gc.collect()
        arrs = [a for a in gc.get_objects() if isinstance(a, np.ndarray)]
        total_bytes = sum(a.nbytes for a in arrs)
        by_dtype: dict[str, int] = {}
        for a in arrs:
            key = str(a.dtype)
            by_dtype[key] = by_dtype.get(key, 0) + a.nbytes
        return {
            "array_count": len(arrs),
            "total_bytes": total_bytes,
            "total_mb": total_bytes / 1e6,
            "by_dtype": by_dtype,
        }
    except Exception:  # reviewed boundary  # noqa: BLE001
        return {"array_count": 0, "total_bytes": 0, "total_mb": 0.0, "by_dtype": {}}


@dataclass
class FrameTickRecord:
    frame_index: int
    timestamp: float
    phase: str
    elapsed_ms: float = 0.0
    # Frames decoded ahead of the playhead when this frame went on screen, and how many
    # seconds of playback that is at the cine's frame time. -1 = caller did not report it.
    buffered_frames: int = -1
    buffer_seconds: float = -1.0


@dataclass
class DecodeBatchRecord:
    """Worker-side decode cost of one prefetch run."""

    start_idx: int
    count: int
    elapsed_ms: float


@dataclass
class BatchRoundTripRecord:
    """Submit -> frames cached on the UI thread, for the same run.

    Kept apart from DecodeBatchRecord on purpose: both used to be appended to
    ``decode_batches``, so every prefetch run was counted twice and the report claimed
    878 decoded frames for 369 displayed ones. The round trip also contains pool queueing
    and event-loop delivery, which is what batch sizing must *not* be fed back from.
    """

    start_idx: int
    count: int
    elapsed_ms: float


@dataclass
class InteractiveDecodeRecord:
    """Scroll-target decode measured submit -> published on the UI thread (#553).

    The scrub target is the latency the user actually feels, so it is kept apart from
    the prefetch batch round trip, which measures background pipeline health. A target
    superseded before it decoded never reaches this list - it was cancelled, not slow.
    """

    frame_index: int
    elapsed_ms: float


@dataclass
class InstanceSwitchRecord:
    timestamp: float
    rss_before_mb: float
    rss_after_mb: float
    elapsed_ms: float
    prefetch_cancelled: bool
    frame_cache_bytes: int


@dataclass(frozen=True)
class DecodeQueueSnapshot:
    """Parked decode work at the moment a prefetch was invalidated (#553)."""

    parked_requests: int = 0
    parked_frames: int = 0
    pending_bytes: int = 0
    dropped_requests: int = 0


@dataclass
class PlaybackReport:
    fps_target: float
    frame_count: int
    total_elapsed_ms: float
    frame_ticks: list[FrameTickRecord]
    decode_batches: list[DecodeBatchRecord]
    rss_start_mb: float
    rss_end_mb: float
    rss_peak_mb: float
    numpy_snapshots: list[dict[str, object]]
    wall_clock_jitter_ms: list[float]
    instance_switches: list[InstanceSwitchRecord] = field(default_factory=list)
    prefetch_cancel_count: int = 0
    batch_round_trips: list[BatchRoundTripRecord] = field(default_factory=list)
    interactive_decodes: list[InteractiveDecodeRecord] = field(default_factory=list)
    decode_queue: DecodeQueueSnapshot = field(default_factory=DecodeQueueSnapshot)

    def summary(self) -> str:
        """The operator-facing report; each section is appended in a fixed order."""
        lines: list[str] = ["=" * 72, "  PLAYBACK DIAGNOSTICS REPORT", "=" * 72]
        lines.extend(self._header_lines())
        lines.extend(self._frame_timing_lines())
        lines.extend(self._queue_lines())
        lines.extend(self._jitter_lines())
        lines.extend(self._decode_batch_lines())
        lines.extend(self._batch_round_trip_lines())
        lines.extend(self._interactive_decode_lines())
        lines.extend(self._buffer_lines())
        lines.extend(self._memory_lines())
        lines.extend(self._instance_switch_lines())
        if self.prefetch_cancel_count:
            lines.extend(["", f"  Prefetch cancellations: {self.prefetch_cancel_count}"])
        lines.extend(self._phase_lines())
        lines.append("=" * 72)
        return "\n".join(lines)

    def _header_lines(self) -> list[str]:
        """Overall targets and the achieved rate, when elapsed time is known."""

        lines: list[str] = [
            f"  Target FPS:     {self.fps_target:.1f}",
            f"  Total frames:   {self.frame_count}",
            f"  Total elapsed:  {self.total_elapsed_ms:.1f} ms",
        ]
        if self.total_elapsed_ms > 0:
            actual_fps = self.frame_count / (self.total_elapsed_ms / 1000.0)
            lines.append(f"  Actual FPS:     {actual_fps:.1f}")
            lines.append(f"  FPS deficit:    {self.fps_target - actual_fps:+.1f}")
        return lines

    def _frame_timing_lines(self) -> list[str]:
        """Tick deltas against the target interval; empty until there are two ticks."""
        if not self.frame_ticks:
            return []
        deltas = [tick.elapsed_ms for tick in self.frame_ticks[1:]]
        if not deltas:
            return []
        avg_ms = sum(deltas) / len(deltas)
        target_ms = 1000.0 / self.fps_target if self.fps_target > 0 else 33.3
        overdue = sum(1 for delta in deltas if delta > target_ms * 1.5)
        return [
            "",
            "  Frame tick timing:",
            f"    avg:  {avg_ms:.2f} ms",
            f"    min:  {min(deltas):.2f} ms",
            f"    max:  {max(deltas):.2f} ms",
            f"    target: {target_ms:.2f} ms",
            f"    overdue (>1.5x): {overdue}/{len(deltas)} ({100 * overdue / len(deltas):.1f}%)",
        ]

    def _queue_lines(self) -> list[str]:
        """Only worth printing when a prefetch invalidation actually parked or dropped work."""
        queue = self.decode_queue
        if not queue.parked_requests and not queue.dropped_requests:
            return []
        return [
            "",
            "  Decode queue (last prefetch invalidation):",
            f"    parked: {queue.parked_requests} request(s), {queue.parked_frames} frame(s)",
            f"    pending: {queue.pending_bytes / 1e6:.1f} MB, dropped: {queue.dropped_requests}",
        ]

    def _jitter_lines(self) -> list[str]:
        if not self.wall_clock_jitter_ms:
            return []
        jitter = self.wall_clock_jitter_ms
        return [
            "",
            "  Wall-clock jitter (interval delta vs target):",
            f"    avg:  {sum(jitter) / len(jitter):+.2f} ms",
            f"    max:  {max(jitter):+.2f} ms",
        ]

    def _decode_batch_lines(self) -> list[str]:
        """Worker-side decode cost; amplification needs frames-shown, so it can be absent."""
        if not self.decode_batches:
            return []
        total_decoded = sum(batch.count for batch in self.decode_batches)
        total_decode_ms = sum(batch.elapsed_ms for batch in self.decode_batches)
        avg_batch_ms = total_decode_ms / len(self.decode_batches)
        avg_per_frame = total_decode_ms / total_decoded if total_decoded else 0
        lines: list[str] = [
            "",
            "  Decode batches:",
            f"    batches:       {len(self.decode_batches)}",
            f"    total decoded: {total_decoded}",
            f"    total decode:  {total_decode_ms:.1f} ms",
            f"    avg batch:     {avg_batch_ms:.1f} ms",
            f"    avg per frame: {avg_per_frame:.2f} ms",
            f"    throughput:    {1000.0 / avg_per_frame:.0f} frames/sec"
            if avg_per_frame > 0
            else "    throughput:    inf",
        ]
        # A cache miss is a decode, not a displayed frame.
        shown = sum(1 for tick in self.frame_ticks if tick.phase != "cache_miss")
        if shown:
            lines.append(f"    frames shown:  {shown}")
            lines.append(f"    decode amplification: {total_decoded / shown:.2f} decoded per frame shown")
        return lines

    def _batch_round_trip_lines(self) -> list[str]:
        """Prefetch submit -> frames cached on the UI thread (background pipeline health)."""
        if not self.batch_round_trips:
            return []
        elapsed = sorted(record.elapsed_ms for record in self.batch_round_trips)
        p95 = elapsed[max(0, int(len(elapsed) * 0.95) - 1)]
        return [
            "",
            "  Batch round trip (submit -> cached on the UI thread):",
            f"    runs:          {len(elapsed)}",
            f"    frames:        {sum(record.count for record in self.batch_round_trips)}",
            f"    avg:           {sum(elapsed) / len(elapsed):.1f} ms",
            f"    p95:           {p95:.1f} ms",
            f"    max:           {elapsed[-1]:.1f} ms",
        ]

    def _interactive_decode_lines(self) -> list[str]:
        """Scroll-target submit -> published (#553): the latency the user actually feels."""
        if not self.interactive_decodes:
            return []
        elapsed = sorted(record.elapsed_ms for record in self.interactive_decodes)
        p95 = elapsed[max(0, int(len(elapsed) * 0.95) - 1)]
        return [
            "",
            "  Interactive decode round trip (scroll target submit -> published):",
            f"    targets:       {len(elapsed)}",
            f"    avg:           {sum(elapsed) / len(elapsed):.1f} ms",
            f"    p95:           {p95:.1f} ms",
            f"    max:           {elapsed[-1]:.1f} ms",
        ]

    def _buffer_lines(self) -> list[str]:
        """Decoded frames ahead of the playhead, in frames and (when known) seconds."""
        buffered = [tick for tick in self.frame_ticks if tick.buffered_frames >= 0]
        if not buffered:
            return []
        ahead = [tick.buffered_frames for tick in buffered]
        secs = [tick.buffer_seconds for tick in buffered if tick.buffer_seconds >= 0]
        suffix = f" ({sum(secs) / len(secs):.2f} s)" if secs else ""
        return [
            "",
            "  Playback buffer (decoded frames ahead of the playhead):",
            f"    avg:           {sum(ahead) / len(ahead):.1f} frames{suffix}",
            f"    min:           {min(ahead)} frames" + (f" ({min(secs):.2f} s)" if secs else ""),
            f"    empty at tick: {sum(1 for count in ahead if count == 0)}/{len(ahead)}",
        ]

    def _memory_lines(self) -> list[str]:
        lines = [
            "",
            "  Memory:",
            f"    RSS start:  {self.rss_start_mb:.1f} MB",
            f"    RSS end:    {self.rss_end_mb:.1f} MB",
            f"    RSS peak:   {self.rss_peak_mb:.1f} MB",
            f"    RSS delta:  {self.rss_end_mb - self.rss_start_mb:+.1f} MB",
        ]
        if not self.numpy_snapshots:
            return lines
        last = self.numpy_snapshots[-1]
        lines.append(f"    numpy arrays:  {last.get('array_count', '?')}")
        lines.append(f"    numpy total:   {last.get('total_mb', 0):.1f} MB")
        by_dtype = last.get("by_dtype")
        if isinstance(by_dtype, dict):
            for dtype, nbytes in sorted(by_dtype.items(), key=lambda item: -float(item[1])):
                lines.append(f"      {dtype}: {float(nbytes) / 1e6:.1f} MB")
        return lines

    def _instance_switch_lines(self) -> list[str]:
        if not self.instance_switches:
            return []
        lines = ["", "  Instance switches:"]
        for record in self.instance_switches:
            lines.append(
                f"    {record.timestamp:.3f}: {record.elapsed_ms:.1f} ms  "
                f"rss {record.rss_before_mb:.1f}→{record.rss_after_mb:.1f} MB  "
                f"(delta {record.rss_after_mb - record.rss_before_mb:+.1f})  "
                f"prefetch_cancelled={record.prefetch_cancelled}"
            )
        return lines

    def _phase_lines(self) -> list[str]:
        phases: dict[str, int] = {}
        for tick in self.frame_ticks:
            phases[tick.phase] = phases.get(tick.phase, 0) + 1
        if not phases:
            return []
        return ["", "  Tick phases:"] + [
            f"    {phase}: {count}" for phase, count in sorted(phases.items(), key=lambda item: -item[1])
        ]


class PlaybackDiagnostics:
    """Collects per-frame and per-batch timing for playback bottleneck analysis."""

    def __init__(self) -> None:
        self._active = False
        self._fps_target: float = 30.0
        self._frame_count: int = 0
        self._ticks: list[FrameTickRecord] = []
        self._decode_batches: list[DecodeBatchRecord] = []
        self._round_trips: list[BatchRoundTripRecord] = []
        self._interactive_decodes: list[InteractiveDecodeRecord] = []
        self._numpy_snapshots: list[dict[str, object]] = []
        self._rss_start_mb: float = 0.0
        self._rss_end_mb: float = 0.0
        self._rss_peak_mb: float = 0.0
        self._wall_jitter: list[float] = []
        self._last_tick_time: float = 0.0
        self._target_interval_ms: float = 33.3
        # Instance switch tracking (file open/close)
        self._instance_switches: list[InstanceSwitchRecord] = []
        self._instance_switch_start: float = 0.0
        self._instance_switch_rss_start: float = 0.0
        self._instance_switch_prefetch_cancelled: bool = False
        self._instance_switch_frame_cache_bytes: int = 0
        self._prefetch_cancels: int = 0
        self._decode_queue = DecodeQueueSnapshot()

    @property
    def enabled(self) -> bool:
        return _ENABLED and self._active

    def start(self, *, fps_target: float = 30.0, frame_count: int = 0) -> None:
        if not _ENABLED:
            return
        self._active = True
        self._fps_target = fps_target
        self._frame_count = frame_count
        self._target_interval_ms = 1000.0 / fps_target if fps_target > 0 else 33.3
        self._ticks.clear()
        self._decode_batches.clear()
        self._round_trips.clear()
        self._interactive_decodes.clear()
        self._numpy_snapshots.clear()
        self._wall_jitter.clear()
        self._decode_queue = DecodeQueueSnapshot()
        self._rss_start_mb = _rss_mb()
        self._rss_end_mb = self._rss_start_mb
        self._rss_peak_mb = self._rss_start_mb
        self._last_tick_time = time.perf_counter()
        self._numpy_snapshots.append(_numpy_memory_report())
        _LOG.info(
            "[PLAYBACK_DIAG] start  fps_target=%.1f  frame_count=%d  rss=%.1f MB",
            fps_target,
            frame_count,
            self._rss_start_mb,
        )

    def on_frame_tick(
        self,
        frame_index: int,
        *,
        phase: str = "ok",
        buffered_frames: int | None = None,
        frame_time_ms: float | None = None,
    ) -> None:
        if not self.enabled:
            return
        now = time.perf_counter()
        elapsed_ms = (now - self._last_tick_time) * 1000.0 if self._last_tick_time > 0 else 0.0
        self._last_tick_time = now

        jitter_ms = elapsed_ms - self._target_interval_ms
        self._wall_jitter.append(jitter_ms)

        rss = _rss_mb()
        self._rss_end_mb = rss
        if rss > self._rss_peak_mb:
            self._rss_peak_mb = rss

        buffer_seconds = -1.0
        if buffered_frames is not None and buffered_frames >= 0 and frame_time_ms:
            buffer_seconds = buffered_frames * frame_time_ms / 1000.0
        tick = FrameTickRecord(
            frame_index=frame_index,
            timestamp=now,
            phase=phase,
            elapsed_ms=elapsed_ms,
            buffered_frames=-1 if buffered_frames is None else buffered_frames,
            buffer_seconds=buffer_seconds,
        )
        self._ticks.append(tick)

        if frame_index % 30 == 0 and frame_index > 0:
            _LOG.info(
                "[PLAYBACK_DIAG] frame=%d  phase=%s  elapsed=%.1f ms  jitter=%+.1f ms  rss=%.1f MB",
                frame_index,
                phase,
                elapsed_ms,
                jitter_ms,
                rss,
            )

    def on_decode_batch(self, start_idx: int, count: int, elapsed_ms: float) -> None:
        if not self.enabled:
            return
        self._decode_batches.append(DecodeBatchRecord(start_idx=start_idx, count=count, elapsed_ms=elapsed_ms))
        _LOG.info(
            "[PLAYBACK_DIAG] decode_batch  start=%d  count=%d  elapsed=%.1f ms  throughput=%.0f fps",
            start_idx,
            count,
            elapsed_ms,
            1000.0 * count / elapsed_ms if elapsed_ms > 0 else 0,
        )

    def on_batch_round_trip(self, start_idx: int, count: int, elapsed_ms: float) -> None:
        """One prefetch run measured submit -> cached on the UI thread (see the record)."""
        if not self.enabled:
            return
        self._round_trips.append(BatchRoundTripRecord(start_idx=start_idx, count=count, elapsed_ms=elapsed_ms))
        _LOG.info(
            "[PLAYBACK_DIAG] batch_round_trip  start=%d  count=%d  elapsed=%.1f ms",
            start_idx,
            count,
            elapsed_ms,
        )

    def on_interactive_decode(self, frame_index: int, elapsed_ms: float) -> None:
        """One scroll-target decode measured submit -> published on the UI thread (#553).

        Called only for targets that actually reached the screen: a superseded target was
        cancelled, and counting it would blur the latency the user can still feel.
        """
        if not self.enabled:
            return
        self._interactive_decodes.append(InteractiveDecodeRecord(frame_index=frame_index, elapsed_ms=elapsed_ms))
        _LOG.info(
            "[PLAYBACK_DIAG] interactive_decode  frame=%d  elapsed=%.1f ms",
            frame_index,
            elapsed_ms,
        )

    def snapshot_memory(self) -> None:
        """Take a numpy memory snapshot (call periodically)."""
        if not self.enabled:
            return
        self._numpy_snapshots.append(_numpy_memory_report())

    def on_instance_switch_start(
        self,
        *,
        prefetch_cancelled: bool = False,
        frame_cache_bytes: int = 0,
    ) -> None:
        """Called at start of load_instance() -- before release_stale_sessions + open()."""
        if not self.enabled:
            return
        self._instance_switch_start = time.perf_counter()
        self._instance_switch_rss_start = _rss_mb()
        self._instance_switch_prefetch_cancelled = prefetch_cancelled
        self._instance_switch_frame_cache_bytes = frame_cache_bytes
        _LOG.info(
            "[PLAYBACK_DIAG] instance_switch START  rss=%.1f MB  prefetch_cancelled=%s",
            self._instance_switch_rss_start,
            prefetch_cancelled,
        )

    def on_instance_switch_end(self) -> InstanceSwitchRecord | None:
        """Called after DicomSession.open() + decode_first_frame() completes."""
        if not self.enabled or self._instance_switch_start == 0.0:
            return None
        elapsed = (time.perf_counter() - self._instance_switch_start) * 1000.0
        record = InstanceSwitchRecord(
            timestamp=time.time(),
            rss_before_mb=self._instance_switch_rss_start,
            rss_after_mb=_rss_mb(),
            elapsed_ms=elapsed,
            prefetch_cancelled=self._instance_switch_prefetch_cancelled,
            frame_cache_bytes=self._instance_switch_frame_cache_bytes,
        )
        self._instance_switches.append(record)
        self._rss_peak_mb = max(self._rss_peak_mb, record.rss_after_mb)
        self._instance_switch_start = 0.0
        _LOG.info(
            "[PLAYBACK_DIAG] instance_switch END  elapsed=%.1f ms  rss_delta=%+.1f MB  cancels=%d",
            elapsed,
            record.rss_after_mb - record.rss_before_mb,
            self._prefetch_cancels,
        )
        return record

    def on_prefetch_cancel(self, *, reason: str = "file_switch", queue_stats: object | None = None) -> None:
        """Called when FrameLoaderWorker prefetch is cancelled; records queue pressure."""
        if not self.enabled:
            return
        self._prefetch_cancels += 1
        if queue_stats is not None:
            self._decode_queue = DecodeQueueSnapshot(
                parked_requests=int(getattr(queue_stats, "parked_requests", 0)),
                parked_frames=int(getattr(queue_stats, "parked_frames", 0)),
                pending_bytes=int(getattr(queue_stats, "pending_bytes", 0)),
                dropped_requests=int(getattr(queue_stats, "dropped_requests", 0)),
            )
        _LOG.info(
            "[PLAYBACK_DIAG] prefetch_cancelled reason=%s count=%d queue=%d pending=%.1f MB",
            reason,
            self._prefetch_cancels,
            self._decode_queue.parked_requests,
            self._decode_queue.pending_bytes / 1e6,
        )

    def stop(self) -> PlaybackReport:
        if not self._active:
            return PlaybackReport(
                fps_target=0,
                frame_count=0,
                total_elapsed_ms=0,
                frame_ticks=[],
                decode_batches=[],
                rss_start_mb=0,
                rss_end_mb=0,
                rss_peak_mb=0,
                numpy_snapshots=[],
                wall_clock_jitter_ms=[],
                instance_switches=[],
                prefetch_cancel_count=0,
                batch_round_trips=[],
                interactive_decodes=[],
                decode_queue=DecodeQueueSnapshot(),
            )
        self._rss_end_mb = _rss_mb()
        total_ms = sum(t.elapsed_ms for t in self._ticks) if self._ticks else 0.0
        report = PlaybackReport(
            fps_target=self._fps_target,
            frame_count=self._frame_count,
            total_elapsed_ms=total_ms,
            frame_ticks=list(self._ticks),
            decode_batches=list(self._decode_batches),
            rss_start_mb=self._rss_start_mb,
            rss_end_mb=self._rss_end_mb,
            rss_peak_mb=self._rss_peak_mb,
            numpy_snapshots=list(self._numpy_snapshots),
            wall_clock_jitter_ms=list(self._wall_jitter),
            instance_switches=list(self._instance_switches),
            prefetch_cancel_count=self._prefetch_cancels,
            batch_round_trips=list(self._round_trips),
            interactive_decodes=list(self._interactive_decodes),
            decode_queue=self._decode_queue,
        )
        _LOG.info("\n%s", report.summary())
        self._active = False
        return report


# Module-level singleton
diagnostics = PlaybackDiagnostics()
