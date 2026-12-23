"""Download-worker progress and completion handlers for OrthancStudyDialog.

Handles per-instance progress, per-series errors, parsed ``StudyMetadata``
hand-offs, partial-batch preservation, full completion, total failure and
user cancellation.
"""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtWidgets import QMessageBox

from echo_personal_tool.application.diagnostics import log_boundary_event
from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models import StudyMetadata
from echo_personal_tool.presentation.orthanc_dialog.disk_export import (
    DIALOG_TEXT_LIMIT,
)

log = logging.getLogger(__name__)


def on_progress(w: Any, current: int, total: int, series_uid: str) -> None:
    if not w._is_alive():
        return
    if total > 0:
        w._progress.setRange(0, total)
        w._progress.setValue(min(current, total))
        w.download_batch.record_progress(current, total)
    short_uid = w._short_uid(series_uid)
    w._set_status(tr("orthanc.loading_detail", current=current, total=total, uid=short_uid))


def on_status(w: Any, message: str) -> None:
    if not w._is_alive():
        return
    w._set_status(message)


def on_series_done(w: Any, series_uid: str, status: str) -> None:
    if not w._is_alive():
        return
    if status == "failed":
        w._set_status(tr("orthanc.series_error_status", uid=w._short_uid(series_uid)))


def on_studies_ready(w: Any, studies: list[StudyMetadata]) -> None:
    if not w._is_alive():
        return
    log.info("[DLG] _on_studies_ready: %d studies", len(studies))
    for study in studies:
        total_inst = sum(len(sr.instances) for sr in study.series)
        log.info(
            "[DLG]   study_uid=%s series=%d instances=%d",
            study.study_uid[:16],
            len(study.series),
            total_inst,
        )
    w.download_batch.add_studies(studies)


def on_single_study_done(w: Any, _session_id: str, study_uid: str) -> None:
    if not w._is_alive():
        return
    log.info("[DLG] _on_single_study_done: uid=%s", study_uid[:16])
    w.download_batch.record_completed()
    w._set_study_state(study_uid, tr("orthanc.state_done"), "success")
    w._set_status(
        tr(
            "orthanc.series_done",
            current=w._completed_downloads,
            total=w._total_studies,
        )
    )
    w._start_next_download()


def on_single_study_done_to_disk(w: Any, _session_id: str, study_uid: str) -> None:
    if not w._is_alive():
        return
    log.info("[DLG] _on_single_study_done_to_disk: uid=%s", study_uid[:16])
    w.download_batch.record_completed()
    w._set_study_state(study_uid, tr("orthanc.state_done"), "success")
    w._set_status(
        tr(
            "orthanc.disk_download_progress",
            current=w._completed_downloads,
            total=w._total_studies,
        )
    )
    w._start_next_download_to_disk()


def on_partial_instance_failure(w: Any, study_uid: str, message: str) -> None:
    if not w._is_alive():
        return
    log.warning(
        "[DLG] partial instance download: study=%s message=%s",
        study_uid[:16],
        message,
    )
    w.download_batch.add_warning(w._clip(message, DIALOG_TEXT_LIMIT))


def on_single_study_failed(
    w: Any,
    uid: str,
    message: str,
    *,
    to_disk: bool = False,
) -> None:
    if not w._is_alive():
        return
    log_boundary_event(
        log,
        "orthanc.download",
        "io",
        "OSError",
        level=logging.WARNING,
    )
    w.download_batch.record_failed()
    w._set_study_state(uid, tr("orthanc.state_failed"), "error")
    w._set_status(
        tr(
            "orthanc.series_error",
            current=w._completed_downloads,
            total=w._total_studies,
            message=message,
        )
    )
    if to_disk:
        w._start_next_download_to_disk()
    else:
        w._start_next_download()


def on_partial_done(w: Any, *, message_box_cls: Any = QMessageBox) -> None:
    if not w._is_alive():
        return
    saved = w.download_batch.saved
    log.warning(
        "[DLG] _on_partial_done: saved=%d failed=%d total=%d",
        saved,
        w.download_batch.failed,
        w.download_batch.total,
    )
    w._reset_after_download()
    if w._session_id is None:
        return
    session_id = w._session_id
    w._session_id = None
    w.download_batch.set_result(session_id, w.download_batch.first_study_uid)
    w._progress.setValue(w._progress.maximum())
    message = tr(
        "orthanc.partial_done",
        saved=str(saved),
        total=str(w._total_studies),
    )
    details = w._clip(w.download_batch.warning_text(), DIALOG_TEXT_LIMIT)
    if details:
        message = f"{message}\n{details}"
    message = w._clip(message, DIALOG_TEXT_LIMIT)
    w._set_status(message)
    message_box_cls.warning(w, tr("orthanc.download_error.title"), message)
    w.accept()


def on_done(
    w: Any,
    session_id: str,
    study_uid: str,
    *,
    message_box_cls: Any = QMessageBox,
) -> None:
    if not w._is_alive():
        return
    log.info(
        "[DLG] _on_done: session=%s studies_downloaded=%d",
        session_id[:8] if session_id else "?",
        len(w._downloaded_studies),
    )
    w._reset_after_download()
    w._session_id = None
    w.download_batch.set_result(session_id, study_uid)
    w._progress.setValue(w._progress.maximum())
    partial_warning = w._clip(w.download_batch.warning_text(), DIALOG_TEXT_LIMIT)
    if partial_warning:
        w._set_status(partial_warning)
        message_box_cls.warning(
            w,
            tr("orthanc.download_error.title"),
            partial_warning,
        )
    else:
        w._set_status(tr("orthanc.download_complete"))
    w.accept()


def on_failed(
    w: Any,
    _uid: str,
    message: str,
    *,
    message_box_cls: Any = QMessageBox,
) -> None:
    if not w._is_alive():
        return
    log_boundary_event(
        log,
        "orthanc.download",
        "io",
        "OSError",
        level=logging.WARNING,
    )
    w._reset_after_download()
    if w.download_batch.queue and w._session_id is not None:
        w._start_next_download()
        return
    if w._session_id is not None:
        w._cache.clear_session(w._session_id)
        w._session_id = None
    w.download_batch.clear_studies()
    w._progress.hide()
    w._set_lists_enabled(True)
    w._cancel_btn.setText(tr("orthanc.cancel"))
    w._cancel_btn.setEnabled(True)
    w._update_load_button()
    message_box_cls.warning(
        w,
        tr("orthanc.download_error.title"),
        tr(
            "orthanc.download_error.body",
            message=w._clip(message, DIALOG_TEXT_LIMIT),
        ),
    )


def on_cancelled(w: Any, _session_id: str) -> None:
    if not w._is_alive():
        return
    w._reset_after_download()
    if w._session_id is not None:
        w._cache.clear_session(w._session_id)
        w._session_id = None
    w._progress.hide()
    w._set_lists_enabled(True)
    w._cancel_btn.setText(tr("orthanc.cancel"))
    w._cancel_btn.setEnabled(True)
    w._update_load_button()
    w._shutdown()
    w._reject_timer.start(0)
