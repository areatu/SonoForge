"""Download batch initiation, backgrounding and queue stepping (seam 118).

Handles selection readiness checks, background-mode release, session/disk
batch start, worker dispatch across queued studies and post-download UI
reset for ``OrthancStudyDialog``.
"""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import Qt, QThreadPool

from echo_personal_tool.application.localization import tr

log = logging.getLogger(__name__)


def ensure_selection_ready(w: Any, action: str) -> bool:
    hidden = w._hidden_study_uids()
    candidates = w._selection.study_uids()
    missing = [
        study_uid
        for study_uid in candidates
        if study_uid and study_uid not in hidden and study_uid not in w._series_cache
    ]
    if not missing:
        w._pending_action = None
        return True
    w._pending_action = action
    w._set_status(tr("orthanc.preparing_selection"))
    for study_uid in missing:
        w._prefetch_series(study_uid, force=True)
    return False


def maybe_run_pending_action(w: Any) -> None:
    action = w._pending_action
    if action is None or w._downloading or not w._is_alive():
        return
    pending = w._selection.study_uids()
    if any(uid in w._series_loading for uid in pending if uid not in w._series_cache):
        return
    w._pending_action = None
    if action == "disk":
        w._on_save_to_disk()
    else:
        w._on_load()


def continue_in_background(w: Any) -> None:
    if not w._downloading:
        return
    w.download_batch.request_background()
    # The button stays: the PACS action brings this window back to show the
    # progress, and the user has to be able to send it away again.
    w.hide()
    w.setWindowModality(Qt.WindowModality.NonModal)


def on_load(w: Any) -> None:
    from echo_personal_tool.presentation.ui_animations import set_button_loading

    if not w._ensure_selection_ready("load"):
        return
    all_series = w._collect_all_checked_series()
    log.info("[DLG] _on_load: checked_series=%d", len(all_series))
    if not all_series:
        return

    session_id = w._cache.create_session()
    w._session_id = session_id
    w.download_batch.start(all_series)
    w._close_pending = False
    w._background_btn.setVisible(True)
    set_button_loading(w._load_btn, True, "…")
    w._cancel_btn.setText(tr("orthanc.cancel_download"))
    w._cancel_btn.setEnabled(True)
    w._find_btn.setEnabled(False)
    w._studies_list.setEnabled(False)
    w._series_list.setEnabled(False)
    w._progress.setRange(0, 100)
    w._progress.setValue(0)
    w._progress.show()
    w._set_status(tr("orthanc.preparing"))

    w._study_states.clear()
    w._start_next_download()


def on_save_to_disk(w: Any) -> None:
    from echo_personal_tool.presentation.ui_animations import set_button_loading

    if not w._ensure_selection_ready("disk"):
        return
    all_series = w._collect_all_checked_series()
    log.info("[DLG] _on_save_to_disk: checked_series=%d", len(all_series))
    if not all_series:
        return

    from echo_personal_tool.presentation.styled_dialogs import (
        styled_select_directory,
    )

    directory = styled_select_directory(
        w,
        tr("orthanc.select_directory"),
        "",
    )
    if not directory:
        return

    session_id = w._cache.create_session()
    w._session_id = session_id
    w.download_batch.start(all_series)
    w._close_pending = False
    w._save_to_disk_path = directory
    w._completed_disk_download_path = None
    set_button_loading(w._save_disk_btn, True, "…")
    w._cancel_btn.setText(tr("orthanc.cancel_download"))
    w._cancel_btn.setEnabled(True)
    w._find_btn.setEnabled(False)
    w._studies_list.setEnabled(False)
    w._series_list.setEnabled(False)
    w._progress.setRange(0, 100)
    w._progress.setValue(0)
    w._progress.show()
    w._set_status(tr("orthanc.saving_to_disk", path=directory))

    w._study_states.clear()
    w._start_next_download_to_disk()


def start_next_download(
    w: Any,
    *,
    thread_pool_cls: Any = QThreadPool,
) -> None:
    log.info(
        "[DLG] _start_next_download: pending=%d completed=%d total=%d",
        len(w._pending_downloads),
        w._completed_downloads,
        w._total_studies,
    )
    if not w.download_batch.queue:
        if w._session_id is None:
            return
        if w.download_batch.failed > 0:
            if w.download_batch.saved > 0:
                w._on_partial_done()
            else:
                w._on_failed("", tr("orthanc.partial_failed"))
        else:
            w._on_done(w._session_id, w.download_batch.first_study_uid)
        return

    study_uid, series_uids = w.download_batch.next_item()
    w._set_status(
        tr(
            "orthanc.loading_progress",
            current=w._completed_downloads + 1,
            total=w._total_studies,
        )
    )
    w._set_study_state(study_uid, tr("orthanc.state_downloading"), "accent")
    worker = w._make_download_worker(study_uid, series_uids)
    w._worker = worker
    worker.signals.progress.connect(w._on_progress)
    worker.signals.status.connect(w._on_status)
    worker.signals.done.connect(w._on_single_study_done)
    worker.signals.failed.connect(w._on_single_study_failed)
    worker.signals.partial_failed.connect(w._on_partial_instance_failure)
    worker.signals.cancelled.connect(w._on_cancelled)
    worker.signals.series_done.connect(w._on_series_done)
    worker.signals.studies_ready.connect(w._on_studies_ready)
    thread_pool_cls.globalInstance().start(worker)


def start_next_download_to_disk(
    w: Any,
    *,
    thread_pool_cls: Any = QThreadPool,
) -> None:
    log.info(
        "[DLG] _start_next_download_to_disk: pending=%d completed=%d total=%d",
        len(w._pending_downloads),
        w._completed_downloads,
        w._total_studies,
    )
    if not w.download_batch.queue:
        if w._session_id is None:
            return
        if w.download_batch.saved > 0:
            w._on_disk_download_done(partial=w.download_batch.failed > 0)
        else:
            w._on_failed("", tr("orthanc.partial_failed"))
        return

    study_uid, series_uids = w.download_batch.next_item()
    w._set_status(
        tr(
            "orthanc.disk_download_progress",
            current=w._completed_downloads + 1,
            total=w._total_studies,
        )
    )
    w._set_study_state(study_uid, tr("orthanc.state_downloading"), "accent")
    worker = w._make_download_worker(study_uid, series_uids)
    w._worker = worker
    worker.signals.progress.connect(w._on_progress)
    worker.signals.status.connect(w._on_status)
    worker.signals.done.connect(w._on_single_study_done_to_disk)
    worker.signals.failed.connect(
        lambda uid, message: w._on_single_study_failed(
            uid,
            message,
            to_disk=True,
        )
    )
    worker.signals.partial_failed.connect(w._on_partial_instance_failure)
    worker.signals.cancelled.connect(w._on_cancelled)
    worker.signals.series_done.connect(w._on_series_done)
    worker.signals.studies_ready.connect(w._on_studies_ready)
    thread_pool_cls.globalInstance().start(worker)


def reset_after_download(w: Any) -> None:
    from echo_personal_tool.presentation.ui_animations import set_button_loading

    w.download_batch.finish()
    w._background_btn.hide()
    w._worker = None
    w._force_close_timer.stop()
    set_button_loading(w._load_btn, False)
    set_button_loading(w._save_disk_btn, False)
    if w._background_requested and not w.isVisible():
        w.show()
        w.raise_()
        w.activateWindow()
