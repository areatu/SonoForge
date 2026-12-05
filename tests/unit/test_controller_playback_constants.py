"""Shared playback constants / diagnostics re-homed from ``AppController`` (seam 146)."""

from echo_personal_tool.application.controller import playback_constants as const


def test_small_cine_threshold_is_60():
    assert const._SMALL_CINE_MAX_FRAMES == 60


def test_leading_static_defaults():
    assert const._LEADING_STATIC_MAX_FRAMES == 16
    assert const._LEADING_STATIC_STRIDE == 4
    assert const._LEADING_STATIC_DIFF_THRESHOLD == 1.0


def test_cache_warn_budget_factor_is_above_one():
    assert const._CACHE_WARN_BUDGET_FACTOR > 1.0


def test_video_metadata_message_is_safe_and_stable():
    assert const.VIDEO_METADATA_FAILURE_MESSAGE == "Video metadata unavailable"


def test_freeze_diag_is_boolean():
    assert isinstance(const._FREEZE_DIAG, bool)


def test_playback_diag_is_resolved_or_none():
    assert const._playback_diag is None or hasattr(const._playback_diag, "start")
