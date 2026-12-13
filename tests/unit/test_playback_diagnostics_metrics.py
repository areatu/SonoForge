"""Playback diagnostics as a measuring instrument: what the report actually counts.

The audit (§5, "Измеримость") found the report could not be trusted to size a fix: every
prefetch run was recorded twice as a decode batch, buffer depth was only ever reported in
frames, and frames shown through the skip paths were not counted as shown at all.
"""

from __future__ import annotations

import pytest

from echo_personal_tool.infrastructure import playback_diagnostics as pd
from echo_personal_tool.infrastructure.playback_diagnostics import PlaybackDiagnostics


@pytest.fixture
def diag():
    """A diagnostics collector with monitoring forced on."""
    collector = PlaybackDiagnostics()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(pd, "_ENABLED", True)
        collector.start(fps_target=30.0, frame_count=60)
        yield collector
        collector.stop()


def test_decode_batch_and_round_trip_are_separate_counters(diag) -> None:
    diag.on_decode_batch(0, 5, 20.0)
    diag.on_batch_round_trip(0, 5, 35.0)

    report = diag.stop()

    assert len(report.decode_batches) == 1
    assert report.decode_batches[0].count == 5
    assert report.decode_batches[0].elapsed_ms == 20.0
    assert len(report.batch_round_trips) == 1
    assert report.batch_round_trips[0].elapsed_ms == 35.0

    summary = report.summary()
    assert "total decoded: 5" in summary
    assert "total decoded: 10" not in summary
    assert "Batch round trip" in summary


def test_summary_reports_frames_shown_and_decode_amplification(diag) -> None:
    for i in range(3):
        diag.on_frame_tick(i, phase="cache_hit")
    diag.on_frame_tick(3, phase="cache_miss")
    diag.on_decode_batch(0, 8, 16.0)

    summary = diag.stop().summary()

    # 8 decoded for 3 displayed: the miss tick is not a displayed frame.
    assert "frames shown:  3" in summary
    assert "decode amplification: 2.67 decoded per frame shown" in summary


def test_buffer_depth_is_reported_in_seconds_too(diag) -> None:
    diag.on_frame_tick(1, phase="cache_hit", buffered_frames=5, frame_time_ms=33.3)
    diag.on_frame_tick(2, phase="cache_hit", buffered_frames=15, frame_time_ms=33.3)

    report = diag.stop()
    summary = report.summary()

    assert report.frame_ticks[0].buffer_seconds == pytest.approx(5 * 33.3 / 1000.0)
    assert "Playback buffer" in summary
    assert "avg:           10.0 frames (0.33 s)" in summary
    assert "min:           5 frames (0.17 s)" in summary
    assert "empty at tick: 0/2" in summary


def test_empty_buffer_ticks_are_counted(diag) -> None:
    diag.on_frame_tick(1, phase="cache_hit", buffered_frames=0, frame_time_ms=33.3)
    diag.on_frame_tick(2, phase="cache_miss", buffered_frames=0, frame_time_ms=33.3)

    summary = diag.stop().summary()

    assert "empty at tick: 2/2" in summary


def test_buffer_section_is_absent_without_reports(diag) -> None:
    diag.on_frame_tick(1, phase="cache_hit")

    summary = diag.stop().summary()

    assert "Playback buffer" not in summary
    assert summary  # the report still renders


def test_round_trip_percentile(diag) -> None:
    for i in range(20):
        diag.on_batch_round_trip(i, 4, float(i + 1))

    summary = diag.stop().summary()

    assert "runs:          20" in summary
    assert "frames:        80" in summary
    assert "p95:           19.0 ms" in summary
    assert "max:           20.0 ms" in summary


def test_skip_phases_count_as_displayed_frames(diag) -> None:
    diag.on_frame_tick(1, phase="cache_hit")
    diag.on_frame_tick(3, phase="skip_next")
    diag.on_frame_tick(9, phase="lag_skip")
    diag.on_decode_batch(0, 6, 12.0)

    summary = diag.stop().summary()

    assert "skip_next: 1" in summary
    assert "lag_skip: 1" in summary
    # A skip puts a frame on screen: it is shown, so it belongs in the denominator of the
    # amplification ratio. Before, only cache_hit/cache_miss ticks existed and every
    # displayed skip was invisible in the report.
    assert "frames shown:  3" in summary
    assert "decode amplification: 2.00 decoded per frame shown" in summary


def test_a_new_run_starts_with_empty_counters(diag) -> None:
    diag.on_decode_batch(0, 5, 20.0)
    diag.on_batch_round_trip(0, 5, 35.0)
    diag.stop()

    diag.start(fps_target=30.0, frame_count=60)
    report = diag.stop()

    assert report.decode_batches == []
    assert report.batch_round_trips == []


def test_interactive_decode_round_trip_is_reported_separately(diag) -> None:
    diag.on_batch_round_trip(0, 5, 35.0)
    diag.on_interactive_decode(7, 18.0)
    diag.on_interactive_decode(9, 22.0)

    report = diag.stop()

    assert len(report.interactive_decodes) == 2
    assert report.interactive_decodes[0].frame_index == 7
    assert report.interactive_decodes[1].elapsed_ms == 22.0
    summary = report.summary()
    assert "Interactive decode round trip" in summary
    assert "targets:       2" in summary
    assert "avg:           20.0 ms" in summary
    # The prefetch batch round trip must not bleed into the interactive metric (#553).
    assert "Batch round trip" in summary


def test_a_clean_report_has_no_interactive_section(diag) -> None:
    diag.on_decode_batch(0, 5, 20.0)
    diag.on_batch_round_trip(0, 5, 35.0)

    summary = diag.stop().summary()

    assert "Interactive decode round trip" not in summary


def test_inactive_collector_records_nothing() -> None:
    collector = PlaybackDiagnostics()
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(pd, "_ENABLED", False)
        collector.on_batch_round_trip(0, 5, 35.0)
        collector.on_interactive_decode(3, 12.0)
        collector.on_frame_tick(0, phase="cache_hit", buffered_frames=3, frame_time_ms=33.3)

    assert collector._round_trips == []
    assert collector._interactive_decodes == []
    assert collector._ticks == []


def test_jitter_section_reports_the_maximum_not_the_mean(diag) -> None:
    diag._wall_jitter = [4.0, 30.0, 8.0]  # 4 + 30 + 8 = 42, mean 14 != max 30

    summary = diag.stop().summary()

    assert "max:  +30.00 ms" in summary
    assert "max:  +14.00 ms" not in summary


def test_queue_section_prints_for_dropped_requests_without_parked_ones() -> None:
    report = pd.PlaybackReport(
        fps_target=30.0,
        frame_count=1,
        total_elapsed_ms=33.0,
        frame_ticks=[],
        decode_batches=[],
        rss_start_mb=0.0,
        rss_end_mb=0.0,
        rss_peak_mb=0.0,
        numpy_snapshots=[],
        wall_clock_jitter_ms=[],
        decode_queue=pd.DecodeQueueSnapshot(dropped_requests=2),
    )

    summary = report.summary()

    # Nothing was parked, but two requests were dropped: that still has to be visible.
    assert "Decode queue (last prefetch invalidation):" in summary
    assert "parked: 0 request(s), 0 frame(s)" in summary
    assert "dropped: 2" in summary


def test_overdue_ticks_use_the_1_5x_target_threshold() -> None:
    # 30 fps -> 33.3 ms target, so the overdue boundary is 50 ms.
    ticks = [
        pd.FrameTickRecord(0, 0.0, "cache_hit", 0.0),
        pd.FrameTickRecord(1, 0.033, "cache_hit", 49.0),
        pd.FrameTickRecord(2, 0.066, "cache_hit", 51.0),
    ]
    report = pd.PlaybackReport(
        fps_target=30.0,
        frame_count=3,
        total_elapsed_ms=100.0,
        frame_ticks=ticks,
        decode_batches=[],
        rss_start_mb=0.0,
        rss_end_mb=0.0,
        rss_peak_mb=0.0,
        numpy_snapshots=[],
        wall_clock_jitter_ms=[],
    )

    summary = report.summary()

    assert "overdue (>1.5x): 1/2" in summary, "51 ms is late, 49 ms is not"
