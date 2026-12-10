"""Application boundary for local-only Orthanc study comments."""

from __future__ import annotations


def load_study_comment(study_uid: str) -> str:
    """Read a locally stored study comment by DICOM Study Instance UID."""
    from echo_personal_tool.infrastructure.study_comment_store import load_study_comment as load

    return load(study_uid)


def save_study_comment(study_uid: str, comment: str) -> None:
    """Save or remove a locally stored study comment."""
    from echo_personal_tool.infrastructure.study_comment_store import save_study_comment as save

    save(study_uid, comment)
