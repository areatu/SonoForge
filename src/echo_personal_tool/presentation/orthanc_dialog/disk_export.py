"""De-identified disk-export flow for OrthancStudyDialog (seam 116).

Orchestrates the second phase of "Save to disk": builds the session export
plan, presents ``DicomExportDialog`` on a preview frame, runs
``DicomDeidentifyWorker`` and reports the summary or failure cleanly.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import QDialog, QMessageBox

from echo_personal_tool.application.diagnostics import (
    log_boundary_event,
    log_boundary_failure,
    safe_error_category,
)
from echo_personal_tool.application.localization import tr

DIALOG_TEXT_LIMIT = 400

log = logging.getLogger(__name__)


def on_disk_download_done(
    w: Any,
    *,
    partial: bool = False,
) -> None:
    if not w._is_alive():
        return
    log.info("[DLG] _on_disk_download_done: partial=%s", partial)
    w._worker = None
    w._partial_export = partial

    if w._session_id is None:
        w._on_failed("", tr("orthanc.partial_failed"))
        return
    session_dir = w._cache.session_path(w._session_id)
    target_dir = Path(w._save_to_disk_path)
    try:
        plan = w._session_export_plan(session_dir, target_dir) if session_dir.is_dir() else []
    except OSError as exc:
        log_boundary_failure(
            log,
            "orthanc.export",
            exc,
            code="io",
            level=logging.WARNING,
        )
        w._fail_disk_export(safe_error_category(exc))
        return

    if not plan:
        w._fail_disk_export(tr("orthanc.disk_export_nothing"))
        return

    from echo_personal_tool.presentation.dicom_export_dialog import (
        DicomExportDialog,
        ExportSample,
        load_preview_frame,
    )
    from echo_personal_tool.presentation.ui_animations import exec_animated

    sample_path = plan[0][0]
    sample_frame = load_preview_frame(sample_path)
    frame_size = (int(sample_frame.shape[0]), int(sample_frame.shape[1])) if sample_frame is not None else None
    dialog = DicomExportDialog(
        w,
        files=len(plan),
        target_dir=target_dir,
        sample=ExportSample(path=sample_path, label=sample_path.name),
        sample_frame=sample_frame,
        frame_size=frame_size,
        text_detector=w._text_detector_enabled(),
    )
    accepted = exec_animated(dialog) == QDialog.DialogCode.Accepted
    w._log_deidentification_decision(dialog, accepted=accepted)

    if not accepted:
        log.info("[DLG] de-identified export cancelled by the user")
        w._reset_after_download()
        if w._session_id is not None:
            w._cache.clear_session(w._session_id)
            w._session_id = None
        w._progress.hide()
        w._set_lists_enabled(True)
        w._cancel_btn.setText(tr("orthanc.cancel"))
        w._cancel_btn.setEnabled(True)
        w._update_load_button()
        w._set_status(tr("orthanc.disk_export_cancelled"))
        return

    w._start_export_worker(plan, dialog.chosen_options())


def start_export_worker(
    w: Any,
    plan: list[tuple[Path, Path]],
    options: Any,
    *,
    thread_pool_cls: Any = QThreadPool,
) -> None:
    from echo_personal_tool.application.workers.dicom_deidentify_worker import (
        DicomDeidentifyWorker,
    )

    worker = DicomDeidentifyWorker(plan, options)
    w._worker = worker
    w._progress.setRange(0, len(plan))
    w._progress.setValue(0)
    w._progress.show()
    w._set_status(tr("orthanc.disk_export_writing", total=len(plan)))
    worker.signals.progress.connect(w._on_export_progress)
    worker.signals.finished.connect(
        w._on_export_finished,
        Qt.ConnectionType.QueuedConnection,
    )
    worker.signals.failed.connect(
        w._on_export_failed,
        Qt.ConnectionType.QueuedConnection,
    )
    thread_pool_cls.globalInstance().start(worker)


def on_export_progress(w: Any, current: int, total: int) -> None:
    if not w._is_alive():
        return
    w._progress.setRange(0, total)
    w._progress.setValue(current)
    w._set_status(tr("orthanc.disk_export_progress", current=current, total=total))


def on_export_finished(
    w: Any,
    summary: object,
    *,
    message_box_cls: Any = QMessageBox,
) -> None:
    if not w._is_alive():
        return
    w._worker = None
    exported = int(getattr(summary, "exported", 0))
    failed = int(getattr(summary, "failed", 0))
    unverified = int(getattr(summary, "unverified", 0))
    lines = tuple(getattr(summary, "lines", ()))
    if exported:
        w._completed_disk_download_path = Path(w._save_to_disk_path)
    log.info(
        "[DLG] de-identified export: exported=%d failed=%d unverified=%d",
        exported,
        failed,
        unverified,
    )

    w._reset_after_download()
    if w._session_id is not None:
        w._cache.clear_session(w._session_id)
        w._session_id = None
    w._progress.setValue(w._progress.maximum())
    if bool(getattr(summary, "cancelled", False)):
        w._set_status(tr("orthanc.disk_export_cancelled"))
        w._progress.hide()
        w._set_lists_enabled(True)
        w._cancel_btn.setText(tr("orthanc.cancel"))
        w._cancel_btn.setEnabled(True)
        w._update_load_button()
        w.accept()
        return

    partial = bool(getattr(w, "_partial_export", False))
    partial_warning = w._clip(w.download_batch.warning_text(), DIALOG_TEXT_LIMIT)
    if failed or unverified or partial or partial_warning:
        messages: list[str] = []
        if failed:
            messages.append(
                tr(
                    "orthanc.disk_export_failures",
                    failed=str(failed),
                    exported=str(exported),
                )
            )
        if unverified:
            messages.append(tr("orthanc.disk_export_unverified", count=str(unverified)))
        if partial:
            messages.append(
                tr(
                    "orthanc.disk_download_partial",
                    path=w._save_to_disk_path,
                    saved=str(w.download_batch.saved),
                    total=str(w.download_batch.total),
                )
            )
        if partial_warning:
            messages.append(partial_warning)
        message = w._clip("\n".join(messages), DIALOG_TEXT_LIMIT)
        w._set_status(message)
        message_box_cls.warning(w, tr("orthanc.download_error.title"), message)
    else:
        detail = w._clip("\n".join(lines[-3:]), DIALOG_TEXT_LIMIT)
        message = tr(
            "orthanc.disk_export_complete",
            path=w._save_to_disk_path,
            exported=str(exported),
        )
        if detail:
            message = f"{message}\n\n{detail}"
        w._set_status(message)
        message_box_cls.information(w, tr("orthanc.download_complete"), message)
    w.accept()


def on_export_failed(w: Any, error: str) -> None:
    if not w._is_alive():
        return
    log_boundary_event(
        log,
        "orthanc.export",
        "io",
        "OSError",
        level=logging.WARNING,
    )
    w._fail_disk_export(error)


def fail_disk_export(
    w: Any,
    error: str,
    *,
    message_box_cls: Any = QMessageBox,
) -> None:
    w._worker = None
    w._reset_after_download()
    if w._session_id is not None:
        w._cache.clear_session(w._session_id)
        w._session_id = None
    message = tr(
        "orthanc.download_error.body",
        message=w._clip(error, DIALOG_TEXT_LIMIT),
    )
    w._set_status(message)
    w._progress.hide()
    w._set_lists_enabled(True)
    w._cancel_btn.setText(tr("orthanc.cancel"))
    w._cancel_btn.setEnabled(True)
    w._update_load_button()
    message_box_cls.warning(w, tr("orthanc.download_error.title"), message)
