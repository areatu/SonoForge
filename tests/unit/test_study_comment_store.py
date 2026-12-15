from __future__ import annotations

from pathlib import Path

from echo_personal_tool.infrastructure.study_comment_store import (
    MAX_COMMENT_LENGTH,
    comment_matches,
    load_study_comment,
    save_study_comment,
    search_study_comments,
)


def test_study_comment_persists_by_uid_and_can_be_deleted(tmp_path: Path) -> None:
    db = tmp_path / "comments.sqlite3"
    save_study_comment("1.2.3", "Check apical views", path=db)

    assert load_study_comment("1.2.3", path=db) == "Check apical views"
    assert load_study_comment("1.2.4", path=db) == ""

    save_study_comment("1.2.3", "  ", path=db)
    assert load_study_comment("1.2.3", path=db) == ""


def test_study_comment_is_trimmed_and_capped(tmp_path: Path) -> None:
    db = tmp_path / "comments.sqlite3"
    value = " x " + ("y" * (MAX_COMMENT_LENGTH + 5))
    save_study_comment("1.2.3", value, path=db)

    saved = load_study_comment("1.2.3", path=db)
    assert saved.startswith("x ")
    assert len(saved) == MAX_COMMENT_LENGTH


def test_empty_uid_is_ignored(tmp_path: Path) -> None:
    db = tmp_path / "comments.sqlite3"
    save_study_comment("", "not attached", path=db)
    assert not db.exists()
    assert load_study_comment("", path=db) == ""


def test_comment_matches_full_and_partial_words() -> None:
    comment = "Тяжёлый аортальный стеноз, контроль через 6 мес"

    assert comment_matches(comment, "стеноз")  # full word
    assert comment_matches(comment, "стен")  # incomplete word
    assert comment_matches(comment, "СТЕНОЗ")  # case-insensitive
    assert comment_matches(comment, "тяжёл аорт")  # every word must match
    assert not comment_matches(comment, "стеноз митрал")  # a missing word
    assert not comment_matches(comment, "")
    assert not comment_matches(comment, "   ")


def test_search_matches_by_full_or_partial_word(tmp_path: Path) -> None:
    db = tmp_path / "comments.sqlite3"
    save_study_comment("1.2.3", "Тяжёлый аортальный стеноз", path=db)
    save_study_comment("1.2.4", "Контроль МКР через 6 мес", path=db)
    save_study_comment("1.2.5", "Лёгкая митральная регургитация", path=db)

    assert set(search_study_comments("стен", path=db)) == {"1.2.3"}
    assert set(search_study_comments("СТЕНОЗ", path=db)) == {"1.2.3"}
    assert set(search_study_comments("регург", path=db)) == {"1.2.5"}
    assert set(search_study_comments("митр регург", path=db)) == {"1.2.5"}
    assert set(search_study_comments("контр", path=db)) == {"1.2.4"}
    assert search_study_comments("неттакого", path=db) == {}
    assert search_study_comments("", path=db) == {}
    assert search_study_comments("стен", path=db)["1.2.3"] == "Тяжёлый аортальный стеноз"


def test_search_without_database_yields_no_matches(tmp_path: Path) -> None:
    assert search_study_comments("anything", path=tmp_path / "missing.sqlite3") == {}
