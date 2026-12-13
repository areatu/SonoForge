"""Unit tests for domain/services/patient_display.py (pure formatters)."""

from __future__ import annotations

from datetime import datetime

import pytest

from echo_personal_tool.domain.services.patient_display import (
    format_dicom_date,
    format_dicom_time,
    format_patient_age,
    format_patient_header,
    format_patient_sex,
    format_person_name,
    format_relative_day,
    format_size_mb,
    format_study_details,
    plural_ru,
)


class TestFormatPersonName:
    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("ИВАНОВ^ИВАН^ИВАНОВИЧ", "Иванов Иван Иванович"),
            ("Smith^John", "Smith John"),
            ("ПЕТРОВА^АННА^СЕРГЕЕВНА", "Петрова Анна Сергеевна"),
            ("van der Berg^Jan", "Van der Berg Jan"),
            ("Иванов Иван", "Иванов Иван"),
            ("", "—"),
            ("^^^", "—"),
        ],
    )
    def test_variants(self, raw, expected):
        assert format_person_name(raw, fallback="—") == expected

    def test_trailing_empty_components_are_dropped(self):
        assert format_person_name("DOE^JOHN^") == "Doe John"

    def test_fallback_is_used_for_blank_values(self):
        assert format_person_name("   ", fallback="Пациент не указан") == "Пациент не указан"


class TestDates:
    def test_dicom_date(self):
        assert format_dicom_date("20240404") == "04.04.2024"

    def test_dicom_date_passthrough(self):
        assert format_dicom_date("2024") == "2024"
        assert format_dicom_date("") == ""

    def test_dicom_time(self):
        assert format_dicom_time("113045.123") == "11:30"
        assert format_dicom_time("") == ""
        assert format_dicom_time("abc") == ""

    def test_relative_day_labels(self):
        today = datetime(2026, 10, 4, 12, 0)
        assert format_relative_day("20261004", today_label="Сегодня", now=today) == "Сегодня"
        assert format_relative_day("20261003", yesterday_label="Вчера", now=today) == "Вчера"
        assert format_relative_day("20240404", now=today) == "04.04.2024"
        assert format_relative_day("bad-date", now=today) == "bad-date"


class TestAge:
    @pytest.mark.parametrize(
        ("birth", "study", "expected"),
        [
            ("19570112", "20240404", "67 лет"),
            ("19800101", "20240101", "44 года"),
            ("20230101", "20240404", "1 год"),
            ("20240101", "20240404", "3 мес."),
            ("", "20240404", ""),
            ("20240404", "not-a-date", ""),
        ],
    )
    def test_age(self, birth, study, expected):
        assert format_patient_age(birth, study) == expected

    def test_english_forms(self):
        age = format_patient_age("19570112", "20240404", year_forms=("year", "years", "years"))
        assert age == "67 years"

    def test_birth_after_study_returns_empty(self):
        assert format_patient_age("20250101", "20240101") == ""

    def test_plural_rules(self):
        assert plural_ru(1, "год", "года", "лет") == "год"
        assert plural_ru(3, "год", "года", "лет") == "года"
        assert plural_ru(11, "год", "года", "лет") == "лет"
        assert plural_ru(22, "год", "года", "лет") == "года"


class TestSexAndSize:
    def test_sex(self):
        assert format_patient_sex("M") == "М"
        assert format_patient_sex("f") == "Ж"
        assert format_patient_sex("X") == ""

    @pytest.mark.parametrize(
        ("value", "expected"),
        [(0.4, "0.4 МБ"), (42, "42 МБ"), (1536, "1.5 ГБ"), (None, ""), (0, "")],
    )
    def test_size(self, value, expected):
        assert format_size_mb(value) == expected


class TestPatientHeader:
    def test_full_header(self):
        class Study:
            patient_name = "ИВАНОВ^ИВАН^ИВАНОВИЧ"
            patient_sex = "M"
            patient_birth_date = "19570112"
            study_date = "20240404"
            patient_id = "1234567"

        header = format_patient_header(Study())
        assert header == "Иванов Иван Иванович · М · 67 лет · ID 1234567"

    def test_missing_fields_are_omitted(self):
        class Study:
            patient_name = ""
            patient_sex = ""
            patient_birth_date = ""
            study_date = "20240404"
            patient_id = ""

        assert format_patient_header(Study()) == "—"


class TestStudyDetails:
    """Line-by-line contract of the PACS details banner.

    Every assertion here pins one composed line, so an extracted stage that
    changes ordering, separator or omission rules fails instead of silently
    moving a demographic to another row.
    """

    @staticmethod
    def _study(**overrides):
        class Study:
            study_uid = "1.2.3"
            patient_name = "ИВАНОВ^ИВАН^ИВАНОВИЧ"
            patient_sex = "M"
            patient_birth_date = "19570112"
            study_date = "20240404"
            study_time = "113045"
            study_description = "ЭхоКГ"
            patient_id = "P-1"
            accession_number = "ACC-1"
            institution_name = "ГКБ №1"
            modalities_in_study = "US"
            series_count = 2
            instances_count = 10

        for key, value in overrides.items():
            setattr(Study, key, value)
        return Study()

    def test_full_banner_has_one_line_per_topic(self):
        text = format_study_details(self._study())
        lines = text.split("\n")
        assert lines[0] == "Иванов Иван Иванович · М · 67 лет · ДР 12.01.1957 · ID P-1"
        assert lines[1] == "04.04.2024 11:30 · ЭхоКГ · № ACC-1 · ГКБ №1"
        assert lines[2] == "US · 2 сер. · 10 инст."
        assert lines[3] == "UID: 1.2.3"
        assert len(lines) == 4

    def test_blank_demographics_collapse_to_fallback_only(self):
        study = self._study(patient_name="", patient_sex="", patient_birth_date="", patient_id="")
        assert format_study_details(study).split("\n")[0] == "—"

    def test_sex_label_override_wins_over_the_builtin_pair(self):
        text = format_study_details(self._study(), sex_labels={"M": "male"})
        assert "male" in text.split("\n")[0]

    def test_extra_demographics_follow_sex_and_age(self):
        text = format_study_details(self._study(), extra_demographics=("178 cm", ""))
        assert text.split("\n")[0].endswith("178 cm · ДР 12.01.1957 · ID P-1")

    def test_missing_description_uses_the_supplied_placeholder(self):
        study = self._study(study_description="   ")
        second = format_study_details(study, no_description="Без описания").split("\n")[1]
        assert second == "04.04.2024 11:30 · Без описания · № ACC-1 · ГКБ №1"

    def test_empty_optional_metadata_rows_are_omitted_entirely(self):
        study = self._study(
            study_time="",
            study_description="",
            accession_number="",
            institution_name="",
            modalities_in_study="",
            series_count=0,
            instances_count=0,
            study_uid="",
        )
        assert format_study_details(study).split("\n") == [
            "Иванов Иван Иванович · М · 67 лет · ДР 12.01.1957 · ID P-1",
            "04.04.2024",
        ]

    def test_uid_row_respects_a_blank_format(self):
        assert "1.2.3" not in format_study_details(self._study(), uid_fmt="")

    def test_enrichment_row_orders_modes_and_joins_device(self):
        class Enrichment:
            modes = frozenset({"PW", "2D", "CFM"})
            is_stress = False
            stress_stages = ()
            ste_candidate = False
            device_model = "Vivid E95"
            software_version = "v204"

        text = format_study_details(
            self._study(), enrichment=Enrichment(), mode_order=("2D", "CFM", "PW"), ste_text="STE?"
        )
        assert "2D/CFM/PW · STE? · Vivid E95 v204" in text

    def test_enrichment_without_modes_still_reports_the_device(self):
        class Enrichment:
            modes = frozenset()
            device_kind = "Portable"
            device_model = ""
            software_version = ""

        text = format_study_details(self._study(), enrichment=Enrichment())
        assert text.split("\n")[-2] == "Portable"

    def test_unordered_modes_fall_back_to_sorted_order(self):
        class Enrichment:
            modes = frozenset({"PW", "2D"})
            device_model = ""
            device_kind = ""
            software_version = ""

        assert format_study_details(self._study(), enrichment=Enrichment()).split("\n")[-2] == "2D/PW"

    def test_no_blank_rows_are_emitted_for_absent_topics(self):
        """An empty stage contributes no line, not an empty separator."""
        study = self._study(
            study_date="bad",
            study_time="",
            study_description="",
            accession_number="",
            institution_name="",
            modalities_in_study="",
            series_count=0,
            instances_count=0,
            study_uid="",
        )
        text = format_study_details(study, uid_fmt="")
        assert "\n\n" not in text
        assert text.count("\n") == 1  # demographics + the raw-date row only
        assert all(line.strip() for line in text.split("\n"))

    def test_receiving_marker_is_reported_while_the_study_is_loading(self):
        class Stats:
            instances = 5
            series = 1
            size_mb = 10
            is_stable = False

        assert format_study_details(self._study(), stats=Stats(), receiving_label="ПРИЁМ").split("\n")[2] == (
            "US · 1 сер. · 5 инст. · ≈ 10 МБ · ПРИЁМ"
        )

    def test_mode_order_is_respected_and_unknown_modes_are_dropped(self):
        class Enrichment:
            modes = frozenset({"PW", "2D", "M"})
            device_model = ""
            device_kind = ""
            software_version = ""

        text = format_study_details(self._study(), enrichment=Enrichment(), mode_order=("2D", "PW", "CW"))
        assert text.split("\n")[-2] == "2D/PW"

    def test_enrichment_with_neither_modes_nor_device_adds_no_row(self):
        class Enrichment:
            modes = frozenset()
            device_model = ""
            device_kind = ""
            software_version = ""

        assert "UID: 1.2.3" in format_study_details(self._study(), enrichment=Enrichment()).split("\n")[-1]

    def test_study_without_any_volume_source_has_no_volume_row(self):
        """No modalities and no series: no badge row is invented."""
        study = self._study(modalities_in_study="", series_count=0, instances_count=0)
        assert format_study_details(study, series=None).split("\n") == [
            "Иванов Иван Иванович · М · 67 лет · ДР 12.01.1957 · ID P-1",
            "04.04.2024 11:30 · ЭхоКГ · № ACC-1 · ГКБ №1",
            "UID: 1.2.3",
        ]

    def test_loaded_series_list_replaces_the_declared_series_count(self):
        class Item:
            modality = "CT"
            instance_count = 4

        text = format_study_details(
            self._study(modalities_in_study="", series_count=99, instances_count=None), series=[Item(), Item()]
        )
        # The series list wins for the series badge; instances are summed only
        # because the study itself carries no instance count.
        assert text.split("\n")[2] == "CT · 2 сер. · 8 инст."

    def test_declared_instance_count_wins_over_the_series_sum(self):
        class Item:
            modality = "CT"
            instance_count = 4

        text = format_study_details(self._study(modalities_in_study="", instances_count=98), series=[Item(), Item()])
        assert text.split("\n")[2] == "CT · 2 сер. · 98 инст."

    def test_series_modalities_are_deduplicated_in_order(self):
        class Item:
            def __init__(self, modality):
                self.modality = modality
                self.instance_count = 1

        items = [Item("US"), Item(""), Item("CT"), Item("US")]
        text = format_study_details(self._study(modalities_in_study=""), series=items)
        assert text.split("\n")[2].startswith("US, CT · 4 сер.")

    def test_study_with_nothing_but_a_name_has_exactly_one_line(self):
        """Every empty stage is dropped, including a blank metadata row."""
        study = self._study(
            study_date="",
            study_time="",
            study_description="",
            accession_number="",
            institution_name="",
            modalities_in_study="",
            series_count=0,
            instances_count=0,
            study_uid="",
        )
        # Without a study date there is no age to compute, so even that slot drops.
        assert format_study_details(study) == "Иванов Иван Иванович · М · ДР 12.01.1957 · ID P-1"

    def test_uid_placeholder_can_be_dropped_while_the_uid_exists(self):
        """A blank ``uid_fmt`` suppresses the row; the UID never appears elsewhere."""
        text = format_study_details(self._study(), uid_fmt="")
        assert "1.2.3" not in text
        assert text.split("\n") == [
            "Иванов Иван Иванович · М · 67 лет · ДР 12.01.1957 · ID P-1",
            "04.04.2024 11:30 · ЭхоКГ · № ACC-1 · ГКБ №1",
            "US · 2 сер. · 10 инст.",
        ]

    def test_enrichment_object_with_no_technical_data_adds_no_blank_row(self):
        """An enrichment object always exists in the loader; a blank row is not a feature."""

        class Enrichment:
            modes = frozenset()
            device_model = ""
            device_kind = ""
            software_version = ""

        lines = format_study_details(self._study(), enrichment=Enrichment()).split("\n")
        assert all(line.strip() for line in lines)
        assert len(lines) == 4
