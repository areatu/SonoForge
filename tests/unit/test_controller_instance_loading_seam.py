"""``load_instance`` worker seam extracted from ``AppController`` (seam 148)."""

from echo_personal_tool.application.controller import instance_loading as seam


def test_instance_loading_exposes_load_instance():
    assert hasattr(seam, "load_instance")
    assert callable(seam.load_instance)


def test_load_instance_accepts_resolved_worker_classes():
    # DicomDecodeWorker / VideoDecodeWorker / VideoReader are resolved at the
    # AppController call site and forwarded, preserving the monkeypatch seam.
    code = seam.load_instance.__code__
    for param in ("dicom_decode_worker_cls", "video_decode_worker_cls", "video_reader_cls"):
        assert param in code.co_varnames, param
