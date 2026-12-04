"""Measurement persistence lifecycle and explicit reset (seam 137)."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application import training_archive_runtime
from echo_personal_tool.application.composition import analysis_jobs_of, assist_jobs_of, segmentation_jobs_of
from echo_personal_tool.application.tab_clinical_memory import TabClinicalMemory, adopt_loaded_bsa
from echo_personal_tool.infrastructure.i18n import tr


def restore_measurement_studies(self: Any, clinical_memory: TabClinicalMemory | None = None) -> None:
    self._measurement_session.clear()
    if clinical_memory is not None and not self.measurement_persistence.enabled:
        clinical_memory.restore_into(self._measurement_session, self._calculator_inputs)
        self._frame_time_overrides = dict(clinical_memory.frame_time_overrides)
        self._strain_studies = dict(clinical_memory.strain_studies)
    generation = self._study_load_generation
    studies = list(self._studies)

    def ready() -> None:
        if generation != self._study_load_generation:
            return
        adopt_loaded_bsa(self.measurement_persistence.loaded, self._measurement_session, self._calculator_inputs)
        # The gallery's first selection must not flush the previous viewer's
        # annotations into the new store (or under a fallback Series UID).
        self._state_manager.clear_instance(emit=False)
        self._study_switching = False
        self.studies_loaded.emit(studies)
        self._cache_retained_studies = ()

    self.measurement_persistence.load(studies, ready)


def on_persisted_measurements_restored(self: Any, study_uid: str) -> None:
    """Hydrate persisted manual overrides before any calculator recompute.

    A legacy record carries no entries, which deliberately clears an old
    in-memory override instead of guessing a default.  The DTO's input id,
    canonical unit/bounds and manual origin were checked by the codec before
    this signal was emitted.
    """
    data = self._measurement_session.get(study_uid)
    self._calculator_inputs.restore_manual(
        study_uid,
        {entry.input_id: entry.value for entry in data.manual_calculator_inputs},
    )
    if not self._study_switching and study_uid == self._resolve_study_uid():
        self._recompute_measurements()


def set_measurement_persistence_enabled(self: Any, enabled: bool) -> None:
    """Runtime toggle from the Settings dialog — applies without a restart.

    Disabling stops tracking (the caller settles unsaved edits first, see
    MainWindow); enabling reads the saved records of already open studies
    into the persistence contexts without touching the live session — a
    record found this way raises a RAM-vs-disk resolution.
    """
    persistence = self.measurement_persistence
    if persistence.enabled == enabled:
        return
    if not enabled:
        persistence.disable()
        return
    persistence.enable()
    if self._studies:
        self._adopt_open_studies_for_persistence()


def adopt_open_studies_for_persistence(self: Any) -> None:
    generation = self._study_load_generation
    studies = list(self._studies)

    def ready() -> None:
        if generation != self._study_load_generation:
            return
        conflicts = sorted(self.measurement_persistence.restore_conflicts)
        if conflicts:
            self.persistence_conflict.emit(conflicts)

    self.measurement_persistence.load(studies, ready, restore=set())


def reset_measurements_and_calibration(self: Any) -> None:
    if self._study_switching:
        return
    study_uid = self._resolve_study_uid()
    analysis_jobs_of(self).invalidate()
    segmentation_jobs_of(self).invalidate()
    assist_jobs_of(self).invalidate()
    self._clear_fusion_state()  # a pending fusion must not publish into the reset document
    self._study_load_generation += 1  # invalidate pending analysis results after an explicit reset
    self.measurement_persistence.barrier(study_uid)
    self._measurement_session.reset_measurements(study_uid)
    training_archive_runtime.reset_archive(self, study_uid)
    self._strain_studies.pop(study_uid, None)
    self._calculator_inputs.clear_study(study_uid)
    self._state_manager.reset_measurement_inputs()
    self._recompute_measurements()
    self.status_message.emit(tr("status.measurements_reset"))
