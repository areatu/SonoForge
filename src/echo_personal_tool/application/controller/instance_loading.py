"""Playback / decode seams extracted from AppController (seam 148).

Each function takes the controller as ``self: Any`` and mutates it in place; the
thin ``AppController`` methods are delegates that forward with the original
signatures. Worker classes are passed by the caller so existing
``monkeypatch.setattr('...app_controller.*Worker', ...)`` tests keep working.
"""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import Qt

from echo_personal_tool.application.composition import (
    analysis_jobs_of,
    assist_jobs_of,
    segmentation_jobs_of,
)
from echo_personal_tool.application.controller.playback_constants import (
    VIDEO_METADATA_FAILURE_MESSAGE,
    _playback_diag,
)
from echo_personal_tool.application.study_measurement_session import contours_for_instance
from echo_personal_tool.application.workers.dicom_decode_worker import DicomDecodeWorker
from echo_personal_tool.application.workers.video_decode_worker import VideoDecodeWorker
from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.infrastructure.dicom_annotation_serializer import read_annotations_from_dicom
from echo_personal_tool.infrastructure.i18n import tr
from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure
from echo_personal_tool.infrastructure.video_reader import VideoReader

logger = logging.getLogger(__name__)


# ── seam 148: load_instance ───────────────────────────────
def load_instance(
    self: Any,
    instance: InstanceMetadata,
    frame_index: int = 0,
    dicom_decode_worker_cls: type = DicomDecodeWorker,
    video_decode_worker_cls: type = VideoDecodeWorker,
    video_reader_cls: type = VideoReader,
) -> None:
    if self._study_switching:
        return
    if instance.path is None:
        self.frame_load_failed.emit("Instance has no file path")
        return
    analysis_jobs_of(self).invalidate()  # even a reload of the same SOP revokes old jobs
    segmentation_jobs_of(self).invalidate()
    assist_jobs_of(self).invalidate()  # fusion is revoked by _clear_fusion_state below
    # Stop playback and clear stale state before switching
    self._state_manager.set_playing(False)
    prefetch_was_active = self._prefetch_load_id != 0
    self._invalidate_prefetch()
    self._playback_warmup_pending = False
    self._playback_poll_pending = False

    if _playback_diag is not None:
        _playback_diag.on_instance_switch_start(
            prefetch_cancelled=prefetch_was_active,
            frame_cache_bytes=self._frame_cache.memory_bytes(),
        )
    self._current_instance = instance
    self._clear_fusion_state()
    self._measurement_session.fill_dicom_metrics(
        self._resolve_study_uid(instance),
        instance.patient_height_m * 100 if instance.patient_height_m is not None else None,
        instance.patient_weight_kg,
    )
    self.status_message.emit(tr("status.loading", name=instance.path.name))
    total_frames = instance.number_of_frames
    # The session FPS override («скорость прокрутки») retimes playback only;
    # the instance keeps the file's timing for every measurement.
    frame_time_ms = self._playback_frame_time_ms(instance) or 33.3
    if total_frames <= 0 and instance.media_format == "mp4" and instance.path is not None:
        try:
            with video_reader_cls() as reader:
                reader.open(instance.path)
                total_frames = reader.frame_count
                fps = reader.fps
            # A user-set FPS («FPS» label double-click) beats the measured one.
            if instance.sop_instance_uid not in self._frame_time_overrides:
                frame_time_ms = 1000.0 / fps if fps > 0 else 33.3
        except Exception as exc:  # noqa: BLE001 - stable code/message, no raw text
            log_boundary_failure(logger, "video.metadata", exc, code="source")
            self.frame_load_failed.emit(VIDEO_METADATA_FAILURE_MESSAGE)
            return

    self._frame_cache.clear()
    # DicomSession.open() (inside DicomDecodeWorker.run()) releases stale
    # sessions on its worker thread: no main-thread blocking, and no race
    # that could release_heavy() a session during frame decode.
    self._last_pinned_frame = None
    self._loaded_source_path = None
    self._loaded_frame_index = None
    self._pending_source_path = None
    self._pending_frame_index = None
    self._current_frame_pixels = None
    self._cine_roi_probe_key = None
    self._segment_in_progress = False
    self._state_manager.set_instance(
        instance,
        total_frames=total_frames,
        frame_time_ms=frame_time_ms,
        emit=False,
    )
    study_uid = self._resolve_study_uid(instance)
    self._measurement_session.activate_instance(study_uid, instance.sop_instance_uid)
    session = self._measurement_session.get(study_uid)
    spacing = dict(session.manual_spacing_by_instance).get(instance.sop_instance_uid)
    if (
        self._measurement_session.get_instance_calibration(study_uid, instance.sop_instance_uid) is None
        and instance.calibration
    ):
        self._measurement_session.set_instance_calibration(study_uid, instance.sop_instance_uid, instance.calibration)
    if session.manual_calibration is not None and session.manual_calibration.source == "manual":
        self._state_manager.set_manual_calibration(session.manual_calibration, emit=False)
    elif spacing is not None:
        self._state_manager.set_manual_pixel_spacing(spacing, emit=False)
    session_contours = contours_for_instance(
        self._measurement_session.get(study_uid).contours,
        instance.sop_instance_uid,
    )
    # DICOM Graphic Annotations
    if (
        not session_contours
        and instance.path is not None
        and instance.media_format == "dicom"
        and study_uid not in self.measurement_persistence.loaded
    ):
        try:
            import pydicom

            ds = pydicom.dcmread(str(instance.path), stop_before_pixels=True, force=True)
            dicom_calipers, dicom_contours = read_annotations_from_dicom(ds)
            if dicom_contours:
                session_contours = tuple(dicom_contours)
                logger.info("Loaded %d contours from DICOM Graphic Annotation", len(dicom_contours))
        except Exception as exc:  # noqa: BLE001
            log_boundary_failure(logger, "dicom.annotations", exc, code="invalid", level=logging.DEBUG)
    if instance.media_format != "dicom":
        session_contours = tuple(
            contour for contour in session_contours if not (contour.source == "ai" and contour.review_pending)
        )
        # A checked restored ROI is not disposable UI state.
        if study_uid not in self.measurement_persistence.loaded:
            self._measurement_session.set_cine_segment_roi(study_uid, instance.sop_instance_uid, None)
    self._state_manager.set_contours(session_contours, emit=False)
    if instance.media_format == "dicom":
        self._state_manager.set_decode_in_progress(True, emit=False)
    if instance.media_format == "mp4":
        self._state_manager.set_decode_in_progress(True, emit=False)
    if instance.media_format in ("dicom", "mp4"):
        self._decode_request_id += 1
        self._pending_decode_id = self._decode_request_id
        self._pending_emit_after_decode = True
    else:
        self._state_manager.emit_state()
        self._pending_emit_after_decode = False
    if frame_index != 0:
        self._state_manager.set_frame(frame_index)
    self._current_study_uid = self._resolve_study_uid(instance)
    self._recompute_measurements()
    if instance.media_format == "dicom":
        request_id = self._decode_request_id
        self.status_message.emit(tr("status.decoding", name=instance.path.name, total=str(total_frames)))
        self._frame_cache.set_total_frames(instance.path, total_frames)
        worker = dicom_decode_worker_cls(instance.path, request_id, parent=self, first_frame_only=True)
        worker.signals.first_frame_ready.connect(self._on_first_frame_ready, Qt.ConnectionType.QueuedConnection)
        worker.signals.progress.connect(self.decode_progress.emit, Qt.ConnectionType.QueuedConnection)
        worker.signals.finished.connect(self._on_dicom_decoded, Qt.ConnectionType.QueuedConnection)
        worker.signals.failed.connect(self._on_dicom_decode_failed, Qt.ConnectionType.QueuedConnection)
        self._thread_pool.start(worker)
        return
    if instance.media_format == "mp4":
        request_id = self._decode_request_id
        self.status_message.emit(tr("status.decoding_video", name=instance.path.name, total=str(total_frames)))
        self._frame_cache.set_total_frames(instance.path, total_frames)
        video_worker = video_decode_worker_cls(instance.path, request_id, parent=self, first_frame_only=True)
        video_worker.signals.first_frame_ready.connect(self._on_first_frame_ready, Qt.ConnectionType.QueuedConnection)
        video_worker.signals.progress.connect(self.decode_progress.emit, Qt.ConnectionType.QueuedConnection)
        video_worker.signals.finished.connect(self._on_dicom_decoded, Qt.ConnectionType.QueuedConnection)
        video_worker.signals.failed.connect(self._on_dicom_decode_failed, Qt.ConnectionType.QueuedConnection)
        self._thread_pool.start(video_worker)
        return

    self._request_frame_if_needed(self._state_manager.snapshot)
