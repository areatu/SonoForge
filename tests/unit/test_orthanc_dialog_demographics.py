"""Unit tests for study demographic formatting (seam 109).

``presentation.orthanc_dialog.demographics`` formats DICOM AS age,
height (m -> cm), weight (kg) and the ``·``-joined patient demographic
subtitle with enrichment fallbacks.
"""

from __future__ import annotations

from types import SimpleNamespace

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.orthanc import StudyEnrichment, StudyInfo
from echo_personal_tool.presentation.orthanc_dialog.demographics import (
    format_age_as,
    format_size_cm,
    format_study_demographics,
    format_weight_kg,
)


def _study(**kwargs: str) -> StudyInfo:
    defaults = {
        "study_uid": "1.2.3",
        "patient_name": "Doe^Jane",
        "patient_id": "",
        "study_date": "",
        "study_description": "",
    }
    defaults.update(kwargs)
    return StudyInfo(**defaults)


def test_dicom_value_formatters_handle_valid_and_invalid_inputs() -> None:
    assert format_age_as("063Y") == "63y"
    assert format_age_as("004M") == "4m"
    assert format_age_as("") == ""
    assert format_age_as("bad") == "bad"

    assert format_size_cm("1.75") == "175 cm"
    assert format_size_cm("175") == "175 cm"
    assert format_size_cm("-1") == ""
    assert format_size_cm("") == ""

    assert format_weight_kg("82") == "82 kg"
    assert format_weight_kg("0") == ""
    assert format_weight_kg("nope") == ""


def test_demographics_combines_sex_computed_age_anthropometrics_and_id() -> None:
    host = SimpleNamespace(
        _enrichments={
            "1.2.3": StudyEnrichment(
                study_uid="1.2.3",
                patient_age="099Y",
                patient_size="1.80",
                patient_weight="76",
            )
        }
    )
    study = _study(
        patient_sex="f",
        patient_birth_date="19800101",
        study_date="20250101",
        patient_id="P-42",
    )

    text = format_study_demographics(host, study)

    assert text.startswith(f"{tr('orthanc.sex_female')} · ")
    assert "99y" not in text  # birth/study date wins over DICOM AS fallback
    assert "180 cm" in text
    assert "76 kg" in text
    assert text.endswith("ID P-42")


def test_demographics_falls_back_to_enrichment_age_when_dates_missing() -> None:
    host = SimpleNamespace(_enrichments={"1.2.3": StudyEnrichment(study_uid="1.2.3", patient_age="058Y")})
    study = _study(patient_sex="M")

    text = format_study_demographics(host, study)

    assert text == f"{tr('orthanc.sex_male')} · 58y"


def test_demographics_is_empty_when_all_fields_missing() -> None:
    host = SimpleNamespace(_enrichments={})

    assert format_study_demographics(host, _study()) == ""
