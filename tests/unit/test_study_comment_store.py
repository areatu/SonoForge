from __future__ import annotations

from pathlib import Path

from echo_personal_tool.infrastructure.study_comment_store import (
    MAX_COMMENT_LENGTH,
    load_study_comment,
    save_study_comment,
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
