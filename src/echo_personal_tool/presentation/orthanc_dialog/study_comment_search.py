"""Local study-comment search for the Orthanc browser dialog.

The dialog search box matches the patient name on the server *and* the local
study comments (notes) saved by the user.  A comment match brings the study
into the result list even when the server-side name query never returned it:
the extra studies are fetched by Study Instance UID in one batch and merged
with the server answer.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable, Sequence

import httpx

from echo_personal_tool.application.study_comments import search_study_comments
from echo_personal_tool.domain.models.orthanc import StudyInfo
from echo_personal_tool.infrastructure.dimse_client import DimseAssociationError
from echo_personal_tool.infrastructure.orthanc_client import DownloadCancelled

log = logging.getLogger(__name__)

#: Failures a study lookup can hit without anything being wrong in the UI:
#: HTTP/socket errors, a refused DIMSE association, a cancelled download and
#: malformed server payloads.  Everything else — a bug or a transport-policy
#: block — must reach the dialog's query worker, which reports it.
EXPECTED_FETCH_ERRORS = (
    OSError,
    httpx.HTTPError,
    DimseAssociationError,
    DownloadCancelled,
    ValueError,
    KeyError,
    TypeError,
    IndexError,
)


def matching_note_uids(text: str) -> list[str]:
    """Study UIDs whose local comment matches *text* (full or partial words).

    A broken comments database degrades to "no matches" — a local-notes search
    must never break the server study list.
    """
    if not str(text).split():
        return []
    try:
        return list(search_study_comments(text))
    except (OSError, sqlite3.Error) as exc:
        log.warning("Could not search local study comments (%s)", type(exc).__name__)
        return []


def merge_note_match_studies(
    studies: Sequence[StudyInfo],
    note_uids: Sequence[str],
    fetch_by_uids: Callable[[Sequence[str]], Sequence[StudyInfo]],
) -> list[StudyInfo]:
    """Return *studies* plus the note matches not already present.

    *fetch_by_uids* is called once with the still-missing UIDs; expected
    lookup failures (:data:`EXPECTED_FETCH_ERRORS`) and misses simply leave
    the server answer unchanged (the notes stay a local hint, not a hard
    dependency on the server).
    """
    present = {study.study_uid for study in studies}
    missing = [uid for uid in note_uids if uid not in present]
    if not missing:
        return list(studies)
    try:
        fetched = fetch_by_uids(missing)
    except EXPECTED_FETCH_ERRORS as exc:
        log.warning("Could not fetch studies for note matches (%s)", type(exc).__name__)
        return list(studies)
    merged = list(studies)
    seen = set(present)
    for study in fetched:
        if study.study_uid not in seen:
            seen.add(study.study_uid)
            merged.append(study)
    return merged


def studies_with_note_matches(
    studies: Sequence[StudyInfo],
    text: str,
    *,
    fetch_by_uids: Callable[[Sequence[str]], Sequence[StudyInfo]],
) -> list[StudyInfo]:
    """Server *studies* extended by studies whose local comment matches *text*."""
    note_uids = matching_note_uids(text)
    if not note_uids:
        return list(studies)
    return merge_note_match_studies(studies, note_uids, fetch_by_uids)
