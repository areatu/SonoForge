"""Local-only short comments attached to DICOM Study Instance UIDs.

Comments are kept outside the disposable PACS download cache so they survive
application restarts and cache cleanup. They are never written back to PACS.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

MAX_COMMENT_LENGTH = 2000


def _db_path() -> Path:
    from echo_personal_tool.infrastructure.paths import data_dir

    return data_dir() / "study_comments.sqlite3"


def save_study_comment(study_uid: str, comment: str, *, path: Path | None = None) -> None:
    """Save a study comment locally; an empty value removes the saved comment."""
    uid = str(study_uid).strip()
    if not uid:
        return
    value = str(comment).strip()[:MAX_COMMENT_LENGTH]
    target = Path(path) if path is not None else _db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(target, timeout=3.0) as db:
        db.execute("CREATE TABLE IF NOT EXISTS study_comments (study_uid TEXT PRIMARY KEY, comment TEXT NOT NULL)")
        if value:
            db.execute(
                "INSERT INTO study_comments(study_uid, comment) VALUES (?, ?) "
                "ON CONFLICT(study_uid) DO UPDATE SET comment = excluded.comment",
                (uid, value),
            )
        else:
            db.execute("DELETE FROM study_comments WHERE study_uid = ?", (uid,))


def load_study_comment(study_uid: str, *, path: Path | None = None) -> str:
    """Return the locally saved comment for *study_uid*, or an empty string."""
    uid = str(study_uid).strip()
    if not uid:
        return ""
    target = Path(path) if path is not None else _db_path()
    if not target.is_file():
        return ""
    with sqlite3.connect(target, timeout=3.0) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='study_comments'").fetchone()
        if exists is None:
            return ""
        row = db.execute("SELECT comment FROM study_comments WHERE study_uid = ?", (uid,)).fetchone()
    return str(row[0]) if row else ""


def comment_matches(comment: str, query: str) -> bool:
    """Case-insensitive match of *query* words against a saved *comment*.

    The query splits on whitespace; every word must occur in the comment as a
    substring, so both full words and incomplete words match (``стен`` finds
    «тяжёлый стеноз»).  A query that is empty (or whitespace only) matches
    nothing.
    """
    words = [word.casefold() for word in str(query).split()]
    if not words:
        return False
    text = str(comment).casefold()
    return all(word in text for word in words)


def search_study_comments(query: str, *, path: Path | None = None) -> dict[str, str]:
    """Return ``{study_uid: comment}`` for saved comments matching *query*.

    Matching is by full or partial word (see :func:`comment_matches`).  An
    empty query — and a missing database — yield an empty mapping.
    """
    if not str(query).split():
        return {}
    target = Path(path) if path is not None else _db_path()
    if not target.is_file():
        return {}
    with sqlite3.connect(target, timeout=3.0) as db:
        exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='study_comments'").fetchone()
        if exists is None:
            return {}
        rows = db.execute("SELECT study_uid, comment FROM study_comments").fetchall()
    return {str(uid): str(comment) for uid, comment in rows if comment_matches(str(comment), query)}
