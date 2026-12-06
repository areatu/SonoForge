"""The label → anatomical group rule table of the report (report_label_groups.py)."""

from __future__ import annotations

import pytest

from echo_personal_tool.domain.services import report_builder
from echo_personal_tool.domain.services.report_groups import (
    GROUP_ABDOMEN,
    GROUP_AORTIC_VALVE,
    GROUP_KIDNEY,
    GROUP_LEFT_ATRIUM,
    GROUP_LEFT_VENTRICLE,
    GROUP_MITRAL_VALVE,
    GROUP_ORDER,
    GROUP_OTHER,
    GROUP_PLANIMETRY,
    GROUP_PRECEREBRAL,
    GROUP_RIGHT_ATRIUM,
    GROUP_RIGHT_VENTRICLE,
    GROUP_THYROID,
    GROUP_TRICUSPID_VALVE,
    GROUP_VESSELS,
)
from echo_personal_tool.domain.services.report_label_groups import (
    GROUP_RULES,
    GroupRule,
    group_for_label,
    label_tokens,
)


@pytest.mark.parametrize(
    ("label", "group"),
    [
        # Organ blocks win over the cardiac words they share.
        ("Объём мочевого пузыря", GROUP_KIDNEY),
        ("МП длина", GROUP_KIDNEY),
        ("Синус правой почки", GROUP_KIDNEY),
        ("Renal artery RI", GROUP_KIDNEY),
        ("Перешеек ЩЖ", GROUP_THYROID),
        ("Right lobe volume", GROUP_THYROID),
        ("КИМ ОСА справа", GROUP_PRECEREBRAL),
        ("ICA PSV", GROUP_PRECEREBRAL),
        ("Головка ПЖ", GROUP_ABDOMEN),
        ("Брюшная аорта", GROUP_ABDOMEN),
        ("CBD", GROUP_ABDOMEN),
        # Valves: MVd / MR stay mitral although later rules share letters.
        ("MVd", GROUP_MITRAL_VALVE),
        ("MR VTI", GROUP_MITRAL_VALVE),
        ("E/A", GROUP_MITRAL_VALVE),
        ("e' sept", GROUP_MITRAL_VALVE),
        ("TR Vmax", GROUP_TRICUSPID_VALVE),
        ("Трикуспидальный клапан", GROUP_TRICUSPID_VALVE),
        ("RVOT VTI", GROUP_RIGHT_VENTRICLE),
        ("LVOT VTI", GROUP_AORTIC_VALVE),
        ("Ao sinus", GROUP_AORTIC_VALVE),
        ("Восходящая аорта", GROUP_AORTIC_VALVE),
        # Vessels and planimetry.
        ("PSV", GROUP_VESSELS),
        ("S1", GROUP_VESSELS),
        ("%D", GROUP_VESSELS),
        ("Площадь тромба", GROUP_PLANIMETRY),
        # Chambers.
        ("LAV", GROUP_LEFT_ATRIUM),
        ("ЛП объём", GROUP_PLANIMETRY),
        ("ЛП", GROUP_LEFT_ATRIUM),
        ("IVC-EXP", GROUP_RIGHT_ATRIUM),
        ("НПВ вдох", GROUP_RIGHT_ATRIUM),
        ("RA", GROUP_RIGHT_ATRIUM),
        ("TAPSE", GROUP_RIGHT_VENTRICLE),
        ("LVEDD", GROUP_LEFT_VENTRICLE),
        ("МЖП", GROUP_LEFT_VENTRICLE),
        ("Teichholz", GROUP_LEFT_VENTRICLE),
        # Nothing anatomical.
        ("Dist1", GROUP_OTHER),
        ("", GROUP_OTHER),
    ],
)
def test_labels_land_in_their_anatomical_group(label: str, group: str) -> None:
    assert group_for_label(label) == group


def test_matching_is_case_and_whitespace_insensitive() -> None:
    assert group_for_label("  lvedd  ") == group_for_label("LVEDD") == GROUP_LEFT_VENTRICLE


def test_tokens_strip_punctuation_and_split_on_slash() -> None:
    assert label_tokens("mv/ava (e),") == frozenset({"mv", "ava", "e"})


def test_first_matching_rule_wins() -> None:
    text = "головка пж"
    matching = [rule.group for rule in GROUP_RULES if rule.matches(text, label_tokens(text))]

    assert matching[0] == GROUP_ABDOMEN
    assert GROUP_RIGHT_VENTRICLE in matching[1:]
    assert group_for_label("Головка ПЖ") == GROUP_ABDOMEN


def test_an_empty_rule_never_matches() -> None:
    rule = GroupRule(GROUP_VESSELS)

    assert not rule.matches("anything at all", frozenset({"anything", "at", "all"}))


def test_every_rule_points_at_a_printed_group() -> None:
    assert {rule.group for rule in GROUP_RULES} <= set(GROUP_ORDER)
    assert all(rule.substrings or rule.tokens or rule.prefixes for rule in GROUP_RULES)


def test_report_builder_reexports_the_same_function() -> None:
    assert report_builder.group_for_label is group_for_label
