"""EF agreement and error decomposition for segmentation benches (pure domain).

A bench that reports only "auto EF vs expert EF" cannot tell *where* an EF
error comes from. Two very different things can go wrong:

* **contour error** — the model draws a different border than the expert;
* **derivation error** — the EF formula itself (Simpson discs, monoplane vs
  biplane, annulus handling) disagrees with the reference EF even on perfect
  contours.

The control is to run the *identical* derivation over the **expert** contours
and compare that with an independent **reference** EF (the value reported in
the clinical study, measured by the cardiologist). Then:

* ``derivation``  = EF(expert contours) − reference EF
* ``model``       = EF(auto contours)   − EF(expert contours)
* ``total``       = EF(auto contours)   − reference EF  (≈ derivation + model)

If ``derivation`` is near zero, the whole residual error is the model's and
retraining is the lever; if it is large, fix the formula/annulus handling
first — no amount of training will close that gap.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass

#: 1.96 × SD — Bland–Altman 95 % limits of agreement.
_LOA_Z = 1.96


@dataclass(frozen=True)
class AgreementStats:
    """Bland–Altman style agreement of ``a`` against ``b`` (differences a − b)."""

    n: int
    bias: float
    sd: float
    loa_low: float
    loa_high: float
    median_abs_error: float
    mean_abs_error: float

    def to_dict(self) -> dict[str, float | int]:
        return {key: (round(value, 3) if isinstance(value, float) else value) for key, value in asdict(self).items()}


def agreement_stats(pairs: Iterable[tuple[float | None, float | None]]) -> AgreementStats | None:
    """Agreement over the complete ``(a, b)`` pairs; ``None`` when there are none."""
    diffs = [
        float(a) - float(b)
        for a, b in pairs
        if a is not None and b is not None and math.isfinite(float(a)) and math.isfinite(float(b))
    ]
    if not diffs:
        return None
    bias = statistics.fmean(diffs)
    sd = statistics.stdev(diffs) if len(diffs) > 1 else 0.0
    abs_diffs = [abs(d) for d in diffs]
    return AgreementStats(
        n=len(diffs),
        bias=bias,
        sd=sd,
        loa_low=bias - _LOA_Z * sd,
        loa_high=bias + _LOA_Z * sd,
        median_abs_error=statistics.median(abs_diffs),
        mean_abs_error=statistics.fmean(abs_diffs),
    )


def ef_error_decomposition(
    rows: Sequence[Mapping[str, object]],
    *,
    auto_key: str = "lvef_auto",
    expert_key: str = "lvef_gold",
    reference_key: str = "lvef_reference",
) -> dict[str, dict[str, float | int] | None]:
    """Split EF error into model / derivation / total components.

    Each row is one ED/ES pair with optional ``auto``, ``expert`` (same
    derivation on expert contours) and ``reference`` (clinically reported) EF.
    Components without data are ``None``.
    """

    def _value(row: Mapping[str, object], key: str) -> float | None:
        raw = row.get(key)
        return float(raw) if isinstance(raw, (int, float)) and not isinstance(raw, bool) else None

    def _stats(a_key: str, b_key: str) -> dict[str, float | int] | None:
        stats = agreement_stats((_value(row, a_key), _value(row, b_key)) for row in rows)
        return stats.to_dict() if stats is not None else None

    return {
        "model": _stats(auto_key, expert_key),
        "derivation": _stats(expert_key, reference_key),
        "total": _stats(auto_key, reference_key),
    }


def relative_bias(pairs: Iterable[tuple[float | None, float | None]]) -> float | None:
    """Median of (a − b)/b over complete pairs with b > 0 (e.g. ESV over-estimation)."""
    ratios = [(float(a) - float(b)) / float(b) for a, b in pairs if a is not None and b is not None and float(b) > 0.0]
    return statistics.median(ratios) if ratios else None
