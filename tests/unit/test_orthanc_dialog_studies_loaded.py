"""Unit tests for handling completed study-list queries (seam 108).

``presentation.orthanc_dialog.studies_loaded.on_studies_loaded`` resets
per-query caches and selection state, rebuilds study rows, re-applies
client filters, triggers enrichment and preselection, updates status and
schedules visible-row prefetch.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from PySide6.QtCore import QTimer

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.study_selection import StudySelection
from echo_personal_tool.presentation.orthanc_dialog.studies_loaded import (
    on_studies_loaded,
)

pytestmark = pytest.mark.gui


class _FakeHost:
    def __init__(self, *, alive: bool = True) -> None:
        self._alive = alive
        self._studies: list[object] = []
        self._studies_by_uid: dict[str, object] = {}
        self._series_cache = {"stale": ["s1"]}
        self._series_errors = {"stale": "err"}
        self._series_loaded = {"stale"}
        self._study_stats = {"stale": "st"}
        self._study_thumbnails = {"stale": ("stale", "s1")}
        self._selection = StudySelection()
        self._selection.select_study("stale", ["s1"])
        self._study_states = {"stale": ("a", "b")}
        self._prefetch_queue: list[str] = ["stale"]
        self._prefetching = {"stale"}
        self._current_study_uid = "stale"
        self._history_patient = "P-1"
        self.events: list[str] = []
        self.statuses: list[str] = []

    def _is_alive(self) -> bool:
        return self._alive

    def _render_patient_history(self, patient_id: str, studies: list[object]) -> None:
        self.events.append(f"history:{patient_id}:{len(studies)}")

    def _build_study_rows(self, studies: list[object]) -> None:
        self.events.append(f"rows:{len(studies)}")

    def _apply_client_filters(self) -> None:
        self.events.append("filters")

    def _start_enrichment(self) -> None:
        self.events.append("enrichment")

    def _apply_preselected_study(self) -> None:
        self.events.append("preselect")

    def _set_status(self, text: str) -> None:
        self.statuses.append(text)

    def _update_load_button(self) -> None:
        self.events.append("load_btn")

    def _update_empty_states(self) -> None:
        self.events.append("empty_states")

    def _update_selection_summary(self) -> None:
        self.events.append("summary")

    def _prefetch_visible_studies(self) -> None:
        self.events.append("prefetch")


def test_dead_dialog_is_ignored() -> None:
    host = _FakeHost(alive=False)

    on_studies_loaded(host, [SimpleNamespace(study_uid="1.2.3")])

    assert host.events == []
    assert host.statuses == []
    assert "stale" in host._series_cache


def test_resets_caches_rebuilds_rows_and_schedules_prefetch() -> None:
    host = _FakeHost()
    studies = [
        SimpleNamespace(study_uid="u1"),
        SimpleNamespace(study_uid="u2"),
    ]
    scheduled: list[tuple[int, object]] = []

    with patch.object(QTimer, "singleShot", side_effect=lambda ms, fn: scheduled.append((ms, fn))):
        on_studies_loaded(host, studies)

    assert list(host._studies_by_uid) == ["u1", "u2"]
    assert host._series_cache == {}
    assert host._series_errors == {}
    assert host._series_loaded == set()
    assert host._study_stats == {}
    assert host._study_thumbnails == {}
    assert host._selection.study_uids() == []
    assert host._prefetch_queue == ["u1", "u2"]
    assert host._current_study_uid == ""
    assert host._history_patient == ""
    assert host.events == [
        "history::0",
        "rows:2",
        "filters",
        "enrichment",
        "preselect",
        "load_btn",
        "empty_states",
        "summary",
    ]
    assert host.statuses == [tr("orthanc.studies_found", count=2)]
    assert scheduled == [(0, host._prefetch_visible_studies)]


def test_empty_result_without_error_reports_ready() -> None:
    host = _FakeHost()

    with patch.object(QTimer, "singleShot"):
        on_studies_loaded(host, [])

    assert host.statuses == [tr("orthanc.ready")]


def test_query_error_is_clipped_and_surfaced() -> None:
    host = _FakeHost()
    long_error = "X" * 250

    with patch.object(QTimer, "singleShot"):
        on_studies_loaded(host, [], error=long_error)

    assert host.statuses == [tr("orthanc.find_error", message="X" * 200)]
