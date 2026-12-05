"""Worker-free playback / decode seams extracted from ``AppController`` (seam 146)."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from echo_personal_tool.application.controller import playback_callbacks as seam


def test_playback_callbacks_expose_every_seam_function():
    for name in (
        "set_playing",
        "advance_playback",
        "on_state_changed",
        "on_frame_loaded",
        "on_frame_load_failed",
        "on_first_frame_ready",
        "on_scroll_target_loaded",
        "on_dicom_decoded",
        "on_prefetch_batch_loaded",
        "detect_leading_static_from_cache",
        "on_dicom_decode_failed",
        "tune_playback_cache",
    ):
        assert hasattr(seam, name), name
        assert callable(getattr(seam, name)), name


def test_set_playing_forwards_to_state_manager_and_invalidates(monkeypatch):
    monkeypatch.setattr(seam, "_playback_diag", None)
    state = Mock(current_frame_index=0, total_frames=10, is_playing=False)
    state.snapshot = state
    c = SimpleNamespace(
        _current_instance=None,
        _frame_cache=Mock(is_ready=Mock(return_value=False)),
        _invalidate_prefetch=Mock(),
        _startup_buffer_frames=Mock(return_value=0),
        _playback_warmup_pending=False,
        _playback_poll_pending=False,
        _playback_interval_ms=Mock(return_value=30),
        _prefetch_playback_buffer=Mock(),
        _reschedule_playback_timer=Mock(),
        _last_frame_shown_at=0,
        _state_manager=state,
    )

    seam.set_playing(c, True)

    state.set_playing.assert_called_once_with(True)
    c._invalidate_prefetch.assert_called_once()
    c._prefetch_playback_buffer.assert_called_once_with(0)
    c._reschedule_playback_timer.assert_called_once()


def test_detect_leading_static_is_trivial_for_a_single_frame():
    # One frame: range(1, min(1, _LEADING_STATIC_MAX_FRAMES)) is empty, so the
    # scan has nothing to compare and returns 0 after reading frame 0 only.
    frame = np.zeros((8, 8, 3), dtype=np.uint8)
    cache = Mock()
    cache.is_loaded.return_value = True
    cache.get.return_value = frame
    controller = SimpleNamespace(_frame_cache=cache)

    result = seam.detect_leading_static_from_cache(controller, Path("/scan/inst"), 1)

    assert result == 0
    cache.get.assert_called_once_with(0)
