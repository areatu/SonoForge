"""Prefetch / scroll worker seams extracted from ``AppController`` (seam 147)."""

from echo_personal_tool.application.controller import playback_prefetch as seam


def test_playback_prefetch_exposes_every_seam_function():
    for name in (
        "prefetch_leading_scan_frames",
        "request_frame_if_needed",
        "start_scroll_target_load",
        "maybe_start_scroll_neighbors",
        "prefetch_playback_buffer",
    ):
        assert hasattr(seam, name), name
        assert callable(getattr(seam, name)), name


def test_prefetch_signatures_accept_a_resolved_worker_class():
    # The worker class is passed by the delegating AppController method so existing
    # monkeypatch.setattr("...app_controller.FrameLoaderWorker", ...) tests keep working.
    assert "frame_loader_worker_cls" in seam.prefetch_playback_buffer.__code__.co_varnames
    assert "frame_loader_worker_cls" in seam.request_frame_if_needed.__code__.co_varnames
    assert "frame_loader_worker_cls" in seam.start_scroll_target_load.__code__.co_varnames
    assert "frame_loader_worker_cls" in seam.maybe_start_scroll_neighbors.__code__.co_varnames
    assert "frame_loader_worker_cls" in seam.prefetch_leading_scan_frames.__code__.co_varnames
