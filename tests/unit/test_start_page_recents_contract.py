"""What the start-page recents feed is told, for a given pair of histories.

``refresh_start_page_recents`` needs a window, and importing its module is safe
without Qt only because the row type lives in a Qt-free module. Rather than
pretend a whole window exists, the four stages are compiled on their own and
run against recording doubles: the histories, the preferences, the persistence
listing and the in-memory measurement store are all fakes, and the only real
collaborators are the pure saved-record helpers.

These expectations were recorded from the implementation before it was split
into stages, so they describe the behaviour that must not change.
"""

from __future__ import annotations

import ast
import sys
from datetime import datetime
from pathlib import Path
from types import ModuleType, SimpleNamespace

from echo_personal_tool.application.localization import tr, tr_plural
from echo_personal_tool.application.saved_records import (
    count_study_measurements,
    optional_study_key_for_uid,
)
from echo_personal_tool.application.study_measurement_session import StudyMeasurementData
from echo_personal_tool.presentation.study_browser import RecentStudySummary

SOURCE = Path("src/echo_personal_tool/presentation/window/start_page_recents.py")
STAGES = (
    "refresh_start_page_recents",
    "_recent_run_summaries",
    "_recent_run_summary",
    "_persistence_keys",
    "_request_saved_listing",
    "_merge_measurement_counts",
    "_live_counts_by_study_uid",
)

UID = "1.2.3"
STORED_KEY = optional_study_key_for_uid(UID)


def _compile_stages() -> object:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    wanted = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in STAGES:
            node.decorator_list = []
            wanted.append(node)
    missing = set(STAGES) - {node.name for node in wanted}
    if missing:
        raise AssertionError(f"stages not found: {sorted(missing)}")
    future = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations", asname=None)], level=0)
    module = ast.Module(body=[future] + wanted, type_ignores=[])
    ast.fix_missing_locations(module)
    return compile(module, str(SOURCE), "exec")


def _namespace() -> dict:
    namespace = {
        "RecentStudySummary": RecentStudySummary,
        "stored_record_summaries": _stored_record_summaries,
        "tr": tr,
        "tr_plural": tr_plural,
        "count_study_measurements": count_study_measurements,
        "optional_study_key_for_uid": optional_study_key_for_uid,
        "Any": object,
    }
    exec(_compile_stages(), namespace)  # noqa: S102 - the subject under test
    return namespace
    exec(_compile_stages(), namespace)  # noqa: S102 - the subject under test
    return namespace


def _stored_record_summaries(listing, seen_keys):
    """The real helper, without dragging the Qt-bearing start_page module in.

    ``start_page_helpers`` imports the row type from ``presentation.start_page``,
    and that module builds Qt widgets. The type itself is Qt-free, so a stand-in
    module re-exports it and the helper's own logic stays under test.
    """
    stub = ModuleType("echo_personal_tool.presentation.start_page")
    stub.RecentStudySummary = RecentStudySummary
    sys.modules.setdefault("echo_personal_tool.presentation.start_page", stub)
    from echo_personal_tool.presentation import start_page_helpers

    return start_page_helpers.stored_record_summaries(listing, seen_keys)


# --------------------------------------------------------------------------- doubles


def _record(uid=UID, *, downloaded_at=datetime(2026, 3, 1), description="A4C", clips=3):
    return SimpleNamespace(
        study_uid=uid,
        downloaded_at=downloaded_at,
        study_datetime=datetime(2026, 2, 28),
        description=description,
        clip_count=clips,
    )


class _History:
    def __init__(self, records, surnames=None):
        self._records = list(records)
        self._surnames = surnames or {}

    def records(self):
        return list(self._records)

    def patient_surname(self, uid):
        return self._surnames.get(uid, "")


class _Listing:
    def __init__(self, records, *, failed=False, unreadable=0):
        self.records = list(records)
        self.failed = failed
        self.unreadable = unreadable

    def __iter__(self):
        return iter(self.records)


class _Prefs:
    def __init__(self, *, persistence=True, show_patient=True):
        self.measurement_persistence_enabled = persistence
        self.start_page_show_patient_data = show_patient


class _StartPage:
    def __init__(self):
        self.rows = None

    def set_recent_studies(self, rows):
        self.rows = list(rows)


def _data(n: int) -> StudyMeasurementData:
    return StudyMeasurementData(linear_measurements=tuple(object() for _ in range(n)))


def _window(
    *,
    folder=(),
    server=(),
    roots=None,
    persistence=True,
    show_patient=True,
    listing=None,
    peek=None,
    tabs=(),
    surnames=None,
    start_page=True,
):
    window = SimpleNamespace()
    window._start_page = _StartPage() if start_page else None
    window._folder_study_history = _History(folder, surnames)
    window._download_history = _History(server)
    window._folder_study_roots = dict(roots or {})
    window._user_preferences = _Prefs(persistence=persistence, show_patient=show_patient)
    window._request_saved_records = lambda: listing
    controller = SimpleNamespace()
    controller._measurement_session = SimpleNamespace(peek=peek) if peek is not None else None
    window._controller = controller
    window._tabs = SimpleNamespace(
        tabs=[
            SimpleNamespace(
                clinical_memory=SimpleNamespace(studies=studies, manual_inputs=manual),
            )
            for studies, manual in tabs
        ]
    )
    return window


def _rows(window) -> list[RecentStudySummary]:
    namespace = _namespace()
    for stage in STAGES:
        if stage != "refresh_start_page_recents":
            setattr(window, stage, namespace[stage])
    namespace["refresh_start_page_recents"](window)
    return None if window._start_page is None else window._start_page.rows


def _stored(uid=UID, count=2, *, readable=True, saved_at="2026-03-05T10:00:00+00:00"):
    return SimpleNamespace(
        key=optional_study_key_for_uid(uid), measurement_count=count, readable=readable, saved_at=saved_at
    )


# --------------------------------------------------------------------------- tests


def test_a_missing_start_page_is_a_no_op() -> None:
    assert _rows(_window(start_page=False, folder=[_record()])) is None


def test_an_empty_feed_is_set_not_left_stale() -> None:
    assert _rows(_window()) == []


def test_rows_come_newest_first_and_carry_the_origin() -> None:
    older = _record("1.1", downloaded_at=datetime(2026, 3, 1))
    newer = _record("1.2", downloaded_at=datetime(2026, 3, 4))

    rows = _rows(_window(folder=[older], server=[newer], roots={"1.1": "/studies/1.1"}))

    assert [row.study_uid for row in rows] == ["1.2", "1.1"], "server copy is newer"
    assert [row.origin for row in rows] == ["server", "folder"]
    assert (
        rows[0].details
        == f"{tr_plural('start_page.recent_studies_clips', 3)} · {tr('start_page.recent_studies_server')}"
    )
    assert (
        rows[1].details
        == f"{tr_plural('start_page.recent_studies_clips', 3)} · {tr('start_page.recent_studies_local')}"
    )
    assert rows[0].title == "2026-02-28 · A4C", "study date, then the description"
    assert rows[0].study_date == "2026-02-28"
    assert rows[0].clip_count == 3


def test_a_study_in_both_histories_is_listed_once() -> None:
    shared = _record(downloaded_at=datetime(2026, 3, 1))
    folder_copy = _record(downloaded_at=datetime(2026, 2, 1))

    rows = _rows(_window(folder=[folder_copy], server=[shared], roots={UID: "/studies/a"}))

    assert len(rows) == 1, "one study gets one row even when both histories know it"
    assert rows[0].origin == "server", "the newest record supplies the row, whichever history it came from"
    assert rows[0].available is True


def test_a_folder_row_is_available_only_when_its_root_is_known() -> None:
    rows = _rows(_window(folder=[_record("1.1"), _record("1.2")], roots={"1.1": "/studies/1.1"}))

    by_uid = {row.study_uid: row for row in rows}
    assert by_uid["1.1"].available is True
    assert by_uid["1.1"].folder == "/studies/1.1"
    assert by_uid["1.2"].available is False, "no root means the study cannot be reopened"


def test_a_server_row_is_always_available() -> None:
    (row,) = _rows(_window(server=[_record()]))

    assert row.available is True
    assert row.folder == ""


def test_the_surname_is_shown_only_behind_the_preference() -> None:
    on = _rows(_window(folder=[_record()], show_patient=True, surnames={UID: "IVANOV"}))
    off = _rows(_window(folder=[_record()], show_patient=False, surnames={UID: "IVANOV"}))

    assert on[0].patient_surname == "IVANOV"
    assert off[0].patient_surname == ""


def test_a_record_without_a_usable_datetime_keeps_the_description() -> None:
    broken = _record()
    broken.study_datetime = "2026-02-28"  # a string, not a datetime

    (row,) = _rows(_window(folder=[broken]))

    assert row.title == "A4C"
    assert row.study_date == ""


def test_a_record_without_a_uid_still_gets_a_key() -> None:
    anonymous = _record(uid="")
    anonymous.description = ""

    (row,) = _rows(_window(folder=[anonymous]))
    nameless = _record(uid="")
    nameless.description = ""
    nameless.study_datetime = None
    (blank,) = _rows(_window(folder=[nameless]))

    assert row.study_uid == ""
    assert row.key == "2026-02-28", "with no UID the date-title becomes the key"
    assert blank.title == tr("start_page.recent_studies_local"), "the origin label keeps the row legible"
    assert blank.key == "", "with no UID and no title there is nothing left to key on"


def test_the_feed_is_capped_at_eight_rows() -> None:
    many = [_record(str(i), downloaded_at=datetime(2026, 1, 1)) for i in range(12)]

    rows = _rows(_window(folder=many))

    assert len(rows) == 8


def test_no_persistence_request_is_made_when_the_feature_is_off() -> None:
    window = _window(folder=[_record()], persistence=False, listing=_Listing([_stored()]))
    calls = []
    requested = window._request_saved_records
    window._request_saved_records = lambda: calls.append(requested()) or requested()

    rows = _rows(window)

    assert calls == [], "an off feature must not ask the worker for stored records"
    assert [row.key for row in rows] == [UID], "the stored row is not appended"


def test_a_history_that_carries_a_non_string_uid_still_refreshes() -> None:
    """With persistence off nothing is hashed, so a sloppy record cannot break the feed.

    This is a regression: the first version built the opaque keys unconditionally
    and a mocked history raised `TypeError: expected string or bytes-like object`.
    """
    from unittest.mock import MagicMock

    sloppy = _record()
    sloppy.study_uid = MagicMock()

    rows = _rows(_window(folder=[sloppy], persistence=False))

    assert len(rows) == 1
    assert rows[0].measurement_count == 0


def test_stored_records_are_appended_after_the_run_rows() -> None:
    other = _stored("9.9")

    rows = _rows(_window(folder=[_record()], roots={UID: "/a"}, listing=_Listing([other])))

    assert [row.origin for row in rows] == ["folder", "stored"]
    stored_row = rows[1]
    assert stored_row.title == f"2026-03-05 · {tr('start_page.recent_studies_saved')}"
    assert stored_row.details == (
        f"{tr_plural('start_page.recent_studies_measurements', 2)} · {tr('start_page.recent_studies_saved')}"
    )
    assert stored_row.available is False
    assert stored_row.measurement_count == 2
    assert stored_row.key == optional_study_key_for_uid("9.9")


def test_a_stored_record_for_a_known_study_is_not_repeated() -> None:
    original = _stored(count=2)

    rows = _rows(_window(folder=[_record()], roots={UID: "/a"}, listing=_Listing([original])))

    assert [row.origin for row in rows] == ["folder"], "the study already has a row from this run"
    assert all(row.key != STORED_KEY for row in rows)


def test_a_failed_listing_becomes_one_honest_row() -> None:
    rows = _rows(_window(listing=_Listing([], failed=True)))

    assert [row.key for row in rows] == ["stored-unavailable"]
    assert rows[0].title == tr("start_page.recent_studies_failed")


def test_unreadable_records_are_aggregated_not_listed() -> None:
    rows = _rows(_window(listing=_Listing([_stored(readable=False)], unreadable=2)))

    assert all(row.key != STORED_KEY for row in rows), "a damaged document is not a row"
    assert any(row.key == "stored-unreadable" for row in rows)


def test_the_live_store_count_wins_over_a_stale_stored_one() -> None:
    rows = _rows(
        _window(
            folder=[_record()],
            roots={UID: "/a"},
            listing=_Listing([_stored(count=2)]),
            peek=lambda uid: _data(7) if uid == UID else None,
        )
    )

    assert rows[0].measurement_count == 7


def test_a_larger_stored_count_wins_over_the_live_one() -> None:
    rows = _rows(
        _window(
            folder=[_record()],
            roots={UID: "/a"},
            listing=_Listing([_stored(count=6)]),
            peek=lambda uid: _data(2) if uid == UID else None,
        )
    )

    assert rows[0].measurement_count == 6


def test_a_parked_tab_contributes_its_own_count() -> None:
    rows = _rows(_window(folder=[_record()], roots={UID: "/a"}, tabs=[({UID: _data(4)}, {})]))

    assert rows[0].measurement_count == 4


def test_a_damaged_stored_row_does_not_lend_its_count_to_the_run_row() -> None:
    rows = _rows(
        _window(
            folder=[_record()],
            roots={UID: "/a"},
            listing=_Listing([_stored(count=9, readable=False)], unreadable=1),
        )
    )

    assert rows[0].measurement_count == 0, "a damaged document is not evidence of measurements"


def test_a_study_with_no_measurements_keeps_its_zero() -> None:
    rows = _rows(_window(folder=[_record()], roots={UID: "/a"}))

    assert rows[0].measurement_count == 0


def test_a_draft_for_an_unknown_study_changes_nothing() -> None:
    rows = _rows(_window(folder=[_record()], roots={UID: "/a"}, peek=lambda uid: _data(5 if uid == "9.9" else 0)))

    assert rows[0].measurement_count == 0
