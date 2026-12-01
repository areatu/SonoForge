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
    from datetime import datetime

    from echo_personal_tool.application.localization import tr_plural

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
        date = record.study_datetime.strftime("%Y-%m-%d") if isinstance(record.study_datetime, datetime) else ""
        title = " · ".join(part for part in (date, str(record.description or "")) if part)
        origin_label = tr(
            "start_page.recent_studies_local" if origin == "folder" else "start_page.recent_studies_server"
        )
        clip_count = int(record.clip_count or 0)
        details = f"{tr_plural('start_page.recent_studies_clips', clip_count)} · {origin_label}"
        summaries.append(
            RecentStudySummary(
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
                    (w._folder_study_history if origin == "folder" else w._download_history).patient_surname(
                        record.study_uid
                    )
                    if w._user_preferences.start_page_show_patient_data
                    else ""
                ),
            )
        )
    live_counts, peek_store = _live_counts_by_study_uid(w)
    counts_by_key: dict[str, int] = {}
    listing = None
    if w._user_preferences.measurement_persistence_enabled:
        # Stored rows are matched to this run's studies through the same
        # opaque key the repository writes, so no patient or study UID has
        # to be exposed to the start page.
        from echo_personal_tool.application.saved_records import optional_study_key_for_uid

        seen_keys = {key for study_uid in seen if (key := optional_study_key_for_uid(study_uid)) is not None}
        # a stored record matched to a row of this run turns the row
        # into a draft («N изм. · черновик») — the count rides on the
        # reopenable row instead of vanishing with the skipped stored row.
        listing = w._request_saved_records()
        if listing is not None:
            counts_by_key = {
                record.key: int(record.measurement_count or 0)
                for record in getattr(listing, "records", ())
                if record.readable
            }
    if counts_by_key or live_counts or callable(peek_store):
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
        summaries = merged
    if w._user_preferences.measurement_persistence_enabled:
        summaries.extend(stored_record_summaries(listing, seen_keys))
    start_page.set_recent_studies(summaries[:8])
