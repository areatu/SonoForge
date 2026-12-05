"""Segment request + neighbor fusion seams extracted from ``AppController`` (seam 149)."""

from echo_personal_tool.application.controller import auto_segment as seam


def test_auto_segment_exposes_every_seam_function():
    for name in (
        "request_auto_segment",
        "request_la_auto_segment",
        "request_la_assist_for_manual",
        "queue_neighbor_segment",
        "on_neighbor_frame_loaded",
    ):
        assert hasattr(seam, name), name
        assert callable(getattr(seam, name)), name


def test_segment_signatures_accept_resolved_worker_classes():
    assert "onnx_worker_cls" in seam.request_auto_segment.__code__.co_varnames
    assert "onnx_worker_cls" in seam.request_la_auto_segment.__code__.co_varnames
    assert "onnx_worker_cls" in seam.request_la_assist_for_manual.__code__.co_varnames
    assert "onnx_worker_cls" in seam.on_neighbor_frame_loaded.__code__.co_varnames
    assert "frame_loader_worker_cls" in seam.queue_neighbor_segment.__code__.co_varnames
