"""The export workers burn the measurement layer into the frames they write.

The layer itself is tested in ``test_burn_in``; this module pins the *wiring*:
the layer reaches the frames of the exported file, it is applied to the frame
index the caliper belongs to, the privacy mask is applied *after* the layer (so
the de-identification band still covers the header), and an export without the
layer stays a plain pixel copy.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from echo_personal_tool.application.controller.burn_in import source_for
from echo_personal_tool.application.workers.dcm_export_worker import DcmRangeExportWorker
from echo_personal_tool.application.workers.mp4_export_worker import Mp4ExportWorker
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement

pytestmark = pytest.mark.gui


class RecordingLayer:
    """A ``BurnInSource`` stand-in that records which frames it painted."""

    empty = False
    color = False

    def __init__(self, delta: int = 50) -> None:
        self.delta = delta
        self.burned: list[int] = []

    def burn(self, frame: np.ndarray, frame_index: int) -> np.ndarray:
        self.burned.append(frame_index)
        out = np.array(frame, copy=True)
        out[..., :] = np.clip(out.astype(int) + self.delta, 0, 255).astype(np.uint8)
        return out


class RecordingMask:
    def __init__(self) -> None:
        self.seen: list[np.ndarray] = []

    def __call__(self, frame: np.ndarray) -> np.ndarray:
        self.seen.append(frame)
        out = np.array(frame, copy=True)
        out[..., :] = 0
        return out


# ── MP4 worker ────────────────────────────────────────────────────


def test_missing_layer_leaves_the_mp4_frame_untouched() -> None:
    worker = Mp4ExportWorker(Path("/a.dcm"), "/o.mp4", "dicom")
    frame = np.full((40, 60), 120, dtype=np.uint8)
    assert np.array_equal(worker._writer_frame(frame, 0), cv2_gray_to_bgr(frame))


def test_the_mp4_worker_burns_the_layer_of_the_exact_frame() -> None:
    layer = RecordingLayer()
    worker = Mp4ExportWorker(Path("/a.dcm"), "/o.mp4", "dicom", burn_layer=layer)
    frame = np.full((40, 60), 120, dtype=np.uint8)
    worker._writer_frame(frame, 7)
    assert layer.burned == [7]


def test_the_mp4_worker_masks_after_burning_so_the_header_band_stays_covered() -> None:
    """Order is the viewer's: layer first, mask last — the band always wins."""
    layer = RecordingLayer()
    mask = RecordingMask()
    worker = Mp4ExportWorker(Path("/a.dcm"), "/o.mp4", "dicom", mask=mask, burn_layer=layer)
    frame = np.full((40, 60), 120, dtype=np.uint8)
    out = worker._writer_frame(frame, 2)
    assert layer.burned == [2]
    assert mask.seen and np.array_equal(mask.seen[0], np.clip(frame.astype(int) + 50, 0, 255).astype(np.uint8))
    assert out.max() == 0  # the mask ran last and covered everything


def test_a_layer_really_lands_on_a_dicom_mp4_frame() -> None:
    """End to end through the real renderer, not a stand-in."""
    layer = source_for(
        measurements=[
            LinearMeasurement(
                "GB-L", 190.0, 45.0, frame_index=3, start=(10.0, 20.0), end=(50.0, 20.0)
            )
        ],
        color=True,
    )
    worker = Mp4ExportWorker(Path("/a.dcm"), "/o.mp4", "dicom", burn_layer=layer)
    plain = np.full((40, 60), 100, dtype=np.uint8)
    burned = worker._writer_frame(plain, 3)
    untouched = worker._writer_frame(plain, 4)  # a frame without a caliper
    assert not np.array_equal(burned, cv2_gray_to_bgr(plain))
    assert np.array_equal(untouched, cv2_gray_to_bgr(plain))


# ── DICOM worker ──────────────────────────────────────────────────


def test_the_dicom_worker_asks_the_layer_for_each_absolute_frame_index(monkeypatch, tmp_path) -> None:
    """A range export keeps the frames' own indices: frame 5 is still frame 5."""
    layer = RecordingLayer(delta=0)
    written = _run_dcm_worker(monkeypatch, tmp_path, layer=layer, frame_range=(4, 6))
    assert layer.burned == [4, 5, 6]
    assert written.shape[0] == 3


def test_the_dicom_worker_without_a_layer_keeps_the_source_pixels(monkeypatch, tmp_path) -> None:
    written = _run_dcm_worker(monkeypatch, tmp_path, layer=None, frame_range=(0, 1))
    assert np.array_equal(written, np.stack([np.full((20, 30), 7), np.full((20, 30), 7)]))


def test_the_dicom_worker_writes_the_burned_pixels(monkeypatch, tmp_path) -> None:
    authored = source_for(
        measurements=[
            LinearMeasurement(
                "GB-L", 190.0, 45.0, frame_index=0, start=(2.0, 10.0), end=(25.0, 10.0)
            )
        ]
    )
    written = _run_dcm_worker(monkeypatch, tmp_path, layer=authored, frame_range=(0, 0))
    assert written.dtype == np.uint8
    assert int(written[0, 10, 15]) != 7


# ── helpers ───────────────────────────────────────────────────────


def cv2_gray_to_bgr(frame: np.ndarray) -> np.ndarray:
    import cv2

    return cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)


def _run_dcm_worker(monkeypatch, tmp_path, *, layer, frame_range):
    """Run the real ``_export_frames`` with a fake session and a fake writer.

    The writer captures the array the worker hands to the encoder — that array
    *is* the content of the exported file, and the point of these tests.
    """
    import echo_personal_tool.application.workers.dcm_export_worker as module

    captured: dict = {}

    class FakeSession:
        frame_count = 10

        def open(self, path) -> None:
            module_session_open.append(path)

        def decode_frames(self, indices):
            return {index: np.full((20, 30), 7, dtype=np.uint16) for index in indices}

        def release_heavy(self) -> None:
            pass

    module_session_open: list = []
    monkeypatch.setattr(
        "echo_personal_tool.infrastructure.dicom_session.get_thread_dicom_session",
        lambda path: FakeSession(),
    )
    monkeypatch.setattr(module.pydicom, "dcmread", lambda *_a, **_k: _blank_dataset())

    worker = DcmRangeExportWorker(
        source_path=tmp_path / "in.dcm",
        dest_path=tmp_path / "out.dcm",
        frame_range=frame_range,
        burn_layer=layer,
    )

    def capture(ds, frames):
        captured["frames"] = frames

    worker._write_compressed = capture  # type: ignore[method-assign]
    worker.signals = SimpleNamespace(
        progress=SimpleNamespace(emit=lambda *_a: None),
        finished=SimpleNamespace(emit=lambda *_a: None),
        failed=SimpleNamespace(emit=lambda *_a: None),
    )
    worker._export_frames()
    return captured["frames"]


def _blank_dataset():
    import pydicom

    ds = pydicom.Dataset()
    ds.file_meta = pydicom.dataset.FileMetaDataset()
    ds.SOPInstanceUID = "1.2.3"
    return ds


def test_an_mp4_source_keeps_the_cyan_layer_after_the_bgr_round_trip() -> None:
    """A frame read from an MP4 arrives BGR; the drawn cyan must not become orange."""
    authored = source_for(
        measurements=[
            LinearMeasurement(
                "GB-L", 40.0, 45.0, frame_index=0, start=(20.0, 20.0), end=(60.0, 20.0)
            )
        ],
        color=True,
    )
    worker = Mp4ExportWorker(Path("/a.mp4"), "/o.mp4", "mp4", burn_layer=authored)
    import cv2

    rgb = np.full((40, 80, 3), 110, dtype=np.uint8)
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    out = worker._writer_frame(bgr, 0, source_is_bgr=True)
    blue, green, red = (int(channel) for channel in out[20, 40])
    assert red > 60 and green > 180 and blue > 200, (red, green, blue)
