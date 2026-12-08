"""Boundary properties of ``measurement_codec.validate_data``.

``validate_data`` is a table of small rule families (``_DATA_VALIDATORS``)
that run in a fixed order; the first violated rule decides the safe error
code of the document.  These tests pin the *edges* of every bounded field —
the last accepted value and the first rejected one — and the priority
between codes (``source`` before ``limit`` before a later ``invalid``), so
a reordering or an off-by-one in a refactor fails here, not on a patient
document.
"""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.domain.models.doppler import DopplerMeasurementDTO, DopplerPeakMarker, DopplerTrace
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.domain.models.manual_calculator_input import ManualCalculatorInput
from echo_personal_tool.domain.models.result_provenance import (
    CalibrationRef,
    InputReference,
    MethodIdentity,
    ResultProvenance,
    ResultQC,
)
from echo_personal_tool.domain.services.doppler_repeats import MAX_REPEATS_PER_PARAMETER
from echo_personal_tool.infrastructure import measurement_codec
from echo_personal_tool.infrastructure.measurement_codec import (
    FIELDS,
    MAX_MANUAL_BSA_M2,
    MeasurementStorageError,
    validate_data,
)

SOP = "1.2.3.4"
SOURCES = {SOP: {"frames": 1}}
EMPTY = StudyMeasurementData()

#: Fixed, reproducible examples: these are boundary contracts, not exploration.
boundary = settings(max_examples=60, deadline=None, derandomize=True)


def _code(data: StudyMeasurementData, sources: dict | None = None) -> str | None:
    """The storage error code of ``data``, or ``None`` when it is accepted."""
    try:
        validate_data(data, SOURCES if sources is None else sources)
    except MeasurementStorageError as exc:
        return str(exc)
    return None


def _peaks(count: int, label: str = "E", *, same_id: bool = False) -> tuple[DopplerPeakMarker, ...]:
    return tuple(DopplerPeakMarker(label, 10.0 * i, -50.0, "" if same_id else f"id-{i}") for i in range(count))


def _with_doppler(dto: DopplerMeasurementDTO) -> StudyMeasurementData:
    return replace(EMPTY, doppler_by_instance=((SOP, dto),))


def _with_provenance(*provenance: ResultProvenance) -> StudyMeasurementData:
    return replace(EMPTY, result_provenance=provenance)


def _provenance(result_id: str = "lvef", **changes: object) -> ResultProvenance:
    return replace(ResultProvenance(result_id, MethodIdentity("simpson_biplane")), **changes)


def _linear(uid: str = SOP) -> LinearMeasurement:
    return LinearMeasurement("LVEDD", 10.0, 5.0, 0, (1.0, 2.0), (3.0, 4.0), uid)


# ── body metrics ────────────────────────────────────────────────────────────

BODY_METRICS = [("height_cm", "height_source", 300), ("weight_kg", "weight_source", 700)]


@pytest.mark.parametrize(("value_field", "source_field", "limit"), BODY_METRICS)
@boundary
@given(fraction=st.floats(min_value=0, max_value=1, exclude_min=True))
def test_body_metric_inside_its_range_is_accepted(
    value_field: str, source_field: str, limit: int, fraction: float
) -> None:
    data = replace(EMPTY, **{value_field: fraction * limit, source_field: "manual"})
    assert _code(data) is None


@pytest.mark.parametrize(("value_field", "source_field", "limit"), BODY_METRICS)
@boundary
@given(data=st.data())
def test_body_metric_above_its_limit_is_invalid(
    value_field: str, source_field: str, limit: int, data: st.DataObject
) -> None:
    value = data.draw(st.floats(min_value=limit, exclude_min=True, allow_nan=False))
    assert _code(replace(EMPTY, **{value_field: value, source_field: "manual"})) == "invalid"


@pytest.mark.parametrize(("value_field", "source_field", "limit"), BODY_METRICS)
@boundary
@given(value=st.floats(max_value=0, allow_nan=False))
def test_body_metric_that_is_not_positive_is_invalid(
    value_field: str, source_field: str, limit: int, value: float
) -> None:
    assert _code(replace(EMPTY, **{value_field: value, source_field: "manual"})) == "invalid"


@pytest.mark.parametrize(("value_field", "source_field"), [(v, s) for v, s, _ in BODY_METRICS])
@pytest.mark.parametrize(
    ("value", "source", "expected"),
    [
        (None, "unset", None),
        (None, "cleared", None),
        (170.0, "dicom", None),
        (None, "manual", "invalid"),  # a manual source with no value
        (None, "dicom", "invalid"),
        (70.0, "cleared", "invalid"),  # a value the user cleared
        (70.0, "unset", "invalid"),
        (70.0, "typed", "invalid"),  # an unknown source
    ],
)
def test_body_metric_value_is_present_exactly_when_its_source_has_one(
    value_field: str, source_field: str, value: float | None, source: str, expected: str | None
) -> None:
    assert _code(replace(EMPTY, **{value_field: value, source_field: source})) == expected


# ── manual BSA ──────────────────────────────────────────────────────────────


@boundary
@given(bsa=st.floats(min_value=0, max_value=MAX_MANUAL_BSA_M2, exclude_min=True))
def test_manual_bsa_in_its_range_is_accepted(bsa: float) -> None:
    assert _code(replace(EMPTY, manual_bsa_m2=bsa)) is None


@boundary
@given(bsa=st.floats(allow_nan=False).filter(lambda v: not 0 < v <= MAX_MANUAL_BSA_M2))
def test_manual_bsa_outside_its_range_is_invalid(bsa: float) -> None:
    assert _code(replace(EMPTY, manual_bsa_m2=bsa)) == "invalid"


# ── Doppler repeats ─────────────────────────────────────────────────────────


@boundary
@given(count=st.integers(min_value=1, max_value=MAX_REPEATS_PER_PARAMETER))
def test_repeats_up_to_the_limit_are_accepted(count: int) -> None:
    assert _code(_with_doppler(DopplerMeasurementDTO(_peaks(count), (), ()))) is None


@boundary
@given(count=st.integers(min_value=MAX_REPEATS_PER_PARAMETER + 1, max_value=4 * MAX_REPEATS_PER_PARAMETER))
def test_repeats_over_the_limit_are_a_limit_error(count: int) -> None:
    assert _code(_with_doppler(DopplerMeasurementDTO(_peaks(count), (), ()))) == "limit"


def test_the_repeat_limit_counts_each_label_on_its_own() -> None:
    peaks = _peaks(MAX_REPEATS_PER_PARAMETER, "E") + _peaks(MAX_REPEATS_PER_PARAMETER, "A")
    assert _code(_with_doppler(DopplerMeasurementDTO(peaks, (), ()))) is None


def test_the_repeat_limit_counts_peaks_and_traces_separately() -> None:
    traces = tuple(
        DopplerTrace("E", ((0.0, -20.0), (30.0, -50.0)), measurement_id=f"t-{i}")
        for i in range(MAX_REPEATS_PER_PARAMETER)
    )
    dto = DopplerMeasurementDTO(_peaks(MAX_REPEATS_PER_PARAMETER), (), traces)
    assert _code(_with_doppler(dto)) is None


@boundary
@given(count=st.integers(min_value=2, max_value=MAX_REPEATS_PER_PARAMETER))
def test_two_markers_of_one_label_without_ids_are_ambiguous(count: int) -> None:
    assert _code(_with_doppler(DopplerMeasurementDTO(_peaks(count, same_id=True), (), ()))) == "invalid"


@pytest.mark.parametrize(("length", "expected"), [(256, None), (257, "invalid")])
def test_repeat_label_and_id_are_bounded(length: int, expected: str | None) -> None:
    long_label = (DopplerPeakMarker("x" * length, 0.0, -50.0, "id"),)
    long_id = (DopplerPeakMarker("E", 0.0, -50.0, "x" * length),)
    assert _code(_with_doppler(DopplerMeasurementDTO(long_label, (), ()))) == expected
    assert _code(_with_doppler(DopplerMeasurementDTO(long_id, (), ()))) == expected


@pytest.mark.parametrize(
    ("mode", "expected"), [("", None), ("CW", None), ("PW", None), ("TDI", None), ("HPRF", "invalid")]
)
def test_repeat_mode_is_a_known_acquisition_mode(mode: str, expected: str | None) -> None:
    peak = (DopplerPeakMarker("E", 0.0, -50.0, "id", mode),)
    assert _code(_with_doppler(DopplerMeasurementDTO(peak, (), ()))) == expected


# ── manual calculator inputs ────────────────────────────────────────────────


@boundary
@given(count=st.integers(min_value=65, max_value=200))
def test_more_than_64_manual_inputs_is_a_limit_error(count: int) -> None:
    # The count is checked before any single input, even an unknown one.
    inputs = tuple(ManualCalculatorInput(f"unknown-{i}", 1.0) for i in range(count))
    assert _code(replace(EMPTY, manual_calculator_inputs=inputs)) == "limit"


@boundary
@given(count=st.integers(min_value=1, max_value=64))
def test_up_to_64_manual_inputs_is_not_a_limit_error(count: int) -> None:
    inputs = tuple(ManualCalculatorInput(f"unknown-{i}", 1.0) for i in range(count))
    assert _code(replace(EMPTY, manual_calculator_inputs=inputs)) == "invalid"  # unknown ids, not the count


@boundary
@given(value=st.floats(min_value=0.0, max_value=40.0))
def test_manual_input_in_its_editor_range_is_accepted(value: float) -> None:
    assert _code(replace(EMPTY, manual_calculator_inputs=(ManualCalculatorInput("rap", value),))) is None


@boundary
@given(value=st.floats().filter(lambda v: not 0.0 <= v <= 40.0))
def test_manual_input_outside_its_editor_range_is_invalid(value: float) -> None:
    assert _code(replace(EMPTY, manual_calculator_inputs=(ManualCalculatorInput("rap", value),))) == "invalid"


@pytest.mark.parametrize(
    ("revision", "expected"), [(0, "invalid"), (1, None), (1_000_000_000, None), (1_000_000_001, "invalid")]
)
def test_manual_input_revision_is_bounded(revision: int, expected: str | None) -> None:
    manual = ManualCalculatorInput("rap", 8.0, revision=revision)
    assert _code(replace(EMPTY, manual_calculator_inputs=(manual,))) == expected


@pytest.mark.parametrize("input_id", ["", "x" * 65])
def test_manual_input_id_is_required_and_bounded(input_id: str) -> None:
    manual = ManualCalculatorInput(input_id, 8.0)
    assert _code(replace(EMPTY, manual_calculator_inputs=(manual,))) == "invalid"


def test_a_manual_input_is_stored_once() -> None:
    inputs = (ManualCalculatorInput("rap", 8.0), ManualCalculatorInput("rap", 9.0))
    assert _code(replace(EMPTY, manual_calculator_inputs=inputs)) == "invalid"


# ── result provenance ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("result_id", "expected"), [("", "invalid"), ("x", None), ("x" * 256, None), ("x" * 257, "invalid")]
)
def test_result_id_is_required_and_bounded(result_id: str, expected: str | None) -> None:
    assert _code(_with_provenance(_provenance(result_id))) == expected


def test_a_result_has_one_provenance_record() -> None:
    assert _code(_with_provenance(_provenance("lvef"), _provenance("lvef"))) == "invalid"


#: (field, factory of one item, the largest accepted count).
COUNTED = [
    ("freshness_reasons", lambda i: f"reason-{i}", 16),
    ("inputs", lambda i: InputReference(f"m-{i}"), 1000),
    ("calibration", lambda i: CalibrationRef("pixel"), 32),
]


@pytest.mark.parametrize(("field", "item", "limit"), COUNTED)
@boundary
@given(over=st.integers(min_value=-3, max_value=3))
def test_provenance_collections_are_bounded(field: str, item, limit: int, over: int) -> None:
    count = limit + over
    prov = _provenance(**{field: tuple(item(i) for i in range(count))})
    assert _code(_with_provenance(prov)) == ("limit" if count > limit else None)


@boundary
@given(over=st.integers(min_value=-3, max_value=3))
def test_qc_reasons_are_bounded(over: int) -> None:
    count = 16 + over
    prov = _provenance(qc=ResultQC(reasons=tuple(f"r-{i}" for i in range(count))))
    assert _code(_with_provenance(prov)) == ("limit" if count > 16 else None)


#: (provenance changes at the length limit, the same one character longer).
LENGTHS = [
    ("units", 64),
    ("family", 64),
    ("definition", 1024),
]


@pytest.mark.parametrize(("field", "limit"), LENGTHS)
@boundary
@given(over=st.integers(min_value=-2, max_value=2))
def test_provenance_strings_are_bounded(field: str, limit: int, over: int) -> None:
    prov = _provenance(**{field: "x" * (limit + over)})
    assert _code(_with_provenance(prov)) == ("invalid" if over > 0 else None)


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"method": MethodIdentity("")}, "invalid"),
        ({"method": MethodIdentity("m", semantics_version=100)}, None),
        ({"method": MethodIdentity("m", semantics_version=101)}, "invalid"),
        ({"method": MethodIdentity("m", model_hash="x" * 257)}, "invalid"),
        ({"freshness": "fresh"}, None),
        ({"freshness": "rotten"}, "invalid"),
        ({"freshness_reasons": ("x" * 65,)}, "invalid"),
        ({"inputs": (InputReference(""),)}, "invalid"),
        ({"inputs": (InputReference("m", revision=-1),)}, "invalid"),
        ({"calibration": (CalibrationRef("pixel", version="x" * 65),)}, "invalid"),
        ({"qc": ResultQC(status="valid")}, None),
        ({"qc": ResultQC(status="great")}, "invalid"),
        ({"qc": ResultQC(fallback="x" * 257)}, "invalid"),
    ],
)
def test_provenance_fields_are_checked(changes: dict, expected: str | None) -> None:
    assert _code(_with_provenance(_provenance(**changes))) == expected


# ── rule priority ───────────────────────────────────────────────────────────


def test_an_unknown_source_is_reported_before_a_repeat_limit() -> None:
    data = replace(
        _with_doppler(DopplerMeasurementDTO(_peaks(MAX_REPEATS_PER_PARAMETER + 1), (), ())),
        linear_measurements=(_linear("9.9.9"),),
    )
    assert _code(data) == "source"


def test_a_repeat_limit_is_reported_before_a_bad_provenance() -> None:
    data = replace(
        _with_doppler(DopplerMeasurementDTO(_peaks(MAX_REPEATS_PER_PARAMETER + 1), (), ())),
        result_provenance=(_provenance(""),),
    )
    assert _code(data) == "limit"


def test_a_bad_body_metric_is_reported_before_a_manual_input_limit() -> None:
    inputs = tuple(ManualCalculatorInput(f"unknown-{i}", 1.0) for i in range(65))
    data = replace(EMPTY, height_cm=301.0, height_source="manual", manual_calculator_inputs=inputs)
    assert _code(data) == "invalid"


def test_a_multiframe_caliper_without_its_frame_is_a_source_error() -> None:
    data = replace(EMPTY, linear_measurements=(replace(_linear(), frame_index=None),))
    assert _code(data, {SOP: {"frames": 5}}) == "source"
    assert _code(data, {SOP: {"frames": 1}}) is None


@pytest.mark.parametrize(("frame", "expected"), [(0, None), (4, None), (5, "source"), (-1, "source")])
def test_a_caliper_frame_must_exist_in_its_clip(frame: int, expected: str | None) -> None:
    data = replace(EMPTY, linear_measurements=(replace(_linear(), frame_index=frame),))
    assert _code(data, {SOP: {"frames": 5}}) == expected


def test_instance_collections_are_checked_in_a_stable_order() -> None:
    # The table iterates every ``*_by_instance*`` field, independent of string hashing.
    fields = measurement_codec._INSTANCE_FIELDS
    assert list(fields) == sorted(fields)
    assert set(fields) == {name for name in FIELDS if "by_instance" in name}


def test_an_instance_entry_is_stored_once() -> None:
    data = replace(EMPTY, mmode_time_by_instance=((SOP, 2.0), (SOP, 3.0)))
    assert _code(data) == "invalid"
    assert _code(replace(EMPTY, mmode_time_by_instance=(("9.9.9", 2.0),))) == "source"
