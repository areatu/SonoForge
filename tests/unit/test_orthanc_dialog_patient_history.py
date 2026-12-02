"""Unit tests for the prior-study patient history strip (seam 120).

``presentation.orthanc_dialog.patient_history`` fetches, filters by exact
``PatientID``, caches and renders clickable prior-study chips for
``OrthancStudyDialog``.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

from echo_personal_tool.domain.models.orthanc import StudyInfo
from echo_personal_tool.presentation.orthanc_dialog.patient_history import (
    clear_history_chips,
    make_history_chip,
    on_history_chip_clicked,
    on_patient_history_loaded,
    render_patient_history,
    request_patient_history,
)

pytestmark = pytest.mark.gui


def _study(uid: str, pid: str = "P-7", date: str = "20260915") -> StudyInfo:
    return StudyInfo(
        study_uid=uid,
        patient_name="Petrov",
        patient_id=pid,
        study_date=date,
        study_description="TTE Follow-up",
    )


def test_request_and_loaded_filter_out_foreign_patients_and_sort_newest_first() -> None:
    rendered: list[tuple[str, list[str]]] = []
    pool_cls = MagicMock()
    host = SimpleNamespace(
        _history_patient="",
        _history_cache={},
        _history_in_flight=set(),
        _query_service=None,
        _client=MagicMock(),
        _active_workers=[],
        _is_alive=lambda: True,
        _render_patient_history=lambda pid, items: rendered.append((pid, [s.study_uid for s in items])),
        _on_patient_history_loaded=lambda *_a: None,
    )

    request_patient_history(
        host,
        _study("cur", "P-7"),
        signals_cls=MagicMock,
        worker_cls=lambda fn, sig: (fn, sig),
        thread_pool_cls=pool_cls,
    )
    assert "P-7" in host._history_in_flight
    pool_cls.globalInstance.return_value.start.assert_called_once()

    on_patient_history_loaded(
        host,
        "P-7",
        [
            _study("old", "P-7", "20240101"),
            _study("foreign", "OTHER", "20261101"),
            _study("recent", "P-7", "20260501"),
        ],
        None,
    )
    assert "P-7" not in host._history_in_flight
    assert rendered == [("P-7", ["recent", "old"])]


def test_render_chips_and_click_marks_prior_study(qtbot) -> None:
    panel = QWidget()
    qtbot.addWidget(panel)
    chips_host = QWidget(panel)
    chips_layout = QHBoxLayout(chips_host)
    label = QLabel(panel)
    selected: list[tuple[str, bool]] = []
    statuses: list[str] = []

    prior = _study("prior-1", "P-7", "20250601")
    host = SimpleNamespace(
        _current_study_uid="cur",
        _history_patient="P-7",
        _history_cache={"P-7": [prior]},
        _history_panel=panel,
        _history_label=label,
        _history_chips_layout=chips_layout,
        _studies_list=MagicMock(),
    )
    host._clear_history_chips = lambda: clear_history_chips(host)
    host._make_history_chip = lambda s: make_history_chip(host, s)
    host._on_history_chip_clicked = lambda uid: on_history_chip_clicked(
        host,
        uid,
    )
    host._find_study_item = lambda _uid: None
    host._set_study_selected = lambda uid, val: selected.append((uid, val))
    host._set_status = statuses.append

    render_patient_history(host, "P-7", [_study("cur"), prior])

    assert chips_layout.count() == 1
    on_history_chip_clicked(host, "prior-1")
    assert selected == [("prior-1", True)]
    assert len(statuses) == 1

    on_history_chip_clicked(host, "stale-unknown")
    assert selected == [("prior-1", True)]

    clear_history_chips(host)
    assert chips_layout.count() == 0
