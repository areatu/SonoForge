"""Playback / decode seams extracted from AppController (seam 149).

Each function takes the controller as ``self: Any`` and mutates it in place; the
thin ``AppController`` methods are delegates that forward with the original
signatures. Worker classes are passed by the caller so existing
``monkeypatch.setattr('...app_controller.*Worker', ...)`` tests keep working.
"""

from __future__ import annotations

import logging
from functools import partial
from pathlib import Path
from typing import Any

import numpy as np
from PySide6.QtCore import Qt

from echo_personal_tool.application.composition import fusion_jobs_of, segmenter_for_view
from echo_personal_tool.application.decode_gate import DecodePriority
from echo_personal_tool.application.fusion_delivery import begin_assist_request
from echo_personal_tool.application.fusion_jobs import FusionTicket
from echo_personal_tool.application.segmentation_delivery import connect_segmentation
from echo_personal_tool.application.workers.frame_loader_worker import FrameLoaderWorker
from echo_personal_tool.application.workers.onnx_worker import OnnxWorker
from echo_personal_tool.domain.services.segment_roi import echonet_crop_mode_for_media
from echo_personal_tool.infrastructure.i18n import tr

logger = logging.getLogger(__name__)


# ── seam 149: request_auto_segment ───────────────────────────────
def request_auto_segment(
    self: Any,
    *,
    phase: str | None = None,
    view: str | None = None,
    chamber: str | None = None,
    onnx_worker_cls: type = OnnxWorker,
) -> None:
    if self._segment_in_progress:
        self.status_message.emit(tr("status.segmentation_in_progress"))
        return

    state = self._state_manager.snapshot
    if state.is_playing:
        self.status_message.emit(tr("status.pause_before_segmentation"))
        return

    phase = phase or self._auto_segment_phase
    view = view or self._auto_segment_view
    chamber = chamber or self._auto_segment_chamber
    if phase is None or phase not in {"ED", "ES"}:
        self.status_message.emit(tr("status.auto_segmentation_select_phase"))
        return
    view_norm = (view or "").upper()
    if view_norm not in {"A4C", "A2C"}:
        self.status_message.emit(tr("app.segmentation_unavailable"))
        return
    if self._current_frame_pixels is None or self._loaded_frame_index != state.current_frame_index:
        self.status_message.emit(tr("status.frame_not_loaded"))
        return
    if not segmenter_for_view(self, view_norm, self._segmenter).is_available():
        self.status_message.emit(tr("app.segmentation_unavailable"))
        return

    frame = np.ascontiguousarray(self._current_frame_pixels).copy()
    original_shape = (int(frame.shape[0]), int(frame.shape[1]))
    instance_path = self._current_instance.path if self._current_instance is not None else None
    media_format = self._current_instance.media_format if self._current_instance is not None else "dicom"
    frame_index = state.current_frame_index
    roi_xyxy = self._resolve_segment_roi_bounds(frame, instance_path, media_format=media_format, phase=phase)
    self._last_segment_roi_xyxy = roi_xyxy
    crop_mode = echonet_crop_mode_for_media(media_format)

    if media_format != "dicom" and frame.ndim == 3 and frame.shape[2] == 3:
        gray = np.mean(frame[..., :3], axis=2).astype(np.uint8)
        frame = np.stack([gray, gray, gray], axis=-1)  # grayscale → 3ch for ONNX

    self._segment_in_progress = True
    manifest_sec = "a2c_inference" if view_norm == "A2C" else "inference"
    worker = onnx_worker_cls(frame, roi_xyxy=roi_xyxy, crop_mode=crop_mode, manifest_section=manifest_sec, parent=self)
    connect_segmentation(
        self,
        worker,
        partial(self._on_auto_segment_finished, phase, view, chamber, instance_path, frame_index, original_shape),
        partial(self._on_auto_segment_failed, instance_path, frame_index),
        partial(self._on_auto_segment_timed_out, instance_path, frame_index),
    )


# ── seam 149: request_la_auto_segment ───────────────────────────────
def request_la_auto_segment(self: Any, onnx_worker_cls: type = OnnxWorker) -> None:
    """Request LA auto-segmentation on the current A4C ES frame."""
    logger.debug("[LA-APP] request_la_auto_segment called")

    if self._segment_in_progress:
        self.status_message.emit(tr("status.segmentation_in_progress"))
        return

    state = self._state_manager.snapshot
    if state.is_playing:
        self.status_message.emit(tr("status.pause_before_segmentation"))
        return

    if self._current_frame_pixels is None or self._loaded_frame_index != state.current_frame_index:
        self.status_message.emit(tr("status.frame_not_loaded"))
        return

    # LA auto is A4C ES only
    view = "A4C"
    phase = "ES"
    chamber = "LA"

    if not self._la_segmenter_available():
        self.status_message.emit(tr("app.segmentation_unavailable"))
        return

    frame = np.ascontiguousarray(self._current_frame_pixels).copy()
    original_shape = (int(frame.shape[0]), int(frame.shape[1]))
    instance_path = self._current_instance.path if self._current_instance is not None else None
    media_format = self._current_instance.media_format if self._current_instance is not None else "dicom"
    frame_index = state.current_frame_index
    roi_xyxy = self._resolve_segment_roi_bounds(
        frame,
        instance_path,
        media_format=media_format,
        phase=phase,
    )
    self._last_segment_roi_xyxy = roi_xyxy
    crop_mode = echonet_crop_mode_for_media(media_format)

    if media_format != "dicom" and frame.ndim == 3 and frame.shape[2] == 3:
        gray = np.mean(frame[..., :3], axis=2).astype(np.uint8)
        frame = np.stack([gray, gray, gray], axis=-1)

    self._segment_in_progress = True
    logger.debug("[LA-APP] starting ONNX worker with manifest_section=la_inference")
    worker = onnx_worker_cls(
        frame,
        roi_xyxy=roi_xyxy,
        crop_mode=crop_mode,
        manifest_section="la_inference",
        parent=self,
    )
    connect_segmentation(
        self,
        worker,
        partial(self._on_la_auto_segment_finished, phase, view, chamber, instance_path, frame_index, original_shape),
        partial(self._on_auto_segment_failed, instance_path, frame_index),
        partial(self._on_auto_segment_timed_out, instance_path, frame_index),
    )


# ── seam 149: request_la_assist_for_manual ───────────────────────────────
def request_la_assist_for_manual(
    self: Any,
    *,
    frame_index: int,
    user_septal: tuple[float, float],
    user_lateral: tuple[float, float],
    user_apex: tuple[float, float],
    onnx_worker_cls: type = OnnxWorker,
) -> None:
    """Run LA inference to assist manual contour placement.

    Blends AI-derived landmarks with user-provided ones, then
    creates a contour with the blended shape.
    """
    if not self._la_segmenter_available():
        return

    if self._current_frame_pixels is None:
        return

    frame = np.ascontiguousarray(self._current_frame_pixels).copy()
    instance_path = self._current_instance.path if self._current_instance is not None else None
    media_format = self._current_instance.media_format if self._current_instance is not None else "dicom"
    roi_xyxy = self._resolve_segment_roi_bounds(
        frame,
        instance_path,
        media_format=media_format,
        phase="ES",
    )
    crop_mode = echonet_crop_mode_for_media(media_format)

    if media_format != "dicom" and frame.ndim == 3 and frame.shape[2] == 3:
        gray = np.mean(frame[..., :3], axis=2).astype(np.uint8)
        frame = np.stack([gray, gray, gray], axis=-1)

    worker = onnx_worker_cls(
        frame,
        roi_xyxy=roi_xyxy,
        crop_mode=crop_mode,
        manifest_section="la_inference",
        parent=self,
    )
    # Single-use publication ticket (#552): the newest request supersedes older
    # ones, and delivery re-checks the document/frame context before proposing.
    ticket = begin_assist_request(self, frame_index=frame_index)
    worker.signals.finished.connect(
        partial(
            self._on_la_assist_finished,
            ticket=ticket,
            user_septal=user_septal,
            user_lateral=user_lateral,
            user_apex=user_apex,
            frame_index=frame_index,
        ),
        Qt.ConnectionType.QueuedConnection,
    )
    worker.signals.failed.connect(
        lambda _code: logger.warning("[LA-assist] inference failed"),
        Qt.ConnectionType.QueuedConnection,
    )
    worker.signals.timed_out.connect(
        lambda: logger.warning("[LA-assist] inference timed out"),
        Qt.ConnectionType.QueuedConnection,
    )

    worker.setAutoDelete(False)
    self._retain_worker(worker)
    worker.signals.finished.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.timed_out.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    self._thread_pool.start(worker)


# ── seam 149: _queue_neighbor_segment ───────────────────────────────
def queue_neighbor_segment(
    self: Any,
    neighbor_idx: int,
    phase: str,
    view: str,
    chamber: str,
    instance_path: Path | None,
    ticket: FusionTicket,
    frame_loader_worker_cls: type = FrameLoaderWorker,
) -> None:
    """Load frame at neighbor_idx and segment it."""
    if self._current_instance is None:
        return

    media_format = self._current_instance.media_format
    instance_path_or_none = self._current_instance.path
    if instance_path_or_none is None:
        return

    worker = frame_loader_worker_cls(
        instance_path_or_none,
        frame_index=neighbor_idx,
        media_format=media_format,
        parent=self,
    )
    worker.signals.finished.connect(
        partial(
            self._on_neighbor_frame_loaded,
            phase=phase,
            view=view,
            chamber=chamber,
            instance_path=instance_path,
            neighbor_idx=neighbor_idx,
            ticket=ticket,
        ),
        Qt.ConnectionType.QueuedConnection,
    )

    worker.signals.failed.connect(
        partial(self._on_neighbor_segment_failed, neighbor_idx=neighbor_idx, ticket=ticket),
        Qt.ConnectionType.QueuedConnection,
    )
    self._retain_worker(worker)
    worker.signals.finished.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)

    self._start_frame_loader(worker, DecodePriority.BACKGROUND)


# ── seam 149: _on_neighbor_frame_loaded ───────────────────────────────
def on_neighbor_frame_loaded(
    self: Any,
    pixels: np.ndarray,
    *,
    phase: str,
    view: str,
    chamber: str,
    instance_path: Path | None,
    neighbor_idx: int,
    ticket: FusionTicket,
    onnx_worker_cls: type = OnnxWorker,
) -> None:
    """Got neighbor frame pixels — segment them."""
    if not fusion_jobs_of(self).owns(ticket):
        # A superseded/revoked run: switching studies or starting a new run
        # must leave this neighbor's late pixels unsegmented and unpublished.
        return
    if not isinstance(pixels, np.ndarray):
        self._on_neighbor_segment_failed(neighbor_idx, ticket=ticket)
        return

    frame = np.ascontiguousarray(pixels).copy()
    original_shape = (int(frame.shape[0]), int(frame.shape[1]))
    media_format = self._current_instance.media_format if self._current_instance is not None else "dicom"

    roi_xyxy = self._resolve_segment_roi_bounds(
        frame,
        instance_path,
        media_format=media_format,
        phase=phase,
    )
    crop_mode = echonet_crop_mode_for_media(media_format)

    if media_format != "dicom" and frame.ndim == 3 and frame.shape[2] == 3:
        gray = np.mean(frame[..., :3], axis=2).astype(np.uint8)
        frame = np.stack([gray, gray, gray], axis=-1)

    manifest_sec = "a2c_inference" if view.upper() == "A2C" else "inference"
    worker = onnx_worker_cls(frame, roi_xyxy=roi_xyxy, crop_mode=crop_mode, manifest_section=manifest_sec, parent=self)
    worker.signals.finished.connect(
        partial(
            self._on_neighbor_segment_finished,
            view=view,
            chamber=chamber,
            instance_path=instance_path,
            neighbor_idx=neighbor_idx,
            original_shape=original_shape,
            phase=phase,
            ticket=ticket,
        ),
        Qt.ConnectionType.QueuedConnection,
    )

    worker.signals.failed.connect(
        partial(self._on_neighbor_segment_failed, neighbor_idx=neighbor_idx, ticket=ticket),
        Qt.ConnectionType.QueuedConnection,
    )

    worker.signals.timed_out.connect(
        partial(self._on_neighbor_segment_failed, neighbor_idx=neighbor_idx, ticket=ticket),
        Qt.ConnectionType.QueuedConnection,
    )

    # Same lifetime contract as the auto-segment and assist workers (#553/#552):
    # the pool must not delete the runnables out from under queued signal
    # deliveries, and every terminal signal releases the retained reference.
    worker.setAutoDelete(False)
    self._retain_worker(worker)
    worker.signals.finished.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.timed_out.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)

    self._thread_pool.start(worker)
