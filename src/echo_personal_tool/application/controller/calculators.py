"""Calculator inputs and heart-rate sources (extracted from AppController).

The calculators always read study-wide inputs: a continuity equation
combines the LVOT diameter from a parasternal clip with VTIs from
apical Doppler clips.  Heart rate prefers the DICOM ``HeartRate`` of
the newest LVOT clip and falls back to the cine estimate.  Manual
overrides are validated at the boundary and the BSA override is kept
with the study record.
"""

from __future__ import annotations

import logging
from typing import Any

from echo_personal_tool.application.calculator_inputs import (
    HeartRateCandidate,
    resolve_study_inputs,
)
from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.domain.calculators.engine import evaluate as evaluate_calculators
from echo_personal_tool.domain.calculators.models import SOURCE_DICOM, CalculationsSnapshot
from echo_personal_tool.domain.doppler_catalog import flow_site_from_trace_label
from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.domain.models.measurements import DopplerResults
from echo_personal_tool.domain.models.viewer_state import ViewerState

logger = logging.getLogger(__name__)


def compute_calculations(
    w: Any,
    doppler: DopplerResults | None,
    session: StudyMeasurementData,
    state: ViewerState,
    *,
    indexed: object | None = None,
) -> CalculationsSnapshot | None:
    """Evaluate the calculators over *study-wide* inputs.

    The overlay snapshot is scoped to the current clip, but a continuity
    equation combines the LVOT diameter from a parasternal clip with VTIs
    from apical Doppler clips — so the calculator always reads the whole
    session (``doppler`` is computed from the study-wide DTO by every
    caller).
    """
    study_uid = w._resolve_study_uid(state.instance)
    heart_rate = w._calculator_heart_rate(session, study_uid)
    inputs = resolve_study_inputs(
        doppler=doppler,
        indexed=indexed,
        linear_measurements=session.linear_measurements,
        height_cm=session.height_cm,
        weight_kg=session.weight_kg,
        height_source=session.height_source,
        weight_source=session.weight_source,
        heart_rate=heart_rate,
        manual=w._calculator_inputs.manual(study_uid),
    )
    if not any(item.available for item in inputs.values()):
        return None
    return evaluate_calculators(inputs)


def calculator_heart_rate(w: Any, session: StudyMeasurementData, study_uid: str | None) -> HeartRateCandidate | None:
    """HR for cardiac output: DICOM ``HeartRate`` of the LVOT VTI clip, else the cine estimate."""
    lvot_instances: list[str] = []
    for uid, dto in session.doppler_by_instance:
        if any(flow_site_from_trace_label(trace.label) == "LVOT" for trace in dto.traces):
            lvot_instances.append(uid)
    for uid, _frame, dto in session.doppler_by_instance_frame:
        if uid not in lvot_instances and any(flow_site_from_trace_label(trace.label) == "LVOT" for trace in dto.traces):
            lvot_instances.append(uid)
    # Newest clip first: the most recent LVOT trace is what the mean favours.
    for uid in reversed(lvot_instances):
        instance = w._instance_metadata(uid)
        if instance is not None and instance.heart_rate_bpm:
            return HeartRateCandidate(float(instance.heart_rate_bpm), SOURCE_DICOM, "HeartRate")
    estimate: HeartRateCandidate | None = w._calculator_inputs.hr_estimate(study_uid)
    return estimate


def instance_metadata(w: Any, sop_instance_uid: str) -> InstanceMetadata | None:
    current = w._current_instance
    if current is not None and current.sop_instance_uid == sop_instance_uid:
        found: InstanceMetadata | None = current
        return found
    for study in w._studies:
        for series in study.series:
            for instance in series.instances:
                if instance.sop_instance_uid == sop_instance_uid:
                    match: InstanceMetadata | None = instance
                    return match
    return None


def set_calculator_input(w: Any, input_id: str, value: float | None) -> None:
    """Override (or clear the override of) one calculator input for the open study."""
    if w._study_switching:
        return
    study_uid = w._resolve_study_uid()
    try:
        changed = w._calculator_inputs.set_manual(study_uid, input_id, value)
    except (KeyError, ValueError):
        # Input identifiers normally originate from a fixed UI registry, but
        # keep this boundary non-payload-bearing for injected/plugin calls.
        logger.warning("calculator input rejected")
        return
    if changed:
        if input_id == "bsa":
            # The BSA is the one calculator input stored with the study: the
            # panel label, the indexed values, the report and the PDF must
            # keep the clinician's number after a restart.
            w._measurement_session.set_manual_bsa(study_uid, value)
        # The session DTO is the persistence authority.  It contains only
        # the canonical primary number and a revision; the in-memory store
        # remains the resolver cache/UI mirror for this open study.
        w._measurement_session.set_manual_calculator_input(study_uid, input_id, value)
        w._recompute_measurements()


def record_heart_rate_estimate(w: Any, bpm: float, method: str) -> None:
    """Keep the cine HR estimate as a calculator source for the open study."""
    if bpm <= 0 or w._study_switching:
        return
    w._calculator_inputs.set_hr_estimate(w._resolve_study_uid(), bpm, method)
    w._recompute_measurements()
