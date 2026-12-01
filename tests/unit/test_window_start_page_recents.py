"""Unit tests for the start-page recents feed (seam 73).

``presentation.window.start_page_recents`` merges the folder and the
server histories newest-first, deduplicates by study UID, builds the
row summaries (title, localized origin, clip count, patient surname
behind the preference flag), merges stored measurement records as draft
counts, and caps the feed at eight rows.  ``tr``/``tr_plural`` are
stubbed, the saved-records collaborators are recorders.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.start_page import RecentStudySummary
from echo_personal_tool.presentation.window import start_page_recents

pytestmark = pytest.mark.gui


def _record(study_uid, downloaded_at, *, description="A4C", datetime_value=None, clips=3):
    return SimpleNamespace(
        study_uid=study_uid,
        downloaded_at=downloaded_at,
        study_datetime=datetime_value or datetime(2026, 3, 1),
        description=description,
        clip_count=clips,
    )


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeWindow:
    def __init__(self, *, show_patient: bool = True, persistence: bool = False, start_page=None) -> None:
        self.log: list = []
        self._start_page = start_page if start_page is not False else None
        self._folder_study_roots: dict = {}
        self._folder_study_history = SimpleNamespace(
            records=_recorder(self.log, "folder_records", []),
            patient_surname=_recorder(self.log, "folder_surname", "Иванов"),
        )
        self._download_history = SimpleNamespace(
            records=_recorder(self.log, "server_records", []),
            patient_surname=_recorder(self.log, "server_surname", "Петров"),
        )
        self._user_preferences = SimpleNamespace(
            start_page_show_patient_data=show_patient,
            measurement_persistence_enabled=persistence,
        )
        self._request_saved_records = _recorder(self.log, "request_saved_records", None)


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(start_page_recents, "tr", lambda key, **kw: f"TR[{key}]")
    monkeypatch.setattr(
        "echo_personal_tool.application.localization.tr_plural",
        lambda key, n: f"PLURAL[{key}:{n}]",
    )
    monkeypatch.setattr(
        "echo_personal_tool.application.saved_records.optional_study_key_for_uid",
        lambda uid: f"key-{uid}" if uid else None,
    )
    monkeypatch.setattr(
        start_page_recents,
        "stored_record_summaries",
        lambda _listing, _seen: ("stored-1", "stored-2"),
    )


def _summary_titles(summaries):
    return [s.title for s in summaries]


def test_a_missing_start_page_is_a_no_op() -> None:
    w = FakeWindow(start_page=False)
    w._folder_study_history.records = _recorder(w.log, "folder_records", [_record("uid-1", datetime(2026, 1, 1))])
    start_page_recents.refresh_start_page_recents(w)
    assert w.log == []


def test_the_server_record_comes_first_and_rows_carry_labels() -> None:
    sink: list = []
    w = FakeWindow(start_page=SimpleNamespace(set_recent_studies=lambda rows: sink.append(rows)))
    folder = _record("uid-f", datetime(2026, 1, 1), description="Old")
    server = _record("uid-s", datetime(2026, 2, 1), description="New")
    w._folder_study_history.records = _recorder(w.log, "folder_records", [folder])
    w._download_history.records = _recorder(w.log, "server_records", [server])
    start_page_recents.refresh_start_page_recents(w)
    rows = sink[0]
    assert [row.origin for row in rows] == ["server", "folder"]
    assert rows[0].title == "2026-03-01 · New"
    assert rows[0].details == "PLURAL[start_page.recent_studies_clips:3] · TR[start_page.recent_studies_server]"
    assert rows[0].available is True
    assert rows[1].details.endswith("TR[start_page.recent_studies_local]")
    assert rows[1].available is False  # no folder root registered


def test_duplicate_study_uids_keep_only_the_newest_row() -> None:
    sink: list = []
    w = FakeWindow(start_page=SimpleNamespace(set_recent_studies=lambda rows: sink.append(rows)))
    old = _record("uid-1", datetime(2026, 1, 1), description="Old")
    new = _record("uid-1", datetime(2026, 2, 1), description="New")
    w._folder_study_history.records = _recorder(w.log, "folder_records", [old])
    w._download_history.records = _recorder(w.log, "server_records", [new])
    start_page_recents.refresh_start_page_recents(w)
    assert len(sink[0]) == 1
    assert sink[0][0].title == "2026-03-01 · New"


def test_the_patient_surname_follows_the_preference_flag() -> None:
    sink: list = []
    w = FakeWindow(start_page=SimpleNamespace(set_recent_studies=lambda rows: sink.append(rows)))
    record = _record("uid-1", datetime(2026, 1, 1))
    w._folder_study_roots = {"uid-1": "/data/uid-1"}
    w._folder_study_history.records = _recorder(w.log, "folder_records", [record])
    start_page_recents.refresh_start_page_recents(w)
    assert sink[0][0].patient_surname == "Иванов"
    assert sink[0][0].available is True

    w2 = FakeWindow(start_page=SimpleNamespace(set_recent_studies=lambda rows: sink.append(rows)), show_patient=False)
    w2._folder_study_history.records = _recorder(w2.log, "folder_records", [record])
    start_page_recents.refresh_start_page_recents(w2)
    assert sink[1][0].patient_surname == ""


def test_a_description_only_row_falls_back_to_the_origin_label() -> None:
    sink: list = []
    w = FakeWindow(start_page=SimpleNamespace(set_recent_studies=lambda rows: sink.append(rows)))
    record = _record("uid-1", datetime(2026, 1, 1), description="", datetime_value=None)
    record.study_datetime = "not-a-datetime"
    w._download_history.records = _recorder(w.log, "server_records", [record])
    start_page_recents.refresh_start_page_recents(w)
    row = sink[0][0]
    assert row.title == "TR[start_page.recent_studies_server]"
    assert row.study_date == ""


def test_stored_records_merge_as_draft_counts_and_extend_the_feed() -> None:
    sink: list = []
    w = FakeWindow(
        start_page=SimpleNamespace(set_recent_studies=lambda rows: sink.append(rows)),
        persistence=True,
    )
    record = _record("uid-1", datetime(2026, 1, 1))
    w._folder_study_history.records = _recorder(w.log, "folder_records", [record])
    listing = SimpleNamespace(records=[SimpleNamespace(key="key-uid-1", measurement_count=4, readable=True)])
    w._request_saved_records = _recorder(w.log, "request_saved_records", listing)
    start_page_recents.refresh_start_page_recents(w)
    rows = sink[0]
    assert rows[0].measurement_count == 4
    assert list(rows[-2:]) == ["stored-1", "stored-2"]


def test_the_feed_is_capped_at_eight_rows() -> None:
    sink: list = []
    w = FakeWindow(start_page=SimpleNamespace(set_recent_studies=lambda rows: sink.append(rows)))
    records = [_record(f"uid-{i}", datetime(2026, 1, 1) + timedelta(hours=i), description=f"r{i}") for i in range(12)]
    w._folder_study_history.records = _recorder(w.log, "folder_records", records)
    start_page_recents.refresh_start_page_recents(w)
    assert len(sink[0]) == 8
    assert isinstance(sink[0][0], RecentStudySummary)
