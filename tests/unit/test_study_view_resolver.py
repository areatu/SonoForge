"""ML.5 study context is bounded, Qt-free and subordinate to physician choices."""

from dataclasses import replace

import pytest

from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.application.study_view_context import study_measurement_cues
from echo_personal_tool.domain.models import Contour, LinearMeasurement
from echo_personal_tool.domain.models.view_recognition import TTE_STANDARD_VIEWS as V
from echo_personal_tool.domain.models.view_recognition import ViewDecision
from echo_personal_tool.domain.models.view_recognition import ViewDecisionSource as Source
from echo_personal_tool.domain.services.study_view_resolver import (
    StudyViewClip,
    StudyViewCue,
    acquisition_seconds,
    resolve_study_views,
)
from echo_personal_tool.domain.services.view_recognition_workflow import ViewRecognitionWorkflow
from echo_personal_tool.infrastructure.view_decision_store import JsonViewDecisionStore
from tests.unit.test_view_recognition_workflow import InMemoryDecisionStore, StubRecognizer


def probabilities(**values):
    return tuple(float(values.get(v, 0)) for v in V)


def clip(series="ambiguous", **values):
    return StudyViewClip(series, probabilities(**(values or {"PLAX": 0.45, "A4C": 0.55})))


def manual(series, view="A2C"):
    return ViewDecision("study", series, view, Source.MANUAL, 1.0, None)


def test_measurements_can_resolve_an_ambiguous_view_but_cannot_count_repeats_as_evidence():
    item = clip()
    before = resolve_study_views([item])[0]
    cue = StudyViewCue(item.series_uid, "plax_linear")
    after = resolve_study_views([item], cues=[cue])[0]
    assert before.view == "UNKNOWN" and before.confidence == pytest.approx(0.55)
    assert after.view == "PLAX" and after.confidence >= 0.6
    assert after.source is Source.AUTO_STUDY_CONTEXT
    assert resolve_study_views([item], cues=[cue] * 100) == (after,)
    rv = clip(A4C=0.45, RV_A4C=0.45, PLAX=0.1)
    assert resolve_study_views([rv], cues=[StudyViewCue(rv.series_uid, "rv_measurement")])[0].view == "UNKNOWN"


def test_chronology_uses_time_then_instance_metadata_and_never_guesses_file_order():
    sequence = [
        replace(clip("first", PLAX=1.0), acquisition_time="093000", instance_number=3),
        replace(clip("middle", PSAX=0.56, A3C=0.44), acquisition_time="093010", instance_number=2),
        replace(clip("last", A4C=1.0), acquisition_time="093020", instance_number=1),
    ]
    result = resolve_study_views(sequence)
    assert result[1].view == "PSAX" and result[1].confidence > 0.6
    reversed_input = resolve_study_views(sequence[::-1])
    assert reversed_input == result[::-1]
    by_number = [replace(c, acquisition_time=None, instance_number=i) for i, c in enumerate(sequence)]
    assert resolve_study_views(by_number)[1].view == "PSAX"
    no_order = [replace(c, acquisition_time=None, instance_number=None) for c in sequence]
    assert resolve_study_views(no_order)[1].view == "UNKNOWN"


@pytest.mark.parametrize("view", ["UNKNOWN", "A2C", "TEE"])
def test_manual_decisions_are_hard_immutable_boundaries_even_outside_tte_taxonomy(view):
    item = clip()
    choice = manual(item.series_uid, view)
    result = resolve_study_views(
        [item], manual_decisions={item.series_uid: choice}, cues=[StudyViewCue(item.series_uid, "plax_linear")]
    )[0]
    assert result.view == view and result.confidence == 1 and result.source is Source.MANUAL
    assert choice == manual(item.series_uid, view)


@pytest.mark.parametrize("confidence", [0.6, 0.75, 0.95])
def test_confident_visual_views_survive_reversed_protocol_and_contradictory_measurements(confidence):
    items = [
        replace(clip("later", SUBCOSTAL=1.0), instance_number=1),
        replace(clip("middle", A3C=confidence, PLAX=1 - confidence), instance_number=2),
        replace(clip("earlier", PLAX=1.0), instance_number=3),
    ]
    result = resolve_study_views(items, cues=[StudyViewCue("middle", "plax_linear")])[1]
    assert result.view == "A3C" and result.confidence == confidence and result.source is Source.AUTO


@pytest.mark.parametrize(
    "item",
    [
        clip(PLAX=1 / 7, PSAX=1 / 7, A4C=1 / 7, RV_A4C=1 / 7, A2C=1 / 7, A3C=1 / 7, SUBCOSTAL=1 / 7),
        replace(clip(), visual_view="UNKNOWN"),
        replace(clip(), out_of_distribution=True),
    ],
)
def test_unknown_and_ood_are_never_promoted_even_with_measurements_and_manual_neighbours(item):
    series = [
        replace(clip("left", PLAX=1.0), instance_number=0),
        replace(item, instance_number=1),
        replace(clip("right", PLAX=1.0), instance_number=2),
    ]
    result = resolve_study_views(
        series,
        manual_decisions={"left": manual("left", "PLAX"), "right": manual("right", "PLAX")},
        cues=[StudyViewCue(item.series_uid, "plax_linear")],
    )[1]
    assert result.view == "UNKNOWN" and result.reason == "visual_unknown"


def test_study_workflow_and_json_store_do_not_overwrite_manual_decisions(tmp_path):
    store = JsonViewDecisionStore(tmp_path)
    choice = manual("ambiguous")
    store.save(choice)
    original = next(tmp_path.iterdir()).read_bytes()
    workflow = ViewRecognitionWorkflow(StubRecognizer("PLAX", 1.0), store)
    decisions = workflow.suggest_study([clip()], study_uid="study", cues=[StudyViewCue("ambiguous", "plax_linear")])
    assert decisions == (choice,) and next(tmp_path.iterdir()).read_bytes() == original
    automatic = replace(choice, view="PLAX", source=Source.AUTO_STUDY_CONTEXT)
    workflow.save_decision(automatic)
    store.save(automatic)
    assert store.load("study", "ambiguous") == choice
    contextual = replace(automatic, series_uid="new-series")
    store.save(contextual)
    assert store.load("study", "new-series") == contextual
    store.save(replace(choice, view="RV_A4C"))
    assert store.load("study", "ambiguous").view == "RV_A4C"
    empty = InMemoryDecisionStore()
    suggestions = ViewRecognitionWorkflow(StubRecognizer("PLAX", 1.0), empty).suggest_study(
        [clip()], study_uid="study", cues=[StudyViewCue("ambiguous", "plax_linear")]
    )
    assert suggestions[0].source is Source.AUTO_STUDY_CONTEXT and empty.load("study", "ambiguous") is None


def test_measurement_projection_is_series_bound_and_ignores_pending_and_unbound_values():
    measurements = (
        LinearMeasurement("LVIDd", 10.0, 5.0, start=(1, 2), end=(3, 4), sop_instance_uid="one"),
        LinearMeasurement("TAPSE", 10.0, 5.0, start=(1, 2), end=(3, 4), sop_instance_uid="two"),
        LinearMeasurement("TAPSE", 10.0, 5.0, sop_instance_uid="unbound"),
    )
    contours = (
        Contour("ES", chamber="LA", view="A4C", points=[(1, 2)] * 3, sop_instance_uid="one"),
        Contour("ES", chamber="LA", view="A2C", points=[(1, 2)] * 3, sop_instance_uid="three"),
        Contour("ED", chamber="RV", sop_instance_uid="four", review_pending=True),
    )
    data = StudyMeasurementData(linear_measurements=measurements, contours=contours)
    mapping = {"one": "series-one", "two": "series-two", "three": "series-three", "four": "series-four"}
    result = set(study_measurement_cues(data, mapping))
    assert result == {
        StudyViewCue("series-one", "plax_linear"),
        StudyViewCue("series-two", "rv_measurement"),
        StudyViewCue("series-one", "la_biplane"),
        StudyViewCue("series-three", "la_biplane"),
    }


@pytest.mark.parametrize(
    "time,seconds",
    [
        ("093012.125", 34212.125),
        ("23", 82800.0),
        ("0930", 34200.0),
        ("240001", None),
        ("12:30:00", None),
        ("090099", None),
        (None, None),
    ],
)
def test_dicom_time_validation(time, seconds):
    assert acquisition_seconds(time) == seconds


def test_invalid_probability_or_manual_identity_cannot_silently_change_the_study():
    for values in ((1.0, 2.0), (float("nan"),) * 7, (0.0,) * 7, (-1.0, 2.0, 0.0, 0.0, 0.0, 0.0, 0.0)):
        with pytest.raises(ValueError):
            resolve_study_views([replace(clip(), probabilities=values)])
    with pytest.raises(ValueError):
        resolve_study_views([clip(), clip()])
    with pytest.raises(ValueError):
        resolve_study_views([clip()], manual_decisions={"wrong": manual("ambiguous")})
    assert resolve_study_views([]) == ()


# ── decomposition evidence (audit 2026-12: CC 42 -> 4) ──────────────────────
# The resolver now runs as named stages. Each test pins one stage's contract so
# a future edit cannot silently reorder precedence or drop a bound.


def test_repeated_cue_rows_never_accumulate_and_stay_one_hot():
    """Evidence is capped per clip: 100 identical cues give the same prior as one."""
    item = clip()
    single = resolve_study_views([item], cues=[StudyViewCue(item.series_uid, "plax_linear")])[0]
    repeated = resolve_study_views([item], cues=[StudyViewCue(item.series_uid, "plax_linear")] * 100)[0]
    assert repeated == single


def test_manual_decision_outside_taxonomy_keeps_visual_probabilities():
    """A non-taxonomy manual label is a hard anchor but does not invent a posterior."""
    item = replace(clip(), instance_number=1)
    choice = manual(item.series_uid, "TEE")
    result = resolve_study_views([item], manual_decisions={item.series_uid: choice})[0]
    assert result.view == "TEE" and result.reason == "manual_locked" and result.confidence == 1.0
    # Every clip is bounded in size, so a hard anchor keeps a fixed-length row.
    assert len(result.probabilities) == len(V)


def test_automatic_decisions_are_not_hard_anchors():
    """Only MANUAL store decisions bind the resolver; AUTO suggestions are ignored."""
    item = replace(clip(), instance_number=1)
    automatic = replace(manual(item.series_uid, "A2C"), source=Source.AUTO)
    assert resolve_study_views([item], manual_decisions={item.series_uid: automatic}) == resolve_study_views([item])


def test_weak_visual_maximum_is_blocked_before_context_voting():
    """A uniform 1/7 distribution cannot be promoted even with a matching cue."""
    uniform = replace(clip(), probabilities=probabilities(**{v: 1 / 7 for v in V}))
    cue = StudyViewCue(uniform.series_uid, "plax_linear")
    result = resolve_study_views([uniform], cues=[cue])[0]
    assert result.view == "UNKNOWN" and result.reason == "visual_unknown"
    assert result.confidence == pytest.approx(1 / 7)


def test_reported_probabilities_follow_the_decision_source():
    """Context decisions report the posterior; visual decisions report the visuals."""
    item = replace(clip(), instance_number=1)
    cue = StudyViewCue(item.series_uid, "plax_linear")
    locked = replace(item, probabilities=probabilities(PLAX=0.9, A4C=0.1))
    locked_result = resolve_study_views([locked], cues=[cue])[0]
    assert locked_result.reason == "visual_locked"
    # A locked visual row is the input distribution, untouched by the cue prior.
    assert locked_result.probabilities == pytest.approx(probabilities(PLAX=0.9, A4C=0.1))

    contextual = resolve_study_views([item], cues=[cue])[0]
    assert contextual.source is Source.AUTO_STUDY_CONTEXT
    # A promoted context row is the posterior, which is not the visual (0.45, 0.55).
    assert contextual.probabilities != pytest.approx(probabilities(PLAX=0.45, A4C=0.55))
    assert sum(contextual.probabilities) == pytest.approx(1.0)


def test_configuration_bounds_are_rejected_by_the_stage_guard():
    """The bounded configuration range is a precondition, not a later surprise."""
    for kwargs in (
        {"threshold": 0.49},
        {"threshold": 0.86},
        {"protocol_strength": -0.01},
        {"protocol_strength": 0.51},
        {"measurement_strength": 1.01},
        {"measurement_strength": -0.01},
    ):
        with pytest.raises(ValueError):
            resolve_study_views([clip()], **kwargs)
