"""Background detection of systole/diastole for the active cine clip.

The worker owns all file I/O; the pure :mod:`cine_phase_timeline` module owns the
algorithm.  Frames are spatially reduced to at most 96x96 *before* they leave
the worker (temporal resolution is preserved), so a 120-frame HD cine costs a
few megabytes instead of a second full copy in the UI thread.

Results carry ``(instance_uid, generation)``: MainWindow discards a late result
from a clip the user has already left.
"""

from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QObject, QRunnable, Signal, Slot

from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure

logger = logging.getLogger(__name__)

_MAX_SPATIAL_SIZE = 96
_MIN_FRAMES = 4

FAILURE_NO_FRAMES = "no_frames"
FAILURE_UNEXPECTED = "unexpected"


class CinePhaseSignals(QObject):
    finished = Signal(object, str, int)  # PhaseTimeline, instance uid, generation
    failed = Signal(str, str, int)  # stable failure code, instance uid, generation


class CinePhaseWorker(QRunnable):
    """Build a :class:`PhaseTimeline` for one DICOM/MP4 instance off the UI thread."""

    def __init__(
        self,
        *,
        source_path: Path,
        media_format: str,
        frame_time_ms: float | None,
        n_frames: int,
        instance_uid: str,
        generation: int,
    ) -> None:
        super().__init__()
        self._source_path = Path(source_path)
        self._media_format = str(media_format or "dicom")
        self._frame_time_ms = float(frame_time_ms) if frame_time_ms and frame_time_ms > 0 else None
        self._n_frames = max(0, int(n_frames))
        self._instance_uid = str(instance_uid)
        self._generation = int(generation)
        self._video_frame_time_ms: float | None = None
        #: R-peaks burned into the pixels, extracted while the full-resolution
        #: frames are in hand (a downsampled thumbnail loses the thin line).
        self._burned_peaks: np.ndarray | None = None
        #: А.5: the located strip (full-resolution geometry); its band is
        #: subtracted from the image signals so a flickering strip cannot be
        #: read as rhythm.  Locating carries no rhythm gates — the mask fires
        #: even when the trace is unreadable.
        self._burned_strip: object | None = None
        #: Full-resolution frame dimensions the strip geometry refers to.
        self._raw_shape: tuple[int, int] | None = None
        self.signals = CinePhaseSignals()
        self.setAutoDelete(True)

    @Slot()
    def run(self) -> None:
        from echo_personal_tool.domain.services.cine_phase_timeline import build_phase_timeline

        try:
            frames = self._load_frames()
            if frames is None or frames.shape[0] < _MIN_FRAMES:
                self.signals.failed.emit(FAILURE_NO_FRAMES, self._instance_uid, self._generation)
                return
            r_peaks, confidence = self._read_ecg_r_peaks()
            # No waveform in the header: fall back to a green ECG trace burned
            # into the pixels (Samsung/GE clips carry one).  Burned peaks ride
            # through their own parameter — build_phase_timeline trusts them
            # only explicitly, never by scanning frames on its own.
            burned = False
            if (
                (r_peaks is None or len(r_peaks) < 2)
                and self._burned_peaks is not None
                and len(self._burned_peaks) >= 2
            ):
                r_peaks = self._burned_peaks
                confidence = 0.6
                burned = True
            # The decoded clip is authoritative: a mismatched DICOM header must
            # not silently stretch the annotation onto non-existent frames.
            timeline = build_phase_timeline(
                n_frames=int(frames.shape[0]),
                frame_time_ms=self._frame_time_ms or self._video_frame_time_ms,
                frames=frames,
                ecg_r_peaks_ms=None if burned else r_peaks,
                ecg_confidence=confidence,
                burned_ecg_r_peaks_ms=r_peaks if burned else None,
                exclude_mask=self._downscaled_strip_mask(frames),
            )
            self.signals.finished.emit(timeline, self._instance_uid, self._generation)
        except Exception as exc:  # one stable code reaches the UI  # noqa: BLE001
            log_boundary_failure(logger, "cine_phase.detect", exc, code="unexpected")
            self.signals.failed.emit(FAILURE_UNEXPECTED, self._instance_uid, self._generation)

    # ── I/O ─────────────────────────────────────────────────────────
    def _load_frames(self) -> np.ndarray | None:
        if self._media_format == "mp4":
            raw = self._load_from_mp4()
        else:
            raw = self._load_from_dicom()
        if not raw:
            return None
        self._burned_peaks = self._extract_burned_ecg(raw)
        first = np.asarray(raw[0])
        self._raw_shape = (int(first.shape[0]), int(first.shape[1]))
        self._burned_strip = self._extract_burned_strip(raw)
        return self._downsample(raw)

    def _extract_burned_strip(self, raw: list) -> object | None:
        """Locate the vendor ECG strip on the full-resolution color frames."""
        from echo_personal_tool.domain.services.burned_ecg_mask import (
            BurnedEcgStrip,
            detect_burned_ecg_strip,
            get_burned_ecg_override,
        )

        if get_burned_ecg_override() == "off":
            return None
        try:
            strip = detect_burned_ecg_strip(raw)
        except (TypeError, ValueError) as exc:
            # A malformed decoded frame list (ragged shapes) — the mask is
            # optional evidence, the clip itself still plays.
            log_boundary_failure(logger, "cine_phase.strip", exc, code="source", level=logging.DEBUG)
            return None
        assert isinstance(strip, BurnedEcgStrip | None)
        return strip

    def _downscaled_strip_mask(self, frames: np.ndarray) -> np.ndarray | None:
        """The strip band scaled to the downsampled stack the signals read."""
        from echo_personal_tool.domain.services.burned_ecg_mask import BurnedEcgStrip

        strip = self._burned_strip
        if not isinstance(strip, BurnedEcgStrip) or frames is None or frames.ndim < 3:
            return None
        first = np.asarray(frames[0])
        height, width = int(first.shape[0]), int(first.shape[1])
        raw_first = np.asarray(self._raw_shape)
        if raw_first.size < 2 or height <= 0 or width <= 0:
            return None
        factor = min(float(height) / float(raw_first[0]), float(width) / float(raw_first[1]))
        if factor <= 0 or factor >= 1.0:
            return strip.mask_for((height, width))
        return strip.scaled(factor, (height, width)).mask_for((height, width))

    def _extract_burned_ecg(self, raw: list) -> np.ndarray | None:
        """Green ECG trace from the full-resolution color frames, if any."""
        frame_time = self._frame_time_ms or self._video_frame_time_ms
        if not frame_time or frame_time <= 0:
            return None
        try:
            from echo_personal_tool.domain.services.cine_phase_timeline import burned_ecg_signal

            return burned_ecg_signal(raw, float(frame_time), len(raw))
        except Exception as exc:  # ECG is optional evidence  # noqa: BLE001
            log_boundary_failure(logger, "cine_phase.ecg", exc, code="source", level=logging.DEBUG)
            return None

    def _load_from_mp4(self) -> list[np.ndarray]:
        capture = cv2.VideoCapture(str(self._source_path))
        frames: list[np.ndarray] = []
        try:
            if not capture.isOpened():
                return frames
            fps = capture.get(cv2.CAP_PROP_FPS)
            if np.isfinite(fps) and 5 <= fps <= 240:
                self._video_frame_time_ms = 1000.0 / float(fps)
            while len(frames) < max(600, self._n_frames * 2):  # safety bound
                ok, bgr = capture.read()
                if not ok or bgr is None:
                    break
                frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        finally:
            capture.release()
        return frames

    def _load_from_dicom(self) -> list[np.ndarray]:
        from echo_personal_tool.infrastructure.dicom_session import get_thread_dicom_session

        session = get_thread_dicom_session(self._source_path)
        session.open(self._source_path)
        try:
            decoded = session.decode_all_frames()
        finally:
            session.release_heavy()
        frames: list[np.ndarray] = []
        for frame in decoded:
            arr = np.asarray(frame)
            if arr.ndim == 2:
                frames.append(arr)
            elif arr.ndim == 3 and arr.shape[-1] in (3, 4):
                frames.append(arr[..., :3])
            elif arr.ndim == 3:
                frames.append(arr.mean(axis=0))
            else:
                return []
        return frames

    @staticmethod
    def _downsample(frames: list[np.ndarray]) -> np.ndarray | None:
        first = np.asarray(frames[0])
        height, width = first.shape[:2]
        scale = min(1.0, _MAX_SPATIAL_SIZE / max(1, height, width))
        out_h, out_w = max(4, int(height * scale)), max(4, int(width * scale))
        color = first.ndim == 3
        result = np.empty((len(frames), out_h, out_w, 3) if color else (len(frames), out_h, out_w), dtype=np.uint8)
        # Use one intensity scale for the entire clip. Per-frame min/max
        # mapping makes a motionless 12-bit cine with changing gain look like
        # a contracting cavity (and amplifies single-frame noise).
        non_u8 = first.dtype != np.uint8
        if non_u8:
            sampled = frames[:: max(1, len(frames) // 32)]
            samples_small = [cv2.resize(np.asarray(f), (out_w, out_h), interpolation=cv2.INTER_AREA) for f in sampled]
            lo, hi = np.percentile(np.stack(samples_small).astype(np.float32), [1, 99])
            if not np.isfinite(lo + hi) or hi - lo < 1e-6:
                lo, hi = 0.0, 1.0
        for index, frame in enumerate(frames):
            arr = np.asarray(frame)
            if non_u8:
                arr = np.clip((arr.astype(np.float32) - lo) / (hi - lo) * 255.0, 0, 255).astype(np.uint8)
            resized = cv2.resize(arr, (out_w, out_h), interpolation=cv2.INTER_AREA)
            if color and resized.ndim == 2:
                resized = np.repeat(resized[..., None], 3, axis=2)
            result[index] = resized
        return result

    def _read_ecg_r_peaks(self) -> tuple[np.ndarray | None, float]:
        if self._media_format != "dicom":
            return None, 0.0
        from echo_personal_tool.application.dicom_io import read_ecg_waveform
        from echo_personal_tool.domain.services.ecg_rpeak_detector import detect_r_peaks_from_waveform

        try:
            waveform = read_ecg_waveform(self._source_path)
        except Exception as exc:  # ECG is optional evidence  # noqa: BLE001
            log_boundary_failure(logger, "cine_phase.ecg", exc, code="source", level=logging.DEBUG)
            return None, 0.0
        if waveform is None:
            return None, 0.0
        peaks = detect_r_peaks_from_waveform(waveform)
        if peaks is None or len(peaks.r_peak_indices) < 2:
            return None, 0.0
        return np.asarray(peaks.r_peak_times_ms, dtype=np.float64), float(peaks.confidence)
