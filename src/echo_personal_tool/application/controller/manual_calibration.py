"""Manual pixel spacing and patient metrics (extracted from AppController).

Manual calibration is the fallback for cine files without DICOM
spacing: invalid input is rejected with a stable code (this slot is
wired directly to ``calibration_completed``, so it must never raise
raw ``TypeError``/``ValueError`` into Qt).  Patient height/weight
edits and the DICOM-metrics reset recompute the metrics.
"""

from __future__ import annotations

import dataclasses
import logging
import math
from typing import Any

import numpy as np

from echo_personal_tool.domain.services.auto_depth_calibration import (
    try_auto_depth_calibration as _domain_try_auto_depth_calibration,
)
from echo_personal_tool.infrastructure.i18n import tr
from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure

logger = logging.getLogger(__name__)


def on_manual_calibration(w: Any, spacing: object) -> bool:
    """Apply manual pixel spacing; invalid input is rejected with a stable code.

    The slot is wired directly to ``calibration_completed``, so it must
    never raise raw ``TypeError``/``ValueError`` into Qt.
    """
    if w._study_switching:
        return False
    try:
        if not isinstance(spacing, tuple) or len(spacing) != 2:
            raise ValueError("calibration_invalid")
        row_spacing, col_spacing = float(spacing[0]), float(spacing[1])
        if not math.isfinite(row_spacing) or not math.isfinite(col_spacing) or row_spacing <= 0 or col_spacing <= 0:
            raise ValueError("calibration_invalid")
    except (TypeError, ValueError) as exc:
        # The message never surfaces: the log keeps only a stable code and
        # the UI shows a localized status without raw exception text.
        log_boundary_failure(logger, "calibration.manual", exc, code="invalid")
        w.status_message.emit(tr("status.calibration_required"))
        return False
    spacing_tuple = (row_spacing, col_spacing)
    w._state_manager.set_manual_pixel_spacing(spacing_tuple)
    study_uid = w._resolve_study_uid()
    instance = w._current_instance or w._state_manager.snapshot.instance
    if instance is not None:
        w._measurement_session.set_instance_spacing(study_uid, instance.sop_instance_uid, spacing_tuple)
    w._recompute_measurements()
    w.status_message.emit(tr("status.calibration_info", row=row_spacing, col=col_spacing))
    return True


def needs_manual_calibration(w: Any) -> bool:
    instance = w._current_instance
    if instance is None or instance.media_format == "dicom":
        return False
    state = w._state_manager.snapshot
    if state.manual_pixel_spacing is not None or state.manual_calibration is not None:
        return False
    study_uid = w._resolve_study_uid(instance)
    session = w._measurement_session.get(study_uid)
    if session.manual_pixel_spacing is not None:
        return False
    if dict(session.manual_spacing_by_instance).get(instance.sop_instance_uid) is not None:
        return False
    return True


def try_auto_depth_calibration(w: Any, frame: np.ndarray) -> bool:
    if not w.needs_manual_calibration():
        return False
    result = _domain_try_auto_depth_calibration(frame)
    if result is None:
        return False
    if not w.on_manual_calibration(result.spacing):
        return False
    w.status_message.emit(tr("status.calibration_ok"))
    return True


def on_patient_metrics_changed(
    w: Any,
    height_cm: float | None,
    weight_kg: float | None,
) -> None:
    study_uid = w._resolve_study_uid()
    if w._study_switching:
        return
    w._measurement_session.set_patient_metrics(study_uid, height_cm, weight_kg)
    w._recompute_measurements()


def patient_metric_sources(w: Any) -> tuple[str, str]:
    data = w._measurement_session.get(w._resolve_study_uid())
    return data.height_source, data.weight_source


def use_dicom_patient_metrics(w: Any) -> None:
    uid = w._resolve_study_uid()
    data = w._measurement_session.get(uid)
    w._measurement_session.restore(
        uid, dataclasses.replace(data, height_cm=None, weight_kg=None, height_source="unset", weight_source="unset")
    )
    instance = w._current_instance or w._state_manager.snapshot.instance
    if instance:
        w._measurement_session.fill_dicom_metrics(
            uid,
            instance.patient_height_m * 100 if instance.patient_height_m is not None else None,
            instance.patient_weight_kg,
        )
    w.measurement_persistence.changed(uid, w._measurement_session.get(uid))
    w._recompute_measurements()


def clear_manual_calibration(w: Any) -> None:
    if w._state_manager.snapshot.manual_pixel_spacing is None and w._resolve_study_uid() not in w._measurement_session:
        return
    study_uid = w._resolve_study_uid()
    session = w._measurement_session.get(study_uid)
    if w._state_manager.snapshot.manual_pixel_spacing is None and session.manual_pixel_spacing is None:
        return
    w._state_manager.clear_manual_pixel_spacing()
    instance = w._current_instance or w._state_manager.snapshot.instance
    if instance is not None:
        w._measurement_session.set_instance_spacing(
            study_uid, instance.sop_instance_uid, None, fallback_calibration=instance.calibration
        )
    w._recompute_measurements()
    w.status_message.emit(tr("status.calibration_reset"))
