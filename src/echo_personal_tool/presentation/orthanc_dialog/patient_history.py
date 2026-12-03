"""Prior-study history strip for the selected patient (seam 120).

Fetches, caches and renders clickable prior-study chips for the currently
highlighted patient in ``OrthancStudyDialog``, guarding against PACS
servers that ignore the ``PatientID`` query filter.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import QPushButton, QTreeWidgetItem

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.orthanc import StudyInfo
from echo_personal_tool.domain.services.patient_display import format_dicom_date

HISTORY_LIMIT = 6
HISTORY_CACHE_LIMIT = 12

log = logging.getLogger(__name__)


def request_patient_history(
    w: Any,
    study: StudyInfo,
    *,
    signals_cls: Any,
    worker_cls: Any,
    thread_pool_cls: Any = QThreadPool,
) -> None:
    patient_id = (study.patient_id or "").strip()
    w._history_patient = patient_id
    if not patient_id:
        w._render_patient_history("", [])
        return
    cached = w._history_cache.get(patient_id)
    if cached is not None:
        w._render_patient_history(patient_id, cached)
        return
    if patient_id in w._history_in_flight:
        return
    w._history_in_flight.add(patient_id)

    def _query() -> list[Any]:
        if w._query_service is not None:
            result = w._query_service.query_studies(patient_id=patient_id)
            return list(result)
        return list(w._client.query_studies(patient_id=patient_id))

    signals = signals_cls()
    signals.finished.connect(
        lambda studies, error, pid=patient_id: w._on_patient_history_loaded(
            pid,
            studies,
            error,
        )
    )
    worker = worker_cls(_query, signals)
    w._active_workers.append((worker, signals))
    thread_pool_cls.globalInstance().start(worker)


def on_patient_history_loaded(
    w: Any,
    patient_id: str,
    studies: object,
    error: str | None,
) -> None:
    w._history_in_flight.discard(patient_id)
    if not w._is_alive():
        return
    if error:
        log.debug("[DLG] patient history query failed: %s", error)
    raw_items: Iterable[object] = studies if isinstance(studies, Iterable) else ()
    others = [
        study
        for study in raw_items
        if isinstance(study, StudyInfo) and study.study_uid and (study.patient_id or "") == patient_id
    ]
    others.sort(
        key=lambda s: (s.study_date or "", s.study_time or ""),
        reverse=True,
    )
    w._history_cache[patient_id] = others[:HISTORY_CACHE_LIMIT]
    if patient_id == w._history_patient:
        w._render_patient_history(patient_id, w._history_cache[patient_id])


def render_patient_history(
    w: Any,
    patient_id: str,
    studies: list[StudyInfo],
) -> None:
    w._clear_history_chips()
    if not patient_id:
        w._history_panel.hide()
        return
    others = [s for s in studies if s.study_uid != w._current_study_uid]
    if not others:
        w._history_panel.hide()
        return
    w._history_label.setText(tr("orthanc.history_label", count=str(len(others))))
    for study in others[:HISTORY_LIMIT]:
        w._history_chips_layout.addWidget(w._make_history_chip(study))
    w._history_panel.show()


def make_history_chip(w: Any, study: StudyInfo) -> QPushButton:
    date_text = format_dicom_date(study.study_date) or study.study_date or "—"
    description = (study.study_description or "").strip()
    label = f"{date_text} · {description[:18]}" if description else date_text
    chip = QPushButton(label)
    chip.setObjectName("historyChip")
    chip.setCursor(Qt.CursorShape.PointingHandCursor)
    chip.setToolTip(tr("orthanc.history_chip_tooltip"))
    chip.clicked.connect(lambda _checked=False, uid=study.study_uid: w._on_history_chip_clicked(uid))
    return chip


def clear_history_chips(w: Any) -> None:
    while w._history_chips_layout.count():
        item = w._history_chips_layout.takeAt(0)
        if item is None:
            continue
        widget = item.widget()
        if widget is not None:
            widget.deleteLater()


def on_history_chip_clicked(w: Any, study_uid: str) -> None:
    study = next(
        (s for s in w._history_cache.get(w._history_patient, []) if s.study_uid == study_uid),
        None,
    )
    item = w._find_study_item(study_uid)
    if study is None and item is None:
        return
    if item is not None:
        w._studies_list.setCurrentItem(item)
        w._studies_list.scrollToItem(item)
    w._set_study_selected(study_uid, True)
    if study is not None:
        date_text = format_dicom_date(study.study_date) or study.study_date or "—"
        w._set_status(tr("orthanc.history_marked", date=date_text))


def find_study_item(
    w: Any,
    study_uid: str,
    *,
    role_uid: int,
) -> QTreeWidgetItem | None:
    for index in range(w._studies_list.topLevelItemCount()):
        item: QTreeWidgetItem | None = w._studies_list.topLevelItem(index)
        if item is not None and item.data(0, role_uid) == study_uid:
            return item
    return None
