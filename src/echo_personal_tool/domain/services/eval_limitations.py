"""Explicit limitations for evaluation reports (pure domain).

A quality number without its caveats is easy to over-read: a median IoU on
twelve single-vendor A4C clips says little about A2C or another scanner. The
functions here derive the caveats *from the evaluated data itself*, so every
bench/eval report carries a machine-generated "what this does not show" list
next to its metrics instead of relying on someone remembering to write it.

Each :class:`Limitation` has a stable ``code`` (for tests and filtering), a
``severity`` (``info`` / ``warn`` / ``critical``), English and Russian text and
the observed value that triggered it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass

#: Below this many independent cases a median is anecdotal.
MIN_CASES = 30
#: Below this many validation samples a per-class recall is unstable.
MIN_CLASS_SAMPLES = 10
#: |median area ratio − 1| above this is a systematic over/under-enclosure.
AREA_BIAS_TOLERANCE = 0.10


@dataclass(frozen=True)
class Limitation:
    code: str
    severity: str
    message: str
    message_ru: str
    value: object = None

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def _median(values: Sequence[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    mid = len(ordered) // 2
    return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2.0


def _numbers(rows: Sequence[Mapping[str, object]], key: str, **match: object) -> list[float]:
    values: list[float] = []
    for row in rows:
        if any(row.get(k) != v for k, v in match.items()):
            continue
        raw = row.get(key)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            values.append(float(raw))
    return values


def _sample_limitations(rows: Sequence[Mapping[str, object]]) -> list[Limitation]:
    out: list[Limitation] = []
    cases = {str(row.get("instance") or row.get("study_id")) for row in rows}
    if len(cases) < MIN_CASES:
        out.append(
            Limitation(
                "small_sample",
                "warn",
                f"Only {len(cases)} independent clips; medians and rates have wide uncertainty (aim for ≥{MIN_CASES}).",
                f"Всего {len(cases)} независимых клипов; медианы и доли очень неточны (нужно ≥{MIN_CASES}).",
                len(cases),
            )
        )
    studies = {str(row.get("study_id")) for row in rows if row.get("study_id")}
    if studies and len(studies) < len(cases) / 2:
        out.append(
            Limitation(
                "clustered_cases",
                "info",
                f"{len(cases)} clips come from {len(studies)} studies; clips of one patient are not independent.",
                f"{len(cases)} клипов из {len(studies)} исследований; клипы одного пациента не независимы.",
                len(studies),
            )
        )
    return out


def _pipeline_limitations(rows: Sequence[Mapping[str, object]]) -> list[Limitation]:
    out: list[Limitation] = []
    total = len(rows)
    rejects = sum(1 for row in rows if row.get("reject"))
    if rejects:
        out.append(
            Limitation(
                "pipeline_rejects",
                "warn",
                f"{rejects}/{total} frames produced no usable contour; they are excluded from distance metrics.",
                f"{rejects}/{total} кадров без пригодного контура; они исключены из метрик расстояния.",
                rejects,
            )
        )
    crossed = sum(1 for row in rows if row.get("self_intersects"))
    if crossed:
        out.append(
            Limitation(
                "self_intersections",
                "critical" if crossed / max(total, 1) > 0.05 else "warn",
                f"{crossed}/{total} predicted contours self-intersect; their areas and volumes are unreliable.",
                f"{crossed}/{total} контуров самопересекаются; площади и объёмы по ним недостоверны.",
                crossed,
            )
        )
    px_only = sum(1 for row in rows if row.get("distance_unit") == "px")
    if px_only:
        out.append(
            Limitation(
                "no_pixel_spacing",
                "warn",
                f"{px_only} frames lack pixel spacing; their distances are in pixels and excluded from mm medians.",
                f"У {px_only} кадров нет калибровки; расстояния в пикселях и не входят в медианы в мм.",
                px_only,
            )
        )
    return out


def _gold_limitations(rows: Sequence[Mapping[str, object]]) -> list[Limitation]:
    sources = Counter(str(row.get("gold_source") or "") for row in rows if row.get("gold_source") is not None)
    total = sum(sources.values())
    ai_seeded = sum(count for source, count in sources.items() if source.startswith("ai"))
    if total and ai_seeded / total >= 0.5:
        return [
            Limitation(
                "gold_seeded_by_ai",
                "warn",
                f"{ai_seeded}/{total} expert contours were corrected from AI drafts; agreement is biased upwards (anchoring).",
                f"{ai_seeded}/{total} эталонов получены правкой ИИ-черновика; согласие завышено (эффект якоря).",
                round(ai_seeded / total, 3),
            )
        ]
    return []


def _coverage_limitations(rows: Sequence[Mapping[str, object]], expected_views: Sequence[str]) -> list[Limitation]:
    out: list[Limitation] = []
    views = {str(row.get("view")) for row in rows if row.get("view")}
    missing = [view for view in expected_views if view not in views]
    if missing:
        out.append(
            Limitation(
                "views_not_covered",
                "warn",
                f"No evaluated frames for {', '.join(missing)}; results do not transfer to those views.",
                f"Нет кадров для {', '.join(missing)}; результаты на эти проекции не переносятся.",
                missing,
            )
        )
    vendors = {str(row.get("vendor")) for row in rows if row.get("vendor")}
    if len(vendors) == 1:
        vendor = next(iter(vendors))
        out.append(
            Limitation(
                "single_vendor",
                "warn",
                f"All clips are from one scanner vendor ({vendor}); performance on other vendors is unknown.",
                f"Все клипы с аппаратов одного производителя ({vendor}); на других аппаратах качество неизвестно.",
                vendor,
            )
        )
    return out


def _bias_limitations(rows: Sequence[Mapping[str, object]]) -> list[Limitation]:
    out: list[Limitation] = []
    for phase in ("ED", "ES"):
        ratio = _median(_numbers(rows, "area_ratio", phase=phase))
        if ratio is not None and abs(ratio - 1.0) > AREA_BIAS_TOLERANCE:
            word = "over" if ratio > 1.0 else "under"
            word_ru = "больше" if ratio > 1.0 else "меньше"
            out.append(
                Limitation(
                    f"area_bias_{phase.lower()}",
                    "warn",
                    f"At {phase} predicted areas are systematically {word}-enclosed (median ratio {ratio:.2f}); volumes and EF are biased.",
                    f"В {phase} площадь контура систематически {word_ru} эталона (медиана {ratio:.2f}); объёмы и ФВ смещены.",
                    round(ratio, 3),
                )
            )
    ed = _median(_numbers(rows, "p2c_median_mm", phase="ED"))
    es = _median(_numbers(rows, "p2c_median_mm", phase="ES"))
    if ed and es and es > ed * 1.25:
        out.append(
            Limitation(
                "es_harder_than_ed",
                "info",
                f"End-systolic borders are less accurate than end-diastolic ({es:.2f} vs {ed:.2f} mm).",
                f"Конечно-систолические границы определяются хуже диастолических ({es:.2f} против {ed:.2f} мм).",
                round(es - ed, 3),
            )
        )
    return out


def _ef_limitations(rows: Sequence[Mapping[str, object]]) -> list[Limitation]:
    pairs = [row for row in rows if row.get("pair_complete")]
    if not pairs:
        return []
    with_reference = [row for row in pairs if isinstance(row.get("lvef_reference"), (int, float))]
    if not with_reference:
        return [
            Limitation(
                "no_reference_ef",
                "info",
                "No clinically reported EF in the bench data; formula error cannot be separated from contour error.",
                "Нет клинически измеренной ФВ; ошибку формулы нельзя отделить от ошибки контура.",
                0,
            )
        ]
    return []


def segmentation_limitations(
    rows: Sequence[Mapping[str, object]],
    *,
    expected_views: Sequence[str] = ("A4C", "A2C"),
) -> list[Limitation]:
    """Caveats derived from per-frame segmentation bench rows."""
    if not rows:
        return [Limitation("no_data", "critical", "No frames were evaluated.", "Ни один кадр не оценён.", 0)]
    return [
        *_sample_limitations(rows),
        *_pipeline_limitations(rows),
        *_gold_limitations(rows),
        *_coverage_limitations(rows, expected_views),
        *_bias_limitations(rows),
        *_ef_limitations(rows),
    ]


def classification_limitations(
    class_counts: Mapping[str, int],
    *,
    vendors: Sequence[str] = (),
) -> list[Limitation]:
    """Caveats for a view-classification report given evaluated samples per class."""
    out: list[Limitation] = []
    total = sum(class_counts.values())
    if total < MIN_CASES * 3:
        out.append(
            Limitation(
                "small_sample",
                "warn",
                f"Only {total} evaluated clips; top-1 accuracy has wide uncertainty.",
                f"Оценено всего {total} клипов; точность top-1 очень неточна.",
                total,
            )
        )
    absent = sorted(view for view, count in class_counts.items() if count == 0)
    if absent:
        out.append(
            Limitation(
                "classes_without_samples",
                "warn",
                f"No evaluation samples for {', '.join(absent)}; their recall is undefined, not 0.",
                f"Нет примеров для {', '.join(absent)}; их полнота не определена (а не равна 0).",
                absent,
            )
        )
    sparse = sorted(view for view, count in class_counts.items() if 0 < count < MIN_CLASS_SAMPLES)
    if sparse:
        out.append(
            Limitation(
                "sparse_classes",
                "warn",
                f"Fewer than {MIN_CLASS_SAMPLES} samples for {', '.join(sparse)}; one error moves recall by ≥10 points.",
                f"Меньше {MIN_CLASS_SAMPLES} примеров для {', '.join(sparse)}; одна ошибка меняет полноту на ≥10 п.п.",
                sparse,
            )
        )
    distinct = sorted({vendor for vendor in vendors if vendor})
    if len(distinct) == 1:
        out.append(
            Limitation(
                "single_vendor",
                "warn",
                f"All clips are from one scanner vendor ({distinct[0]}); other vendors are untested.",
                f"Все клипы с аппаратов одного производителя ({distinct[0]}); другие не проверены.",
                distinct[0],
            )
        )
    return out
