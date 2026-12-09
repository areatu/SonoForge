"""Anatomical group of a free-text measurement label, as an ordered rule table.

A report row whose builder does not name its group explicitly (a named
caliper, a planimeter contour, a vessel site) is placed by its label.  The
rules are data, not a cascade of ``if`` statements: each rule lists the
substrings, the whole tokens and the prefixes that send a label to one group,
and the first matching rule wins.

The order of the table matters: the organ blocks of the non-cardiac profiles
come first because their labels share words with the cardiac rules
(«Головка ПЖ», «Брюшная аорта», «Синус правой почки» vs the aortic sinuses),
and ``MVd`` / ``MR`` belong to the mitral valve even though they contain
letters that also match later rules.

This module is a leaf: it imports only the group ids, so the report builder,
the formats and the tests can all read the same table.
"""

from __future__ import annotations

from dataclasses import dataclass

from echo_personal_tool.domain.services.report_groups import (
    GROUP_ABDOMEN,
    GROUP_AORTIC_VALVE,
    GROUP_KIDNEY,
    GROUP_LEFT_ATRIUM,
    GROUP_LEFT_VENTRICLE,
    GROUP_MITRAL_VALVE,
    GROUP_OTHER,
    GROUP_PLANIMETRY,
    GROUP_PRECEREBRAL,
    GROUP_RIGHT_ATRIUM,
    GROUP_RIGHT_VENTRICLE,
    GROUP_THYROID,
    GROUP_TRICUSPID_VALVE,
    GROUP_VESSELS,
)

__all__ = ["GROUP_RULES", "GroupRule", "group_for_label", "label_tokens"]


@dataclass(frozen=True)
class GroupRule:
    """One line of the table: a label matching any criterion goes to ``group``.

    ``substrings`` are searched in the case-folded label, ``tokens`` are
    compared with its whitespace/slash-separated words (punctuation stripped)
    and ``prefixes`` are tested with :meth:`str.startswith`.  An empty
    criterion never matches.
    """

    group: str
    substrings: tuple[str, ...] = ()
    tokens: frozenset[str] = frozenset()
    prefixes: tuple[str, ...] = ()

    def matches(self, text: str, tokens: frozenset[str]) -> bool:
        """Whether the normalised label ``text`` (with its ``tokens``) falls under this rule."""
        if any(keyword in text for keyword in self.substrings):
            return True
        if self.tokens & tokens:
            return True
        return text.startswith(self.prefixes)


#: The ordered rules; the first match wins and an unmatched label is «Прочие».
GROUP_RULES: tuple[GroupRule, ...] = (
    # Organ blocks of the non-cardiac profiles.
    GroupRule(GROUP_KIDNEY, substrings=("мочев", "bladder"), tokens=frozenset({"мп"})),
    GroupRule(GROUP_KIDNEY, substrings=("почк", "почеч", "kidney", "renal", "паренхим", "parenchyma")),
    GroupRule(GROUP_THYROID, substrings=("щитовид", "щж", "перешеек", "thyroid", "isthmus", "тирео", "lobe")),
    GroupRule(
        GROUP_PRECEREBRAL,
        substrings=(
            "ким",
            "имт",
            "imt",
            "сонн",
            "carot",
            "позвоноч",
            "vertebr",
            "подключич",
            "subclav",
            "прецеребр",
            "precerebr",
            "brachio",
        ),
        tokens=frozenset({"оса", "вса", "нса", "бца", "бцс", "cca", "ica", "eca", "bct"}),
    ),
    GroupRule(
        GROUP_ABDOMEN,
        substrings=(
            "печени",
            "liver",
            "квр",
            "желч",
            "gallblad",
            "воротн",
            "portal",
            "проток",
            "duct",
            "поджелуд",
            "панкре",
            "pancrea",
            "брюшн",
            "abdominal",
            "головк",
            "тело",
            "хвост",
            "селезён",
            "селезен",
            "spleen",
        ),
        tokens=frozenset({"жп", "gb", "пв", "ожп", "хвк", "cbd", "спл", "spl"}),
    ),
    # Valves.
    GroupRule(
        GROUP_MITRAL_VALVE,
        substrings=("митр", "mitral"),
        tokens=frozenset({"mr", "mv", "mva", "mvd", "ms", "pht"}),
    ),
    GroupRule(GROUP_MITRAL_VALVE, tokens=frozenset({"e", "a", "e/a", "dt", "ivrt"}), prefixes=("e'", "e/e'", "e/")),
    GroupRule(GROUP_TRICUSPID_VALVE, substrings=("трикусп", "tricuspid"), tokens=frozenset({"tr", "tv", "ts"})),
    GroupRule(GROUP_RIGHT_VENTRICLE, tokens=frozenset({"pv", "pr", "rvot", "paat"})),
    GroupRule(
        GROUP_AORTIC_VALVE,
        tokens=frozenset({"av", "ar", "ava", "annulus", "lvot", "lvotd", "vti", "vmax", "pgmax", "vmean", "pgmean"}),
    ),
    GroupRule(GROUP_AORTIC_VALVE, substrings=("аорт", "aort", "prox ao"), prefixes=("ao ", "ao_")),
    # Vessels and planimetry.
    GroupRule(
        GROUP_VESSELS,
        substrings=("psv", "edv", "ri", "s/d", "стен", "sten", "carot", "сонн", " vertebr"),
        prefixes=("s1", "s2", "d1", "d2", "%s", "%d"),
    ),
    GroupRule(GROUP_PLANIMETRY, substrings=("площадь", "объем", "объём", "area", "volume", "planim")),
    # Chambers.
    GroupRule(
        GROUP_LEFT_ATRIUM,
        substrings=("ла ", "лп", "la ", "lav", "left atr", "левое предсерд"),
        tokens=frozenset({"la", "lal", "lav", "lavi"}),
    ),
    # «НПВ» / "IVC" (and the M-mode pair «НПВ выдох» / «НПВ вдох») belong to
    # the right atrium; organ labels never reach here (rules above) and none
    # of them contains "ivc" as a substring ("LIV-IVS" → "liv-ivs").
    GroupRule(GROUP_RIGHT_ATRIUM, substrings=("нпв", "ivc")),
    GroupRule(
        GROUP_RIGHT_ATRIUM,
        substrings=("правое предсерд", "right atr"),
        tokens=frozenset({"ra", "rav", "пп"}),
    ),
    GroupRule(
        GROUP_RIGHT_VENTRICLE,
        substrings=("rv", "rvedv", "rvesv", "tapse", "fac", "rв", "пж", "right vent", "правый желуд"),
    ),
    GroupRule(
        GROUP_LEFT_VENTRICLE,
        substrings=(
            "lv",
            "lvedd",
            "lvidd",
            "lvesd",
            "lvids",
            "ivsd",
            "lvpwd",
            "lvm",
            "rwt",
            "gls",
            "кдо",
            "ксо",
            "кдр",
            "кср",
            "мжп",
            "зслж",
            "фв",
            "отс",
            "левый желуд",
            "left vent",
            "edvi",
            "esvi",
            "teich",
            "тейх",
            "диастол",
            "diastol",
        ),
    ),
)


def label_tokens(text: str) -> frozenset[str]:
    """Words of a case-folded label: split on whitespace and ``/``, punctuation stripped."""
    return frozenset(token.strip(".,:;()") for token in text.replace("/", " ").split())


def group_for_label(label: str) -> str:
    """Anatomical group a measurement label belongs to (first matching rule of :data:`GROUP_RULES`)."""
    text = label.casefold().strip()
    tokens = label_tokens(text)
    return next((rule.group for rule in GROUP_RULES if rule.matches(text, tokens)), GROUP_OTHER)
