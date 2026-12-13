"""Bounded soft study-context inference. No Qt, persistence, identifiers in logs or I/O.

Visual OOD/UNKNOWN and confident out-of-order clips cannot be overruled by a
protocol. Manual decisions are hard boundary conditions, not training labels.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

import numpy as np

from echo_personal_tool.domain.models.view_recognition import (
    TTE_STANDARD_VIEWS,
    UNKNOWN_VIEW,
    ViewDecision,
    ViewDecisionSource,
)


@dataclass(frozen=True)
class StudyViewClip:
    series_uid: str
    probabilities: tuple[float, ...]
    acquisition_time: str | None = None
    instance_number: int | None = None
    visual_view: str | None = None
    out_of_distribution: bool = False


@dataclass(frozen=True)
class StudyViewCue:
    series_uid: str
    kind: Literal["plax_linear", "rv_measurement", "la_biplane"]


@dataclass(frozen=True)
class StudyViewResolution:
    series_uid: str
    view: str
    confidence: float
    source: ViewDecisionSource
    probabilities: tuple[float, ...]
    reason: str


def acquisition_seconds(value: str | None) -> float | None:
    """DICOM TM only; never parse dates, locale strings or use filename order."""
    if not value:
        return None
    pieces = value.split(".")
    whole = pieces[0]
    if len(pieces) > 2 or len(whole) not in {2, 4, 6} or not whole.isdigit():
        return None
    if len(pieces) == 2 and (len(whole) != 6 or not pieces[1].isdigit() or len(pieces[1]) > 6):
        return None
    hour = int(whole[:2])
    minute = int(whole[2:4]) if len(whole) >= 4 else 0
    second = int(whole[4:6]) if len(whole) == 6 else 0
    if hour > 23 or minute > 59 or second > 59:
        return None
    return 3600.0 * hour + 60.0 * minute + second + (float("0." + pieces[1]) if len(pieces) == 2 else 0.0)


def _ordered(clips: Sequence[StudyViewClip]) -> tuple[list[int], bool]:
    times = [acquisition_seconds(c.acquisition_time) for c in clips]
    if all(t is not None for t in times):
        return sorted(
            range(len(clips)), key=lambda i: (times[i], clips[i].instance_number or 0, clips[i].series_uid)
        ), True
    if all(c.instance_number is not None for c in clips):
        return sorted(range(len(clips)), key=lambda i: (clips[i].instance_number, clips[i].series_uid)), True
    # No fabricated chronological relationship for incomplete metadata.
    return list(range(len(clips))), False


def _context_posteriors(emissions: np.ndarray, strength: float) -> np.ndarray:
    n, k = emissions.shape
    indices = np.arange(k)
    delta = indices[None, :] - indices[:, None]
    preference = np.where(delta == 0, 1.0, np.where(delta > 0, 1.0 / np.maximum(delta, 1), 0.1))
    transitions = np.exp(strength * preference)
    transitions /= transitions.sum(axis=1, keepdims=True)
    forward = np.zeros_like(emissions)
    backward = np.ones_like(emissions)
    forward[0] = emissions[0] / emissions[0].sum()
    for i in range(1, n):
        row = (forward[i - 1] @ transitions) * emissions[i]
        forward[i] = row / row.sum()
    for i in range(n - 2, -1, -1):
        row = transitions @ (emissions[i + 1] * backward[i + 1])
        backward[i] = row / row.sum()
    result = forward * backward
    return np.asarray(result / result.sum(axis=1, keepdims=True), dtype=float)


# A measurement cue may favour these views; the map is data, not control flow.
_CUE_VIEW_PREFERENCES: Mapping[str, tuple[str, ...]] = {
    "plax_linear": ("PLAX",),
    "rv_measurement": ("A4C", "RV_A4C"),
    "la_biplane": ("A4C", "A2C"),
}
# Below this visual probability a clip is never promoted by study context.
_MIN_VISUAL_PROMOTION = 0.35
# Study-context output is produced in the caller's input order.
_ROW_ORDER_PRESERVING_REASONS = frozenset({"visual_unknown", "visual_locked"})


def _check_configuration(
    clips: Sequence[StudyViewClip],
    *,
    threshold: float,
    protocol_strength: float,
    measurement_strength: float,
) -> None:
    """Reject a soft-context configuration outside its bounded, reviewed range."""
    if (
        not 0.5 <= threshold <= 0.85
        or not 0 <= protocol_strength <= 0.5
        or not 0 <= measurement_strength <= 1
        or len(clips) > 512
    ):
        raise ValueError("invalid study context configuration")


def _clip_probabilities(clips: Sequence[StudyViewClip]) -> np.ndarray | None:
    """Validate the visual emission matrix, or return ``None`` for an empty study."""
    if not clips:
        return None
    matrix = np.asarray([c.probabilities for c in clips], dtype=float)
    if (
        matrix.shape != (len(clips), len(TTE_STANDARD_VIEWS))
        or not np.isfinite(matrix).all()
        or np.any(matrix < 0)
        or not np.allclose(matrix.sum(axis=1), 1.0, atol=1e-6, rtol=0)
    ):
        raise ValueError("invalid study view probabilities/taxonomy")
    return matrix


def _validate_series_keys(clips: Sequence[StudyViewClip]) -> list[str]:
    """Every clip needs its own non-empty series key; duplicates would alias decisions."""
    ids = [c.series_uid for c in clips]
    if len(set(ids)) != len(ids) or any(not uid for uid in ids):
        raise ValueError("study context needs unique nonempty series keys")
    return ids


def _manual_anchors(
    manual_decisions: Mapping[str, ViewDecision] | None,
) -> dict[str, ViewDecision]:
    """Keep only explicit physician decisions; automatic ones are not boundaries."""
    manual = {
        key: decision
        for key, decision in (manual_decisions or {}).items()
        if decision.source is ViewDecisionSource.MANUAL
    }
    if any(key != decision.series_uid for key, decision in manual.items()):
        raise ValueError("manual decision identity mismatch")
    return manual


def _measurement_prior(
    cues: Sequence[StudyViewCue],
    ids: Sequence[str],
    probabilities: np.ndarray,
) -> np.ndarray:
    """One bounded prior row per clip that carries a measurement cue.

    Repeating the same cue fills the same row, so repeated measurements cannot
    accumulate pseudo-certainty.
    """
    prior = np.zeros_like(probabilities)
    for cue in cues:
        if cue.kind not in _CUE_VIEW_PREFERENCES or cue.series_uid not in ids:
            raise ValueError("invalid or unbound study measurement cue")
        row = ids.index(cue.series_uid)
        for view in _CUE_VIEW_PREFERENCES[cue.kind]:
            prior[row, TTE_STANDARD_VIEWS.index(view)] = 1.0
    return prior


def _blocked_clips(clips: Sequence[StudyViewClip], maxima: np.ndarray) -> list[bool]:
    """OOD, explicit visual UNKNOWN and weak maxima can never be promoted."""
    return [
        clip.out_of_distribution or clip.visual_view == UNKNOWN_VIEW or maxima[index] < _MIN_VISUAL_PROMOTION
        for index, clip in enumerate(clips)
    ]


def _with_manual_anchor(
    emissions: np.ndarray,
    row: int,
    decision: ViewDecision,
) -> None:
    """A manual taxonomy decision becomes a hard one-hot anchor for its clip."""
    emissions[row] = 0
    emissions[row, TTE_STANDARD_VIEWS.index(decision.view)] = 1.0


def _emissions(
    probabilities: np.ndarray,
    prior: np.ndarray,
    clips: Sequence[StudyViewClip],
    manual: Mapping[str, ViewDecision],
    blocked: Sequence[bool],
    measurement_strength: float,
) -> np.ndarray:
    """Visual likelihoods, bounded cue prior, then hard manual/blocked boundaries."""
    emissions: np.ndarray = np.maximum(probabilities, 1e-12) * np.exp(measurement_strength * prior)
    for index, clip in enumerate(clips):
        decision = manual.get(clip.series_uid)
        if decision is not None and decision.view in TTE_STANDARD_VIEWS:
            _with_manual_anchor(emissions, index, decision)
        elif blocked[index] or decision is not None:
            emissions[index] = 1.0
    return emissions


def _manual_resolution(clip: StudyViewClip, decision: ViewDecision) -> StudyViewResolution:
    return StudyViewResolution(
        series_uid=clip.series_uid,
        view=decision.view,
        confidence=1.0,
        source=ViewDecisionSource.MANUAL,
        probabilities=clip.probabilities,
        reason="manual_locked",
    )


def _blocked_resolution(clip: StudyViewClip, confidence: float) -> StudyViewResolution:
    return StudyViewResolution(
        series_uid=clip.series_uid,
        view=UNKNOWN_VIEW,
        confidence=confidence,
        source=ViewDecisionSource.AUTO,
        probabilities=clip.probabilities,
        reason="visual_unknown",
    )


def _locked_visual_resolution(clip: StudyViewClip, view: str, confidence: float) -> StudyViewResolution:
    return StudyViewResolution(
        series_uid=clip.series_uid,
        view=view,
        confidence=confidence,
        source=ViewDecisionSource.AUTO,
        probabilities=clip.probabilities,
        reason="visual_locked",
    )


def _context_resolution(
    clip: StudyViewClip,
    *,
    posterior_row: np.ndarray,
    visual_row: np.ndarray,
    threshold: float,
) -> StudyViewResolution:
    """Study-context vote; below threshold the honest answer is UNKNOWN."""
    index = int(posterior_row.argmax())
    confidence = float(posterior_row[index])
    view = TTE_STANDARD_VIEWS[index] if confidence >= threshold else UNKNOWN_VIEW
    # A posterior identical to the visuals means protocol evidence changed nothing.
    source = (
        ViewDecisionSource.AUTO
        if np.allclose(posterior_row, visual_row, atol=1e-9, rtol=0)
        else ViewDecisionSource.AUTO_STUDY_CONTEXT
    )
    reason = "study_context" if view != UNKNOWN_VIEW else "insufficient_evidence"
    return StudyViewResolution(
        series_uid=clip.series_uid,
        view=view,
        confidence=confidence,
        source=source,
        probabilities=clip.probabilities,
        reason=reason,
    )


def _resolution(
    clip: StudyViewClip,
    *,
    index: int,
    posterior: np.ndarray,
    probabilities: np.ndarray,
    maxima: np.ndarray,
    top: np.ndarray,
    blocked: Sequence[bool],
    manual: Mapping[str, ViewDecision],
    threshold: float,
) -> StudyViewResolution:
    """Pick the strongest honest answer for one clip.

    Precedence is documented, not incidental: a manual decision always wins, a
    blocked clip stays UNKNOWN, a confident visual label locks, and only then may
    study context be consulted.
    """
    decision = manual.get(clip.series_uid)
    if decision is not None:
        return _manual_resolution(clip, decision)
    if blocked[index]:
        return _blocked_resolution(clip, float(maxima[index]))
    if maxima[index] >= threshold:
        return _locked_visual_resolution(clip, TTE_STANDARD_VIEWS[top[index]], float(maxima[index]))
    return _context_resolution(
        clip,
        posterior_row=posterior[index],
        visual_row=probabilities[index],
        threshold=threshold,
    )


def _resolution_probabilities(
    resolution: StudyViewResolution,
    posterior_row: np.ndarray,
    visual_row: np.ndarray,
) -> StudyViewResolution:
    """Report the distribution the decision actually came from."""
    row = visual_row if resolution.reason in _ROW_ORDER_PRESERVING_REASONS else posterior_row
    return replace(resolution, probabilities=tuple(float(value) for value in row))


def resolve_study_views(
    clips: Sequence[StudyViewClip],
    *,
    manual_decisions: Mapping[str, ViewDecision] | None = None,
    cues: Sequence[StudyViewCue] = (),
    threshold: float = 0.6,
    protocol_strength: float = 0.45,
    measurement_strength: float = 0.8,
) -> tuple[StudyViewResolution, ...]:
    """Forward/backward soft protocol with capped evidence; output in INPUT order.

    No promotions with max visual p < .35, explicit UNKNOWN or OOD. Visual p
    >= threshold locks the label, even in reversed/skipped protocols. Neighbour and
    repeated measurement evidence cannot accumulate unbounded pseudo-certainty.
    Only explicit MANUAL store decisions become hard anchors (including UNKNOWN).
    """
    _check_configuration(
        clips,
        threshold=threshold,
        protocol_strength=protocol_strength,
        measurement_strength=measurement_strength,
    )
    probabilities = _clip_probabilities(clips)
    if probabilities is None:
        return ()
    ids = _validate_series_keys(clips)
    manual = _manual_anchors(manual_decisions)
    prior = _measurement_prior(cues, ids, probabilities)
    top = probabilities.argmax(axis=1)
    maxima = probabilities.max(axis=1)
    blocked = _blocked_clips(clips, maxima)
    emissions = _emissions(probabilities, prior, clips, manual, blocked, measurement_strength)
    order, chronological = _ordered(clips)
    posterior = _context_posteriors(emissions[order], protocol_strength if chronological else 0.0)
    posterior = posterior[np.argsort(order)]
    return tuple(
        _resolution_probabilities(
            _resolution(
                clip,
                index=index,
                posterior=posterior,
                probabilities=probabilities,
                maxima=maxima,
                top=top,
                blocked=blocked,
                manual=manual,
                threshold=threshold,
            ),
            posterior[index],
            probabilities[index],
        )
        for index, clip in enumerate(clips)
    )
