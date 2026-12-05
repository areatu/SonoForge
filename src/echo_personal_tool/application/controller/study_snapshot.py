"""Resolve study context and assemble the study-wide snapshot (seam 130)."""

from __future__ import annotations

import dataclasses
import math
from collections.abc import Mapping
from typing import Any, cast

from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.domain.models.measurements import MeasurementSnapshot
from echo_personal_tool.domain.models.viewer_state import ViewerState


def resolve_pixel_spacing(
    v: Any,
    state: ViewerState,
    session_manual_spacing: tuple[float, float] | None = None,
) -> tuple[tuple[float, float], bool]:
    """Return spacing for calculations and whether it is calibrated (DICOM or manual)."""
    manual_spacing = state.manual_pixel_spacing or session_manual_spacing
    if manual_spacing is not None:
        row_spacing, col_spacing = manual_spacing
        if math.isfinite(row_spacing) and math.isfinite(col_spacing) and row_spacing > 0.0 and col_spacing > 0.0:
            return manual_spacing, True
    spacing = state.effective_pixel_spacing
    if spacing is not None:
        row_spacing, col_spacing = spacing
        if math.isfinite(row_spacing) and math.isfinite(col_spacing) and row_spacing > 0.0 and col_spacing > 0.0:
            return spacing, True
    return (1.0, 1.0), False


def resolve_study_uid(
    v: Any,
    instance: InstanceMetadata | None = None,
) -> str:
    active = instance or v._current_instance or v._state_manager.snapshot.instance
    if active is None:
        return "__default__"
    for study in v._studies:
        for series in study.series:
            if any(
                item.sop_instance_uid == active.sop_instance_uid and item.path == active.path
                for item in series.instances
            ):
                return cast(str, study.study_uid)
    for study in v._studies:
        for series in study.series:
            if series.series_uid == active.series_uid:
                return cast(str, study.study_uid)
            if any(item.sop_instance_uid == active.sop_instance_uid for item in series.instances):
                return cast(str, study.study_uid)
    if v._current_study_uid is not None:
        return cast(str, v._current_study_uid)
    return cast(str, active.series_uid)


def compute_study_snapshot(v: Any, *, report_choices: Mapping[str, str] | None = None) -> MeasurementSnapshot | None:
    """All clips of the study. For a report, resolve repeats before deriving any values."""
    state = v._state_manager.snapshot
    session = v._measurement_session.get(v._resolve_study_uid())
    if state.instance is None and not session.has_measurements:
        return None
    snapshot: MeasurementSnapshot = v._build_measurement_snapshot(
        contours=session.contours,
        linear_measurements=session.linear_measurements,
        doppler_dto=session.all_doppler_dto,
        display_doppler_dto=session.all_doppler_dto,
        state=state,
        session=session,
        vessel_measurements=session.vessel_measurements,
        report_choices=report_choices,
    )
    return dataclasses.replace(snapshot, imt_measurements=session.imt_measurements)
