"""Human-readable formatting of DICOM patient/study attributes (pure helpers).

The Orthanc loader shows a dense list of studies; raw DICOM values such as
``"ИВАНОВ^ИВАН^ИВАНОВИЧ"``, ``"20240404"`` or ``"67"`` age codes are hostile to
reading.  Everything in this module is a pure function with no Qt dependency so
it can be unit-tested and reused by any presentation layer.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date, datetime

__all__ = [
    "format_person_name",
    "format_dicom_date",
    "format_dicom_time",
    "format_patient_age",
    "format_patient_sex",
    "format_size_mb",
    "format_patient_header",
    "format_study_details",
    "format_relative_day",
    "plural_ru",
]


def _titlecase_word(word: str) -> str:
    """Capitalise a DICOM name component, tolerating ``-``/``'`` and spaces.

    All-uppercase input (the DICOM norm) is lowered first, so "ИВАНОВ-СМИРНОВ"
    becomes "Иванов-Смирнов"; mixed-case input such as "van der Berg" only gets
    its first letter (and hyphen/apostrophe parts) raised, so the author's
    capitalisation survives.
    """
    if not word:
        return word
    normalised = word.lower() if word.isupper() else word
    out: list[str] = []
    capitalise_next = True
    for char in normalised:
        if char in ("-", "'"):
            out.append(char)
            capitalise_next = True
            continue
        if char == " ":
            # Spaces inside a family name ("van der Berg") are never promoted.
            out.append(char)
            continue
        out.append(char.upper() if capitalise_next else char)
        capitalise_next = False
    return "".join(out)


def format_person_name(raw: str, *, fallback: str = "") -> str:
    """Convert a DICOM PN value into a readable "Фамилия Имя Отчество".

    DICOM stores person names as ``family^given^middle^prefix^suffix`` (PS3.5
    :term:`PN`), usually in upper case.  Values that already look like a plain
    human name (no ``^``) are returned unchanged apart from whitespace cleanup.

    >>> format_person_name("ИВАНОВ^ИВАН^ИВАНОВИЧ")
    'Иванов Иван Иванович'
    >>> format_person_name("Smith^John")
    'Smith John'
    >>> format_person_name("")
    '—'
    """
    text = (raw or "").strip().strip("^")
    if not text:
        return fallback
    if "^" not in text:
        return " ".join(text.split())
    components = [part.strip() for part in text.split("^")]
    while components and not components[-1]:
        components.pop()
    if not components:
        return fallback
    family = components[0]
    given = components[1] if len(components) > 1 else ""
    middle = components[2] if len(components) > 2 else ""
    prefix = components[3] if len(components) > 3 else ""
    suffix = components[4] if len(components) > 4 else ""
    ordered = [f"{prefix} {given}".strip() if prefix else given, middle]
    words = [_titlecase_word(family)] if family else []
    words += [_titlecase_word(w) for w in ordered if w]
    if suffix:
        words.append(suffix.upper())
    result = " ".join(words).strip()
    return result or fallback


def format_dicom_date(raw: str, *, fallback: str = "") -> str:
    """``"20240404"`` → ``"04.04.2024"``; anything else is returned as-is."""
    text = (raw or "").strip()
    if len(text) >= 8 and text[:8].isdigit():
        return f"{text[6:8]}.{text[4:6]}.{text[:4]}"
    return text or fallback


def format_dicom_time(raw: str) -> str:
    """``"113045.123"`` → ``"11:30"`` (best effort, never raises)."""
    text = (raw or "").strip().split("+")[0].split("-")[0]
    if len(text) < 4 or not text[:4].isdigit():
        return ""
    return f"{text[:2]}:{text[2:4]}"


def _parse_dicom_date(raw: str) -> date | None:
    text = (raw or "").strip()
    if len(text) < 8 or not text[:8].isdigit():
        return None
    try:
        return date(int(text[:4]), int(text[4:6]), int(text[6:8]))
    except ValueError:
        return None


def format_patient_age(
    birth_date: str,
    study_date: str,
    *,
    year_forms: tuple[str, str, str] = ("год", "года", "лет"),
) -> str:
    """Return the patient's age at the study date ("67 лет", "3 мес.")."""
    birth = _parse_dicom_date(birth_date)
    study = _parse_dicom_date(study_date)
    if birth is None or study is None:
        # Without both dates the age is unknowable — never guess.
        return ""
    if study < birth:
        return ""
    years = study.year - birth.year - ((study.month, study.day) < (birth.month, birth.day))
    if years >= 1:
        return f"{years} {plural_ru(years, *year_forms)}"
    months = (study.year - birth.year) * 12 + study.month - birth.month
    months -= 1 if study.day < birth.day else 0
    months = max(months, 0)
    if months >= 1:
        return f"{months} мес."
    days = (study - birth).days
    return f"{days} дн."


def plural_ru(count: int, one: str, few: str, many: str) -> str:
    """Pick the Russian plural form for *count* (10-19 always take "many")."""
    remainder_100 = count % 100
    if 11 <= remainder_100 <= 14:
        return many
    remainder = count % 10
    if remainder == 1:
        return one
    if 2 <= remainder <= 4:
        return few
    return many


def format_patient_sex(raw: str) -> str:
    """``"M"``/``"F"``/``"O"`` → ``"М"``/``"Ж"`` (empty for unknown)."""
    value = (raw or "").strip().upper()[:1]
    return {"M": "М", "F": "Ж", "O": "Д"}.get(value, "")


def format_size_mb(size_mb: float | int | None, *, mb: str = "МБ", gb: str = "ГБ") -> str:
    """Compact size label: ``0.4 МБ``, ``42 МБ``, ``1.2 ГБ``."""
    if size_mb is None:
        return ""
    try:
        value = float(size_mb)
    except (TypeError, ValueError):
        return ""
    if value <= 0:
        return ""
    if value >= 1024:
        return f"{value / 1024:.1f} {gb}"
    if value >= 10:
        return f"{value:.0f} {mb}"
    return f"{value:.1f} {mb}"


def format_patient_header(study: object, *, age_year_forms: tuple[str, str, str] | None = None) -> str:
    """One-line patient banner for the series pane header.

    ``Иванов Иван Иванович · М · 67 лет · ID 1234567``
    """
    name = format_person_name(getattr(study, "patient_name", "") or "", fallback="—")
    parts = [name]
    sex = format_patient_sex(getattr(study, "patient_sex", "") or "")
    age = format_patient_age(
        getattr(study, "patient_birth_date", "") or "",
        getattr(study, "study_date", "") or "",
        **({"year_forms": age_year_forms} if age_year_forms else {}),
    )
    demographics = " · ".join(part for part in (sex, age) if part)
    if demographics:
        parts.append(demographics)
    patient_id = (getattr(study, "patient_id", "") or "").strip()
    if patient_id:
        parts.append(f"ID {patient_id}")
    return " · ".join(parts)


def format_relative_day(
    raw_date: str,
    *,
    today_label: str = "",
    yesterday_label: str = "",
    now: datetime | None = None,
) -> str:
    """``"12.03.2024"`` — or today's/yesterday's label when provided.

    Labels come from the caller (i18n) so this module stays language-neutral.
    """
    parsed = _parse_dicom_date(raw_date)
    if parsed is None:
        return (raw_date or "").strip()
    delta = ((now or datetime.now()).date() - parsed).days
    if delta == 0 and today_label:
        return today_label
    if delta == 1 and yesterday_label:
        return yesterday_label
    return format_dicom_date(raw_date)


def _volume_modalities(study: object, series: Sequence[object] | None) -> str:
    """Declared study modalities, else the deduplicated series modalities in order."""
    modalities = (getattr(study, "modalities_in_study", "") or "").strip()
    if modalities or not series:
        return modalities
    seen = [str(getattr(item, "modality", "") or "").strip() for item in series]
    return ", ".join(dict.fromkeys(modality for modality in seen if modality))


def _volume_series_count(study: object, stats: object | None, series: Sequence[object] | None) -> int:
    """A loaded series list is authoritative; otherwise trust stats, then the study."""
    if series is not None:
        return len(series)
    return int(getattr(stats, "series", None) or getattr(study, "series_count", None) or 0)


def _volume_instances_count(study: object, stats: object | None, series: Sequence[object] | None) -> int:
    """Instance count from stats, else a positive sum over the loaded series.

    This mirrors the original expression exactly, including its quirk: the series
    sum is consulted even when ``stats``/the study carry no count at all, so a
    series list alone can still produce a badge.
    """
    count: int | None = getattr(stats, "instances", None) or getattr(study, "instances_count", None)
    if count is None and series:
        summed = sum(int(getattr(item, "instance_count", 0) or 0) for item in series)
        if summed > 0:
            count = summed
    return count or 0


def _study_volume_line(
    study: object,
    stats: object | None,
    series: Sequence[object] | None,
    *,
    series_badge_fmt: str,
    instances_badge_fmt: str,
    mb_label: str,
    gb_label: str,
    receiving_label: str,
) -> str:
    """Modalities, series/instance badges, size and the "still receiving" marker."""
    parts: list[str] = []
    modalities = _volume_modalities(study, series)
    if modalities:
        parts.append(modalities)

    series_count = _volume_series_count(study, stats, series)
    if series_count:
        parts.append(series_badge_fmt.format(count=series_count))

    instances_count = _volume_instances_count(study, stats, series)
    if instances_count:
        parts.append(instances_badge_fmt.format(count=instances_count))

    if stats is not None:
        size_text = format_size_mb(getattr(stats, "size_mb", None), mb=mb_label, gb=gb_label)
        if size_text:
            parts.append(f"≈ {size_text}")
        if getattr(stats, "is_stable", None) is False and receiving_label:
            parts.append(receiving_label)
    return " · ".join(parts)


def _study_demographics_line(
    study: object,
    *,
    sex_labels: dict[str, str] | None,
    age_year_forms: tuple[str, str, str] | None,
    dob_fmt: str,
    extra_demographics: tuple[str, ...],
) -> str:
    """Patient name, sex, age, extra demographics, birth date and local ID in one row."""
    name = format_person_name(getattr(study, "patient_name", "") or "", fallback="—")
    raw_sex = (getattr(study, "patient_sex", "") or "").strip().upper()[:1]
    sex = (sex_labels or {}).get(raw_sex, format_patient_sex(raw_sex))
    birth_raw = getattr(study, "patient_birth_date", "") or ""
    study_date_raw = getattr(study, "study_date", "") or ""
    age = format_patient_age(
        birth_raw,
        study_date_raw,
        **({"year_forms": age_year_forms} if age_year_forms else {}),
    )
    parts = [name]
    for item in (sex, age, *extra_demographics):
        if item:
            parts.append(item)
    if birth_raw:
        birth_text = format_dicom_date(birth_raw)
        if birth_text:
            parts.append(dob_fmt.format(date=birth_text))
    patient_id = (getattr(study, "patient_id", "") or "").strip()
    if patient_id:
        parts.append(f"ID {patient_id}")
    return " · ".join(parts)


def _study_metadata_line(study: object, *, no_description: str) -> str:
    """Acquisition date/time, description, accession number and institution."""
    study_date_raw = getattr(study, "study_date", "") or ""
    parts: list[str] = []
    date_text = format_dicom_date(study_date_raw)
    time_text = format_dicom_time(getattr(study, "study_time", "") or "")
    dt_text = " ".join(item for item in (date_text, time_text) if item)
    if dt_text:
        parts.append(dt_text)
    desc = (getattr(study, "study_description", "") or "").strip() or no_description
    if desc:
        parts.append(desc)
    accession = (getattr(study, "accession_number", "") or "").strip()
    if accession:
        parts.append(f"№ {accession}")
    institution = (getattr(study, "institution_name", "") or "").strip()
    if institution:
        parts.append(institution)
    return " · ".join(parts)


def _study_enrichment_line(
    enrichment: object,
    *,
    mode_order: tuple[str, ...],
    stress_text: str,
    ste_text: str,
) -> str:
    """Modality list (caller order first), stress/STE markers and the device string."""
    parts: list[str] = []
    raw_modes = getattr(enrichment, "modes", None)
    modes: set[str] = {str(mode) for mode in raw_modes} if raw_modes else set()
    ordered = [mode for mode in mode_order if mode in modes] if mode_order else sorted(modes)
    if ordered:
        parts.append("/".join(ordered))
    if stress_text:
        parts.append(stress_text)
    if ste_text:
        parts.append(ste_text)
    device = " ".join(
        item
        for item in (
            (getattr(enrichment, "device_model", "") or getattr(enrichment, "device_kind", "") or "").strip(),
            (getattr(enrichment, "software_version", "") or "").strip(),
        )
        if item
    )
    if device:
        parts.append(device)
    return " · ".join(parts)


def format_study_details(
    study: object,
    *,
    stats: object | None = None,
    enrichment: object | None = None,
    series: Sequence[object] | None = None,
    sex_labels: dict[str, str] | None = None,
    age_year_forms: tuple[str, str, str] | None = None,
    dob_fmt: str = "ДР {date}",
    extra_demographics: tuple[str, ...] = (),
    no_description: str = "",
    series_badge_fmt: str = "{count} сер.",
    instances_badge_fmt: str = "{count} инст.",
    mb_label: str = "МБ",
    gb_label: str = "ГБ",
    receiving_label: str = "",
    mode_order: tuple[str, ...] = (),
    stress_text: str = "",
    ste_text: str = "",
    uid_fmt: str = "UID: {uid}",
) -> str:
    """Multi-line clinical summary for the PACS loader's right details banner.

    Lines are assembled from independent stages and empty stages are omitted, so
    a study with missing metadata shows fewer rows rather than blank separators.
    """
    lines = [
        _study_demographics_line(
            study,
            sex_labels=sex_labels,
            age_year_forms=age_year_forms,
            dob_fmt=dob_fmt,
            extra_demographics=extra_demographics,
        )
    ]

    metadata = _study_metadata_line(study, no_description=no_description)
    if metadata:
        lines.append(metadata)

    volume = _study_volume_line(
        study,
        stats,
        series,
        series_badge_fmt=series_badge_fmt,
        instances_badge_fmt=instances_badge_fmt,
        mb_label=mb_label,
        gb_label=gb_label,
        receiving_label=receiving_label,
    )
    if volume:
        lines.append(volume)

    if enrichment is not None:
        technical = _study_enrichment_line(
            enrichment,
            mode_order=mode_order,
            stress_text=stress_text,
            ste_text=ste_text,
        )
        if technical:
            lines.append(technical)

    study_uid = (getattr(study, "study_uid", "") or "").strip()
    if study_uid and uid_fmt:
        lines.append(uid_fmt.format(uid=study_uid))

    return "\n".join(lines)
