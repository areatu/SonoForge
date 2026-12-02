"""Formatting study demographic summary lines (extracted from OrthancStudyDialog).

Formats patient sex, birth/study-derived age (falling back to DICOM AS
enrichment), height (cm), weight (kg) and patient ID as a compact
``·``-joined subtitle.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.orthanc import StudyInfo
from echo_personal_tool.domain.services.patient_display import format_patient_age
from echo_personal_tool.presentation.display_formats import format_patient_height_cm


def format_age_as(raw: str) -> str:
    """Format a DICOM AS value like ``063Y`` as ``63y`` ('' when unusable)."""
    text = (raw or "").strip()
    if len(text) < 2:
        return ""
    number, unit = text[:-1], text[-1]
    try:
        value = int(number)
    except ValueError:
        return text
    return f"{value}{unit.lower()}"


def format_size_cm(raw: str) -> str:
    """Format DICOM PatientSize (meters) as ``175 cm`` ('' when unusable)."""
    try:
        meters = float((raw or "").strip().replace(",", "."))
    except ValueError:
        return ""
    if meters <= 0:
        return ""
    return f"{format_patient_height_cm(meters * 100 if meters < 3 else meters)} cm"


def format_weight_kg(raw: str) -> str:
    """Format DICOM PatientWeight (kg) as ``82 kg`` ('' when unusable)."""
    try:
        kg = float((raw or "").strip().replace(",", "."))
    except ValueError:
        return ""
    return f"{format_patient_height_cm(kg)} kg" if kg > 0 else ""


def format_study_demographics(w: Any, study: StudyInfo) -> str:
    parts: list[str] = []
    sex = {
        "M": tr("orthanc.sex_male"),
        "F": tr("orthanc.sex_female"),
        "O": tr("orthanc.sex_other"),
    }.get((study.patient_sex or "").strip().upper()[:1], "")
    if sex:
        parts.append(sex)
    age = format_patient_age(
        study.patient_birth_date or "",
        study.study_date or "",
        year_forms=(
            tr("orthanc.age_year_one"),
            tr("orthanc.age_year_few"),
            tr("orthanc.age_year_many"),
        ),
    )
    if not age:
        enrich = w._enrichments.get(study.study_uid)
        if enrich is not None:
            age = format_age_as(enrich.patient_age)
    if age:
        parts.append(age)
    enrich = w._enrichments.get(study.study_uid)
    if enrich is not None:
        size = format_size_cm(enrich.patient_size)
        if size:
            parts.append(size)
        weight = format_weight_kg(enrich.patient_weight)
        if weight:
            parts.append(weight)
    patient_id = (study.patient_id or "").strip()
    if patient_id:
        parts.append(f"ID {patient_id}")
    return " · ".join(parts)
