"""The «Recent studies» feed of the start page (extracted from MainWindow).

Folder and server histories are merged newest-first, deduplicated by
study UID, and rendered as start-page rows: a date-title, a localized
origin label with the clip count, the folder for reopenable local rows,
and the patient surname only when the preferences allow it.  Stored
measurement records merge into the matching rows as draft counts and the
remaining ones are appended, capped to the eight rows the start page
shows.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.start_page import RecentStudySummary
from echo_personal_tool.presentation.start_page_helpers import stored_record_summaries


def _live_counts_by_study_uid(w: Any) -> tuple[dict[str, int], Any]:
    """Collect in-memory measurement counts from the active store and parked tabs."""
    from echo_personal_tool.application.saved_records import count_study_measurements

    counts: dict[str, int] = {}
    controller = getattr(w, "_controller", None)
    store = getattr(controller, "_measurement_session", None)
    peek = getattr(store, "peek", None)
    tabs_mgr = getattr(w, "_tabs", None)
    for tab in getattr(tabs_mgr, "tabs", ()):
        memory = getattr(tab, "clinical_memory", None)
        for uid, data in getattr(memory, "studies", {}).items():
            extra_manual = len(getattr(memory, "manual_inputs", {}).get(uid, ()))
            total = count_study_measurements(data)
            if extra_manual and not getattr(data, "manual_calculator_inputs", ()):
                total += extra_manual
            if total > counts.get(uid, 0):
                counts[uid] = total
    return counts, peek


def refresh_start_page_recents(w: Any) -> None:
    """Fill «Недавние исследования» from folder/server history and Z2-M (Э5 §7.3)."""
    start_page = getattr(w, "_start_page", None)
    if start_page is None:
        return
    summaries, seen = _recent_run_summaries(w)
    listing, seen_keys = _request_saved_listing(w, seen)
    summaries = _merge_measurement_counts(w, summaries, listing)
    if w._user_preferences.measurement_persistence_enabled:
        summaries.extend(stored_record_summaries(listing, seen_keys))
    start_page.set_recent_studies(summaries[:8])


def _recent_run_summaries(w: Any) -> tuple[list[RecentStudySummary], set[str]]:
    """Rows for this run's studies, newest first, one per study UID.

    Also returns those study UIDs, so the stored records that already have a row
    here are not appended a second time.
    """
    run_records = sorted(
        [
            (record, "folder", w._folder_study_roots.get(record.study_uid, ""))
            for record in w._folder_study_history.records()
        ]
        + [(record, "server", "") for record in w._download_history.records()],
        key=lambda entry: entry[0].downloaded_at,
        reverse=True,
    )
    summaries: list[RecentStudySummary] = []
    seen: set[str] = set()
    for record, origin, folder in run_records:
        if record.study_uid in seen:
            continue
        seen.add(record.study_uid)
        summaries.append(_recent_run_summary(w, record, origin, folder))
    return summaries, seen


def _persistence_keys(study_uids: set[str]) -> set[str]:
    """Opaque keys for the run's studies, from the same helper the repository uses.

    Only called when the stored records are actually going to be read: hashing a
    study UID is the repository's contract, and a history that carries something
    else must not be able to fail a refresh that never touches the disk.
    """
    from echo_personal_tool.application.saved_records import optional_study_key_for_uid

    return {key for uid in study_uids if (key := optional_study_key_for_uid(uid)) is not None}


def _recent_run_summary(w: Any, record: Any, origin: str, folder: str) -> RecentStudySummary:
    """One row: a date-title, the localized origin with the clip count, and the folder."""
    from datetime import datetime

    from echo_personal_tool.application.localization import tr_plural

    date = record.study_datetime.strftime("%Y-%m-%d") if isinstance(record.study_datetime, datetime) else ""
    title = " · ".join(part for part in (date, str(record.description or "")) if part)
    origin_label = tr("start_page.recent_studies_local" if origin == "folder" else "start_page.recent_studies_server")
    clip_count = int(record.clip_count or 0)
    details = f"{tr_plural('start_page.recent_studies_clips', clip_count)} · {origin_label}"
    history = w._folder_study_history if origin == "folder" else w._download_history
    return RecentStudySummary(
        key=str(record.study_uid or title),
        title=title or origin_label,
        details=details,
        origin=origin,
        folder=folder,
        study_uid=str(record.study_uid or ""),
        available=bool(folder) if origin == "folder" else True,
        study_date=date,
        clip_count=clip_count,
        patient_surname=(
            history.patient_surname(record.study_uid) if w._user_preferences.start_page_show_patient_data else ""
        ),
    )


def _request_saved_listing(w: Any, study_uids: set[str]) -> tuple[Any, set[str]]:
    """Ask the persistence worker for stored records, but only when that is enabled.

    The opaque keys are built at the same moment and under the same condition,
    so a refresh with persistence off never hashes a study UID at all.
    """
    if not w._user_preferences.measurement_persistence_enabled:
        return None, set()
    return w._request_saved_records(), _persistence_keys(study_uids)


def _merge_measurement_counts(w: Any, summaries: list[RecentStudySummary], listing: Any) -> list[RecentStudySummary]:
    """Attach the measurement count each row can honestly claim.

    Three sources are combined per study: stored rows (matched through the opaque
    key the repository writes, so no patient or study UID is exposed to the start
    page), the live in-memory store, and any draft being edited right now. The row
    reports the largest, so a draft never disappears behind a stale stored count.
    """
    live_counts, peek_store = _live_counts_by_study_uid(w)
    counts_by_key: dict[str, int] = {}
    if w._user_preferences.measurement_persistence_enabled and listing is not None:
        counts_by_key = {
            record.key: int(record.measurement_count or 0)
            for record in getattr(listing, "records", ())
            if record.readable
        }
    if not (counts_by_key or live_counts or callable(peek_store)):
        return summaries

    from dataclasses import replace as _replace_summary

    from echo_personal_tool.application.saved_records import (
        count_study_measurements,
        optional_study_key_for_uid,
    )

    merged: list[RecentStudySummary] = []
    for summary in summaries:
        uid = summary.study_uid
        key = optional_study_key_for_uid(uid) if uid and counts_by_key else None
        stored_count = counts_by_key.get(key, 0) if key is not None else 0
        live_count = live_counts.get(uid, 0) if uid else 0
        if uid and callable(peek_store):
            active_data = peek_store(uid)
            if active_data is not None:
                live_count = max(live_count, count_study_measurements(active_data))
        count = max(stored_count, live_count)
        merged.append(_replace_summary(summary, measurement_count=count) if count > 0 else summary)
    return merged
