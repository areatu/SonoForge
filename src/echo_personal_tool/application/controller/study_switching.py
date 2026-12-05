"""Study switching, scan outcomes and study projection (seam 136)."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from time import perf_counter
from typing import Any

from echo_personal_tool.application.composition import analysis_jobs_of, assist_jobs_of, segmentation_jobs_of
from echo_personal_tool.application.tab_clinical_memory import TabClinicalMemory
from echo_personal_tool.domain.models import StudyMetadata
from echo_personal_tool.domain.models.measurements import MeasurementSnapshot
from echo_personal_tool.domain.protocols import StudyProjection
from echo_personal_tool.domain.services.study_projection import build_study_projection
from echo_personal_tool.infrastructure.i18n import tr, tr_plural

logger = logging.getLogger(__name__)


def load_pre_scanned_studies(
    self: Any,
    studies: list[StudyMetadata],
    *,
    clinical_memory: TabClinicalMemory | None = None,
) -> bool:
    """Load pre-scanned studies (skip ScanWorker); ``False`` means the flush refused it."""
    if not self.measurement_persistence.flush():
        self.status_message.emit(tr("persistence.blocked_navigation"))
        self.persistence_blocked.emit()
        return False
    self._begin_study_switch()
    self._reset_thumbnail_queue()
    n_inst = sum(len(s.instances) for st in studies for s in st.series)
    logger.info("[CTRL] load_pre_scanned_studies: %d studies, %d instances", len(studies), n_inst)
    self._current_study_uid = None
    self._study_metrics_auto_filled = False
    self._studies = studies
    self.status_message.emit(tr_plural("status.studies_loaded", len(studies)))
    self._restore_measurement_studies(clinical_memory)
    return True


def snapshot_tab_clinical_memory(self: Any) -> TabClinicalMemory | None:
    """Park the active tab's typed values; ``None`` when disk is the authority."""
    if self.measurement_persistence.enabled:
        return None
    return TabClinicalMemory.capture(
        self._measurement_session,
        self._calculator_inputs,
        (study.study_uid for study in self._studies),
        dict(self._frame_time_overrides),
        self._strain_studies,
    )


def begin_study_switch(self: Any) -> None:
    analysis_jobs_of(self).invalidate()
    segmentation_jobs_of(self).invalidate()
    assist_jobs_of(self).invalidate()  # fusion is revoked by _clear_fusion_state below
    self._segment_in_progress = False
    self._cache_retained_studies = tuple(self._studies)
    self._study_load_generation += 1
    self._study_switching = True
    self._current_instance = None
    self._state_manager.set_playing(False)
    self._clear_fusion_state()
    self._strain_studies.clear()
    self._frame_time_overrides.clear()
    self._calculator_inputs.clear()
    if self.measurement_persistence.enabled:
        self.persistence_status.emit("loading")


def on_studies_scanned(self: Any, studies: Iterable[StudyMetadata]) -> None:
    self._studies = list(studies)
    count = len(self._studies)
    n_inst = sum(len(s.instances) for st in self._studies for s in st.series)
    logger.info("[CTRL] _on_studies_scanned: %d studies, %d instances", count, n_inst)
    elapsed_ms = (perf_counter() - self._scan_started_at) * 1000.0 if self._scan_started_at is not None else None
    if elapsed_ms is None:
        logger.info("scan_done studies=%d", count)
    else:
        logger.info("scan_done studies=%d duration_ms=%.2f", count, elapsed_ms)
    self._scan_started_at = None
    self.status_message.emit(tr_plural("status.studies_loaded", count))
    self._restore_measurement_studies()


def on_scan_failed(self: Any, message: str) -> None:
    self._cache_retained_studies = ()
    self._study_switching = False
    self._current_instance = self._state_manager.snapshot.instance
    self._current_study_uid = self._resolve_study_uid()
    if self.measurement_persistence.enabled:
        # The scan itself failed; "source" would blame the study sources instead.
        self.persistence_status.emit("scan")
    elapsed_ms = (perf_counter() - self._scan_started_at) * 1000.0 if self._scan_started_at is not None else None
    if elapsed_ms is None:
        logger.warning("scan_failed")
    else:
        logger.warning("scan_failed duration_ms=%.2f", elapsed_ms)
    self._scan_started_at = None
    self.status_message.emit(tr("status.scan_failed", message=message))
    self.scan_failed.emit(message)


def on_superseded_scan_failed(self: Any, message: str) -> None:
    """A scan that lost its generation slot failed.

    The controller's live state belongs to the load that superseded it
    (the tab the user switched to), so unlike ``_on_scan_failed`` this
    path must not touch ``_study_switching``/persistence bookkeeping —
    it only reports the failure so the waiting tab drops its «loading»
    mark (D-29 parallel tabs).
    """
    logger.warning("scan_failed (superseded): %s", message)
    self.status_message.emit(tr("status.scan_failed", message=message))
    self.scan_failed_background.emit(message)


def study_projection(
    self: Any,
    *,
    clip_modes: frozenset[str] = frozenset(),
    clip_view: str = "",
    protocol_id: str = "",
    authored: frozenset[str] = frozenset(),
) -> StudyProjection:
    """Проекция исследования (S-11) по текущему снимку (спека TP §8.6).

    Строится по study-wide снимку — тому же, что читает отчёт.  ``clip_modes``
    и ``clip_view`` описывают открытую вкладку (тонкий адаптер вьюера,
    ``presentation.viewer_clip_context``): их знает только вьюер, поэтому
    контроллер принимает их параметром, а не читает сам.  ``protocol_id`` и
    ``authored`` помечают ключи, заработанные активным протоколом
    (``ProtocolRunner.authored_keys``): они получают ``origin`` протокола и
    шаг считается выполненным (S-11), а не «из другого протокола».

    Без аргументов (сигнал ``study_projection_changed``) проекция несёт
    только значения и незакрытые требования снимка.
    """
    snapshot = self.compute_study_snapshot()
    return build_study_projection(
        snapshot or MeasurementSnapshot(),
        protocol_id=protocol_id,
        authored=authored,
        clip_modes=clip_modes,
        clip_view=clip_view,
    )
