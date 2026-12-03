"""Study resolution, calibration precedence and snapshot composition (seam 130)."""

from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from echo_personal_tool.application.controller.study_snapshot import (
    compute_study_snapshot,
    resolve_pixel_spacing,
    resolve_study_uid,
)
from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.domain.models import InstanceMetadata, LinearMeasurement
from echo_personal_tool.domain.models.measurements import MeasurementSnapshot
from echo_personal_tool.domain.models.viewer_state import ViewerState


def instance(uid="clip", series="series", path="a"):
    return InstanceMetadata(
        sop_instance_uid=uid,
        series_uid=series,
        modality="US",
        number_of_frames=1,
        pixel_spacing=(0.3, 0.4),
        frame_time_ms=33,
        series_description="",
        path=Path(path),
    )


def test_study_uid_prefers_exact_clip_before_ambiguous_series():
    a, b = instance(path="a"), instance(path="b")
    studies = [
        SimpleNamespace(study_uid="wrong", series=[SimpleNamespace(series_uid="series", instances=[a])]),
        SimpleNamespace(study_uid="right", series=[SimpleNamespace(series_uid="series", instances=[b])]),
    ]
    c = SimpleNamespace(
        _current_instance=b,
        _state_manager=SimpleNamespace(snapshot=SimpleNamespace(instance=None)),
        _studies=studies,
        _current_study_uid="fallback",
    )
    assert resolve_study_uid(c) == "right"
    assert resolve_study_uid(c, instance(uid="missing")) == "wrong"
    c._studies = []
    assert resolve_study_uid(c) == "fallback"
    c._current_study_uid = None
    assert resolve_study_uid(c) == "series"
    c._current_instance = None
    assert resolve_study_uid(c) == "__default__"


def test_spacing_precedence_and_invalid_values():
    state = ViewerState(instance=instance(), current_frame_index=0, total_frames=1, frame_time_ms=33, is_playing=False)
    assert resolve_pixel_spacing(None, state, (0.1, 0.2)) == ((0.1, 0.2), True)
    assert resolve_pixel_spacing(None, replace(state, manual_pixel_spacing=(0.5, 0.6)), (0.1, 0.2)) == (
        (0.5, 0.6),
        True,
    )
    assert resolve_pixel_spacing(None, state, (float("nan"), 1)) == ((0.3, 0.4), True)
    assert resolve_pixel_spacing(None, replace(state, instance=None), (0, 1)) == ((1.0, 1.0), False)


def test_snapshot_is_study_wide_and_passes_report_choices():
    state = ViewerState(instance=None, current_frame_index=0, total_frames=0, frame_time_ms=None, is_playing=False)
    session = StudyMeasurementData(linear_measurements=(LinearMeasurement("LVEDD", 10, 5),))
    builder = Mock(return_value=MeasurementSnapshot())
    c = SimpleNamespace(
        _state_manager=SimpleNamespace(snapshot=state),
        _measurement_session=SimpleNamespace(get=lambda uid: session),
        _resolve_study_uid=lambda: "study",
        _build_measurement_snapshot=builder,
    )
    result = compute_study_snapshot(c, report_choices={"a": "b"})
    assert result is not None
    assert builder.call_args.kwargs["linear_measurements"] == session.linear_measurements
    assert builder.call_args.kwargs["report_choices"] == {"a": "b"}
    assert result.imt_measurements == session.imt_measurements
    c._measurement_session.get = lambda uid: StudyMeasurementData()
    builder.reset_mock()
    assert compute_study_snapshot(c) is None
    builder.assert_not_called()
