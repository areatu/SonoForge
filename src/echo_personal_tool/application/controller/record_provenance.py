"""Stored-record freshness and adoption of persisted bases (seam 129)."""

from __future__ import annotations

import logging
from typing import Any, cast

from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.domain.calculators.models import CalculationsSnapshot
from echo_personal_tool.domain.models.measurements import LvefResult
from echo_personal_tool.domain.models.result_provenance import BsaBasis, BsaRecordStatus
from echo_personal_tool.domain.services.bsa_provenance import evaluate_bsa_record_status
from echo_personal_tool.domain.services.doppler_freshness import DopplerBasis
from echo_personal_tool.domain.services.provenance_notes import (
    evaluate_derived_record_status,
    evaluate_doppler_record_status,
    evaluate_simpson_record_status,
)
from echo_personal_tool.domain.services.simpson_freshness import SimpsonBasis
from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure

logger = logging.getLogger("echo_personal_tool.application.app_controller")


def bsa_record_status(v: Any, session: StudyMeasurementData, current: BsaBasis) -> BsaRecordStatus | None:
    """Provenance of the *stored* record against the BSA the study provides now.

    Only a study that backs onto a saved record can report anything: a live
    session that was never written must not be decorated with a warning
    about a record that does not exist (freshness applies only to saved records).
    """
    study_uid = v._resolve_study_uid()
    if study_uid not in v.measurement_persistence.loaded:
        return None
    return evaluate_bsa_record_status(session.bsa_basis, current)


def current_simpson_basis(
    v: Any, session: StudyMeasurementData, pixel_spacing: tuple[float, float] | None, lvef: LvefResult | None
) -> SimpsonBasis | None:
    try:
        from echo_personal_tool.domain.services.simpson_freshness import simpson_basis_from_contours

        method = lvef.method if lvef and lvef.method else ""
        calibration = session.active_calibration
        return simpson_basis_from_contours(session.contours, pixel_spacing, method=method, calibration=calibration)
    except Exception as exc:  # a stale contour set must not break the record  # noqa: BLE001
        log_boundary_failure(logger, "simpson.basis", exc, code="invalid", level=logging.DEBUG)
        return None


def simpson_record_status(v: Any, session: StudyMeasurementData, current: SimpsonBasis | None) -> object | None:
    study_uid = v._resolve_study_uid()
    if study_uid not in v.measurement_persistence.loaded:
        return None
    return evaluate_simpson_record_status(session.simpson_basis, current)


def current_doppler_basis(v: Any, session: StudyMeasurementData) -> DopplerBasis | None:
    try:
        from echo_personal_tool.domain.services.doppler_freshness import doppler_basis_from_dto

        dto = session.all_doppler_dto
        if dto is None or (not dto.peaks and not dto.intervals and not dto.traces):
            # No markers/traces -> no Doppler result -> nothing to report
            # Return an empty basis with no markers to let evaluator say None?
            # Instead return None to indicate no current Doppler.
            return None
        # Calibration of first instance (study-wide aggregation uses first)
        calibration = None
        instance_uid = ""
        if session.doppler_by_instance:
            instance_uid = session.doppler_by_instance[0][0]
            calibration = dict(session.doppler_calibration_by_instance).get(instance_uid)
        elif session.doppler_by_instance_frame:
            instance_uid = session.doppler_by_instance_frame[0][0]
            frame_idx = session.doppler_by_instance_frame[0][1]
            for uid, frm, cal in session.doppler_calibration_by_instance_frame:
                if uid == instance_uid and frm == frame_idx:
                    calibration = cal
                    break
        return doppler_basis_from_dto(dto, calibration, instance_uid)
    except Exception as exc:  # a stale DTO must not break the record  # noqa: BLE001
        log_boundary_failure(logger, "doppler.basis", exc, code="invalid", level=logging.DEBUG)
        return None


def doppler_record_status(v: Any, session: StudyMeasurementData, current: DopplerBasis | None) -> object | None:
    study_uid = v._resolve_study_uid()
    if study_uid not in v.measurement_persistence.loaded:
        return None
    return evaluate_doppler_record_status(session.doppler_basis, current)


def derived_record_status(v: Any, session: StudyMeasurementData, current: CalculationsSnapshot | None) -> object | None:
    study_uid = v._resolve_study_uid()
    if study_uid not in v.measurement_persistence.loaded:
        return None
    return evaluate_derived_record_status(session.derived_snapshot, current)


def on_record_saved(v: Any, study_uid: str, basis: object) -> None:
    """Adopt the bases the write froze, so RAM and disk agree (no reload needed)."""
    # persistence now emits a 4-tuple (bsa, simpson, doppler, derived)
    if isinstance(basis, tuple) and len(basis) == 4:
        bsa_basis, simpson_basis, doppler_basis, derived_snapshot = basis
        v._measurement_session.set_recorded_bsa_basis(study_uid, bsa_basis)
        v._measurement_session.set_recorded_simpson_basis(study_uid, simpson_basis)
        v._measurement_session.set_recorded_doppler_basis(study_uid, doppler_basis)
        v._measurement_session.set_recorded_derived_snapshot(study_uid, derived_snapshot)
    else:
        # Back-compat: old signal carried only BSA basis
        v._measurement_session.set_recorded_bsa_basis(study_uid, cast(BsaBasis | None, basis))
    v._recompute_measurements()
