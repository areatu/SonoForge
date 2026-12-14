"""Regression corpus captured before the import-validator decomposition."""

from __future__ import annotations

import copy
import json
import random
from pathlib import Path
from typing import Any

from echo_personal_tool.domain import tool_settings as settings

_SNAPSHOT = Path(__file__).resolve().parents[1] / "fixtures" / "tool_settings_import_validation.json"


def _corpus() -> list[dict[str, Any]]:
    """Repeatable malformed combinations, including competing errors and valid cases."""
    base: dict[str, Any] = {
        "profiles": [
            {
                "id": "p1",
                "name": "First",
                "contexts": {
                    "2d": {
                        "quick": ["q"],
                        "favorites": ["f"],
                        "sections": [
                            {"key": "base", "items": [{"id": "tool"}]},
                        ],
                    }
                },
                "radial": {"us": ["r"]},
            },
            {"id": "p2", "name": "Second", "contexts": {"m": {}}, "radial": {"2d": []}},
        ],
        "active_profile": "p1",
        "unknown_items": ["orphan"],
    }
    bad_values: list[Any] = [None, False, 4, "", "  ", [], {}, [""], [4], ["x"] * 10]
    rng = random.Random(20261214)
    documents = [copy.deepcopy(base)]
    for _ in range(3500):
        doc = copy.deepcopy(base)
        for _ in range(rng.randint(1, 4)):
            profile = doc["profiles"][rng.randrange(2)]
            operation = rng.randrange(19)
            value = copy.deepcopy(rng.choice(bad_values))
            if operation == 0:
                profile["id"] = value
            elif operation == 1:
                profile["name"] = value
            elif operation == 2:
                profile["id"] = "p1"
            elif operation == 3:
                profile["contexts"] = value
            elif operation == 4:
                profile["contexts"] = {"unknown": {}}
            elif operation == 5:
                profile["contexts"] = {"2d": value}
            elif operation == 6:
                profile["contexts"] = {"2d": {"quick": value}}
            elif operation == 7:
                profile["contexts"] = {"2d": {"favorites": value}}
            elif operation == 8:
                profile["contexts"] = {"2d": {"sections": value}}
            elif operation == 9:
                profile["contexts"] = {"2d": {"sections": [value]}}
            elif operation == 10:
                profile["contexts"] = {"2d": {"sections": [{"key": value}]}}
            elif operation == 11:
                profile["contexts"] = {"2d": {"sections": [{"key": "k", "items": value}]}}
            elif operation == 12:
                profile["contexts"] = {"2d": {"sections": [{"key": "k", "items": [value]}]}}
            elif operation == 13:
                profile["contexts"] = {"2d": {"sections": [{"key": "k", "items": [{"id": value}]}]}}
            elif operation == 14:
                profile["contexts"] = {"2d": {"sections": [{"key": "custom.x"}] * 100}}
            elif operation == 15:
                profile["radial"] = value
            elif operation == 16:
                profile["radial"] = {"unknown": value}
            elif operation == 17:
                profile["radial"] = {"us": value}
            else:
                doc[rng.choice(("active_profile", "unknown_items"))] = value
        documents.append(doc)
    documents.extend({"profiles": value} for value in bad_values)
    documents.extend({"profiles": [value], "active_profile": "p1"} for value in bad_values)
    return documents


def _outcomes() -> list[list[str]]:
    outcomes = []
    for document in _corpus():
        try:
            settings._validate_import_document(document)
        except settings.LayoutImportError as exc:
            outcomes.append([exc.reason, exc.detail, str(exc)])
        else:
            outcomes.append(["ok"])
    return outcomes


def test_import_validation_matches_pre_refactor_corpus() -> None:
    expected = json.loads(_SNAPSHOT.read_text(encoding="utf-8"))
    assert _outcomes() == expected


def test_import_validation_preserves_error_priority() -> None:
    cases = [
        ({"profiles": [], "active_profile": None, "unknown_items": 1}, ("profiles", "")),
        ({"profiles": [{"id": "p", "name": "P", "radial": 1}, {}]}, ("profile", "id")),
        (
            {"profiles": [{"id": "p", "name": "P", "contexts": {"2d": {"quick": [""], "favorites": 1}}}]},
            ("quick", ""),
        ),
        (
            {
                "profiles": [
                    {
                        "id": "p",
                        "name": "P",
                        "contexts": {"2d": {"sections": [{"key": "custom.x"}] * 100}},
                        "radial": 1,
                    },
                ]
            },
            ("sections", "too many user sections"),
        ),
        ({"profiles": [{"id": "p", "name": "P", "radial": 1}], "unknown_items": 1}, ("radial", "")),
        ({"profiles": [{"id": "p", "name": "P"}], "unknown_items": 1}, ("active_profile", "None")),
        ({"profiles": [{"id": "p", "name": "P"}], "active_profile": "p", "unknown_items": 1}, ("unknown_items", "")),
    ]
    for document, expected in cases:
        try:
            settings._validate_import_document(document)
        except settings.LayoutImportError as exc:
            assert (exc.reason, exc.detail) == expected
        else:
            raise AssertionError(f"invalid document accepted: {document}")
