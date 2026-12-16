"""Unit tests for local study-comment search in the Orthanc browser dialog.

``presentation.orthanc_dialog.study_comment_search`` matches the dialog search
text against the locally saved study comments (full or partial words) and
merges the matching studies — fetched by UID — into the server answer.
"""

from __future__ import annotations

from typing import Any

import pytest

from echo_personal_tool.domain.models.orthanc import StudyInfo
from echo_personal_tool.presentation.orthanc_dialog import study_comment_search as search_mod


def _study(uid: str) -> StudyInfo:
    return StudyInfo(
        study_uid=uid,
        patient_name="IVAN^IVAN",
        patient_id="P-1",
        study_date="20260101",
        study_description="Echo",
    )


def test_matching_note_uids_reads_local_comments(monkeypatch) -> None:
    seen: list[str] = []
    monkeypatch.setattr(
        search_mod,
        "search_study_comments",
        lambda text: seen.append(text) or {"1.2.3": "тяжёлый стеноз", "1.2.4": "стеноз лёгочной артерии"},
    )

    assert search_mod.matching_note_uids("стен") == ["1.2.3", "1.2.4"]
    assert seen == ["стен"]


def test_matching_note_uids_ignores_blank_text_without_reading_store(monkeypatch) -> None:
    def _fail(_text: str) -> dict[str, str]:
        raise AssertionError("the store must not be read for a blank query")

    monkeypatch.setattr(search_mod, "search_study_comments", _fail)

    assert search_mod.matching_note_uids("") == []
    assert search_mod.matching_note_uids("   ") == []


def test_matching_note_uids_degrades_to_no_matches_on_broken_store(monkeypatch) -> None:
    import sqlite3

    def _broken(_text: str) -> dict[str, str]:
        raise OSError("comments db unavailable")

    def _corrupt(_text: str) -> dict[str, str]:
        raise sqlite3.DatabaseError("comments db corrupt")

    monkeypatch.setattr(search_mod, "search_study_comments", _broken)
    assert search_mod.matching_note_uids("стен") == []

    monkeypatch.setattr(search_mod, "search_study_comments", _corrupt)
    assert search_mod.matching_note_uids("стен") == []


def test_merge_appends_only_missing_note_matches() -> None:
    fetched: list[list[str]] = []

    def _fetch(uids: Any) -> list[StudyInfo]:
        fetched.append(list(uids))
        return [_study(uid) for uid in uids]

    result = search_mod.merge_note_match_studies(
        [_study("A"), _study("B")],
        ["B", "C", "D"],
        _fetch,
    )

    assert [s.study_uid for s in result] == ["A", "B", "C", "D"]
    assert fetched == [["C", "D"]]


def test_merge_skips_fetch_when_all_matches_are_listed() -> None:
    def _fetch(_uids: Any) -> list[StudyInfo]:
        raise AssertionError("nothing is missing, so nothing must be fetched")

    result = search_mod.merge_note_match_studies([_study("A")], ["A"], _fetch)
    assert [s.study_uid for s in result] == ["A"]


def test_merge_keeps_server_answer_when_fetch_fails() -> None:
    def _fetch(_uids: Any) -> list[StudyInfo]:
        raise OSError("server went away")

    result = search_mod.merge_note_match_studies([_study("A")], ["A", "B"], _fetch)
    assert [s.study_uid for s in result] == ["A"]


def test_merge_lets_unexpected_fetch_errors_propagate() -> None:
    """A bug in the fetch must reach the dialog worker, not vanish silently."""

    def _fetch(_uids: Any) -> list[StudyInfo]:
        raise ZeroDivisionError("bug in the fetch")

    with pytest.raises(ZeroDivisionError):
        search_mod.merge_note_match_studies([_study("A")], ["A", "B"], _fetch)


def test_merge_deduplicates_fetched_duplicates() -> None:
    def _fetch(uids: Any) -> list[StudyInfo]:
        return [_study(uids[0]), _study(uids[0])]

    result = search_mod.merge_note_match_studies([], ["B"], _fetch)
    assert [s.study_uid for s in result] == ["B"]


def test_studies_with_note_matches_extends_server_answer(monkeypatch) -> None:
    monkeypatch.setattr(search_mod, "search_study_comments", lambda _text: {"N": "найдено в комментарии"})

    result = search_mod.studies_with_note_matches(
        [_study("A")],
        "найдено",
        fetch_by_uids=lambda uids: [_study(uid) for uid in uids],
    )
    assert [s.study_uid for s in result] == ["A", "N"]


def test_studies_with_note_matches_without_text_is_server_answer(monkeypatch) -> None:
    def _fail(_text: str) -> dict[str, str]:
        raise AssertionError("the store must not be read for a blank query")

    monkeypatch.setattr(search_mod, "search_study_comments", _fail)

    result = search_mod.studies_with_note_matches(
        [_study("A")],
        "  ",
        fetch_by_uids=lambda uids: [_study(uid) for uid in uids],
    )
    assert [s.study_uid for s in result] == ["A"]
