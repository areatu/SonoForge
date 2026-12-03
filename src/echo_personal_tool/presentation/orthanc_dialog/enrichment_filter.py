"""Instance-tag enrichment, client-side study filtering and sorting (seam 119).

Coordinates progressive ``OrthancEnrichmentWorker`` batches, dynamic scanner
device combo options, strict mode/stress/STE/device/modality row filtering,
enrichment tooltips and study-list re-sorting for ``OrthancStudyDialog``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import Qt, QThreadPool

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.workers.orthanc_enrichment_worker import (
    EnrichmentSignals,
    OrthancEnrichmentWorker,
)
from echo_personal_tool.domain.models.orthanc import StudyEnrichment, StudyInfo
from echo_personal_tool.domain.ports import QuerySource
from echo_personal_tool.domain.services.study_enrichment import (
    merge_enrichment_map,
)

log = logging.getLogger(__name__)


def start_enrichment(
    w: Any,
    *,
    thread_pool_cls: Any = QThreadPool,
) -> None:
    if w._enrichment_started or not w._is_alive():
        return
    w._enrichment_started = True
    query_service = w._query_service
    client = w._client

    def _fetch(
        *,
        on_batch: Callable[[dict[str, StudyEnrichment]], None] | None = None,
    ) -> dict[str, StudyEnrichment]:
        if query_service is not None:
            result = query_service.query_study_enrichments(on_batch=on_batch)
            return result if isinstance(result, dict) else {}
        fetch = getattr(client, "query_study_enrichments", None)
        if not callable(fetch):
            return {}
        result = fetch(on_batch=on_batch)
        return result if isinstance(result, dict) else {}

    w._enrichment_generation += 1
    generation = w._enrichment_generation
    signals = EnrichmentSignals()
    signals.batch.connect(lambda partial, gen=generation: w._on_enrichment_batch(gen, partial))
    signals.finished.connect(
        lambda result, error, gen=generation: w._on_enrichment_finished(
            gen,
            result,
            error,
        )
    )
    worker = OrthancEnrichmentWorker(_fetch, signals)
    w._active_workers.append((worker, signals))
    thread_pool_cls.globalInstance().start(worker)


def on_enrichment_batch(w: Any, generation: int, partial: object) -> None:
    if generation != w._enrichment_generation or not w._is_alive():
        return
    if not isinstance(partial, dict):
        return
    merge_enrichment_map(w._enrichments, partial)
    w._enrichment_refresh_timer.start()


def on_enrichment_finished(
    w: Any,
    generation: int,
    result: object,
    error: str | None,
) -> None:
    if generation != w._enrichment_generation or not w._is_alive():
        return
    if isinstance(result, dict):
        merge_enrichment_map(w._enrichments, result)
        w._enrichment_refresh_timer.start()
    if error:
        log.info("[DLG] study enrichment failed: %s", error)


def refresh_study_rows(
    w: Any,
    *,
    role_uid: int,
    role_row: int,
) -> None:
    for index in range(w._studies_list.topLevelItemCount()):
        item = w._studies_list.topLevelItem(index)
        if item is None:
            continue
        study_uid = str(item.data(0, role_uid) or "")
        study = w._study_by_uid(study_uid)
        if study is None:
            continue
        item.setData(0, role_row, w._make_study_row(study))
        tooltip = w._study_tooltip(study)
        if tooltip:
            item.setData(0, Qt.ItemDataRole.ToolTipRole, tooltip)
    if w._current_study_uid and (cur_study := w._study_by_uid(w._current_study_uid)) is not None:
        w._patient_label.setText(w._format_patient_header(cur_study))
    w._update_device_combo_options()
    w._apply_client_filters()


def update_device_combo_options(w: Any) -> None:
    kinds = sorted({e.device_kind for e in w._enrichments.values() if e.device_kind})
    current = str(w._device_combo.currentData() or "")
    existing = [str(w._device_combo.itemData(i) or "") for i in range(w._device_combo.count())]
    if existing == ["", *kinds]:
        return
    w._device_combo.blockSignals(True)
    w._device_combo.clear()
    w._device_combo.addItem(tr("orthanc.filter_all"), "")
    for kind in kinds:
        w._device_combo.addItem(kind, kind)
    index = w._device_combo.findData(current)
    w._device_combo.setCurrentIndex(index if index >= 0 else 0)
    w._device_combo.blockSignals(False)


def apply_client_filters(w: Any) -> None:
    w._apply_period_to_rows()
    w._apply_enrichment_filters()
    w._update_studies_header()
    w._update_load_button()
    w._update_selection_summary()


def apply_enrichment_filters(w: Any, *, role_uid: int) -> None:
    modes = {mode for mode, button in w._mode_buttons.items() if button.isChecked()}
    want_stress = w._stress_chip.isChecked()
    want_ste = w._ste_chip.isChecked()
    device = str(w._device_combo.currentData() or "")
    modality = str(w._modality_combo.currentData() or "")
    if not (modes or want_stress or want_ste or device or modality):
        return
    for index in range(w._studies_list.topLevelItemCount()):
        item = w._studies_list.topLevelItem(index)
        if item is None or item.isHidden():
            continue
        study_uid = str(item.data(0, role_uid) or "")
        study = w._study_by_uid(study_uid)
        if not w._study_matches(
            study_uid,
            study,
            modes,
            want_stress,
            want_ste,
            device,
            modality,
        ):
            item.setHidden(True)


def study_matches(
    w: Any,
    study_uid: str,
    study: StudyInfo | None,
    modes: set[str],
    want_stress: bool,
    want_ste: bool,
    device: str,
    modality: str,
) -> bool:
    enrich = w._enrichments.get(study_uid)
    if modes:
        if enrich is None or not (set(enrich.modes) & modes):
            return False
    if want_stress:
        if enrich is None or not enrich.is_stress:
            return False
    if want_ste:
        if enrich is None or not enrich.ste_candidate:
            return False
    if device:
        if enrich is None or enrich.device_kind != device:
            return False
    if modality:
        raw_mods = (study.modalities_in_study if study else "") or ""
        known = {part.strip() for part in raw_mods.split(",")}
        if modality not in known:
            return False
    return True


def study_tooltip(w: Any, study: StudyInfo) -> str:
    enrich = w._enrichments.get(study.study_uid)
    if enrich is None:
        return ""
    lines: list[str] = []
    if enrich.is_stress:
        lines.append(
            tr(
                "orthanc.tooltip_stress",
                stages=" / ".join(enrich.stress_stages) or "—",
                views=" / ".join(enrich.stress_views) or "—",
            )
        )
    if enrich.ste_candidate:
        lines.append(tr("orthanc.tooltip_ste"))
    device_line = " · ".join(part for part in (enrich.device_model, enrich.software_version) if part)
    if device_line:
        lines.append(device_line)
    return "\n".join(lines)


def update_enrichment_controls(w: Any) -> None:
    enabled = True
    if w._query_service is not None:
        enabled = w._query_service.source != QuerySource.DIMSE
    elif w._server_settings is not None:
        enabled = (w._server_settings.query_source or "dicomweb") != "dimse"
    for button in w._mode_buttons.values():
        button.setEnabled(enabled)
    w._stress_chip.setEnabled(enabled)
    w._ste_chip.setEnabled(enabled)
    w._device_combo.setEnabled(enabled)


def on_sort_changed(w: Any) -> None:
    mode = w._sort_combo.currentData()
    if not mode:
        return
    w._sort_mode = str(mode)
    if not w._studies:
        return
    current = w._current_study_uid
    w._build_study_rows(w._studies)
    w._apply_client_filters()
    if current:
        w._select_study_row(current)
    w._request_visible_previews()


def select_study_row(w: Any, study_uid: str, *, role_uid: int) -> None:
    for index in range(w._studies_list.topLevelItemCount()):
        item = w._studies_list.topLevelItem(index)
        if item.data(0, role_uid) == study_uid:
            w._studies_list.setCurrentItem(item)
            return
