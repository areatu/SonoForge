"""Unit tests for OrthancStudyDialog download queue orchestration (seam 118).

``presentation.orthanc_dialog.download_queue`` handles missing-series
readiness prefetching, background-mode release, batch initiation, worker
dispatch and post-download UI reset.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from PySide6.QtCore import Qt

from echo_personal_tool.application.download_batch import (
    DownloadBatch,
    DownloadBatchAttribute,
)
from echo_personal_tool.application.study_selection import StudySelection
from echo_personal_tool.presentation.orthanc_dialog.download_queue import (
    continue_in_background,
    ensure_selection_ready,
    maybe_run_pending_action,
    on_load,
    on_save_to_disk,
    reset_after_download,
    start_next_download,
    start_next_download_to_disk,
)

pytestmark = pytest.mark.gui


class _FakeQueueHost:
    _downloading = DownloadBatchAttribute("active")
    _background_requested = DownloadBatchAttribute("background_requested")
    _pending_downloads = DownloadBatchAttribute("queue")
    _completed_downloads = DownloadBatchAttribute("completed")
    _total_studies = DownloadBatchAttribute("total")

    def __init__(self) -> None:
        self._alive = True
        self.download_batch = DownloadBatch()
        self._selection = StudySelection()
        self._series_cache: dict[str, list[object]] = {}
        self._series_loading: set[str] = set()
        self._pending_action: str | None = None
        self._session_id: str | None = None
        self._close_pending = True
        self._save_to_disk_path = ""
        self._completed_disk_download_path: object = "old"
        self._study_states: dict[str, tuple[str, str]] = {"old": ("x", "y")}
        self._worker: object | None = None
        self._cache = MagicMock()
        self._cache.create_session.return_value = "sess-42"
        self._background_btn = MagicMock()
        self._load_btn = MagicMock()
        self._save_disk_btn = MagicMock()
        self._cancel_btn = MagicMock()
        self._find_btn = MagicMock()
        self._studies_list = MagicMock()
        self._series_list = MagicMock()
        self._progress = MagicMock()
        self._force_close_timer = MagicMock()
        self.checked_series: dict[str, list[str]] = {}
        self.prefetched: list[str] = []
        self.events: list[str] = []
        self._visible = True

    def _is_alive(self) -> bool:
        return self._alive

    def _hidden_study_uids(self) -> set[str]:
        return set()

    def _prefetch_series(self, uid: str, *, force: bool = False) -> None:
        if force:
            self.prefetched.append(uid)

    def _set_status(self, text: str) -> None:
        self.events.append(f"status:{text}")

    def _set_study_state(self, uid: str, _text: str, kind: str) -> None:
        self.events.append(f"state:{uid}:{kind}")

    def _ensure_selection_ready(self, action: str) -> bool:
        return ensure_selection_ready(self, action)

    def _collect_all_checked_series(self) -> dict[str, list[str]]:
        return self.checked_series

    def _make_download_worker(self, uid: str, series: list[str]) -> MagicMock:
        worker = MagicMock()
        worker.uid = uid
        worker.series = series
        return worker

    def _on_load(self) -> None:
        self.events.append("on_load")

    def _on_save_to_disk(self) -> None:
        self.events.append("on_save_to_disk")

    def _start_next_download(self) -> None:
        self.events.append("start_next")

    def _start_next_download_to_disk(self) -> None:
        self.events.append("start_next_disk")

    def _on_progress(self, *_a: object) -> None:
        pass

    def _on_status(self, *_a: object) -> None:
        pass

    def _on_single_study_done(self, *_a: object) -> None:
        pass

    def _on_single_study_done_to_disk(self, *_a: object) -> None:
        pass

    def _on_single_study_failed(self, *_a: object, **_kw: object) -> None:
        pass

    def _on_partial_instance_failure(self, *_a: object) -> None:
        pass

    def _on_cancelled(self, *_a: object) -> None:
        pass

    def _on_series_done(self, *_a: object) -> None:
        pass

    def _on_studies_ready(self, *_a: object) -> None:
        pass

    def _on_done(self, session_id: str, study_uid: str) -> None:
        self.events.append(f"done:{session_id}:{study_uid}")

    def _on_disk_download_done(self, *, partial: bool = False) -> None:
        self.events.append(f"disk_done:{partial}")

    def hide(self) -> None:
        self._visible = False
        self.events.append("hide")

    def setWindowModality(self, modality: Qt.WindowModality) -> None:
        self.events.append(f"modality:{modality.name}")

    def isVisible(self) -> bool:
        return self._visible

    def show(self) -> None:
        self._visible = True
        self.events.append("show")

    def raise_(self) -> None:
        self.events.append("raise")

    def activateWindow(self) -> None:
        self.events.append("activate")


def test_ensure_selection_ready_prefetches_missing_and_resumes() -> None:
    host = _FakeQueueHost()
    host._selection.select_study("s1", [])

    assert ensure_selection_ready(host, "disk") is False
    assert host.prefetched == ["s1"]
    assert host._pending_action == "disk"

    host._series_cache["s1"] = []
    maybe_run_pending_action(host)
    assert host.events[-1] == "on_save_to_disk"


def test_continue_in_background_hides_before_dropping_modality_and_resurfaces(
    monkeypatch,
) -> None:
    import echo_personal_tool.presentation.ui_animations as anim_mod

    monkeypatch.setattr(anim_mod, "set_button_loading", lambda *_a: None)
    host = _FakeQueueHost()
    host.download_batch.start({"s1": ["ser1"]})

    continue_in_background(host)

    assert host.events == ["hide", "modality:NonModal"]
    reset_after_download(host)
    assert "show" in host.events and "raise" in host.events


def test_on_load_and_on_save_to_disk_start_batches_and_dispatch_workers(
    monkeypatch,
) -> None:
    import echo_personal_tool.presentation.styled_dialogs as dlg_mod
    import echo_personal_tool.presentation.ui_animations as anim_mod

    monkeypatch.setattr(anim_mod, "set_button_loading", lambda *_a: None)
    monkeypatch.setattr(dlg_mod, "styled_select_directory", lambda *_a: "/tmp/out")

    host = _FakeQueueHost()
    host._selection.select_study("s1", ["ser1"])
    host._series_cache["s1"] = ["ser1"]
    host.checked_series = {"s1": ["ser1"]}
    pool_cls = MagicMock()

    on_load(host)
    assert host._session_id == "sess-42"
    assert "start_next" in host.events
    start_next_download(host, thread_pool_cls=pool_cls)
    pool_cls.globalInstance.return_value.start.assert_called_once()

    host2 = _FakeQueueHost()
    host2._selection.select_study("s1", ["ser1"])
    host2._series_cache["s1"] = ["ser1"]
    host2.checked_series = {"s1": ["ser1"]}
    pool_cls2 = MagicMock()
    on_save_to_disk(host2)
    assert host2._save_to_disk_path == "/tmp/out"
    start_next_download_to_disk(host2, thread_pool_cls=pool_cls2)
    pool_cls2.globalInstance.return_value.start.assert_called_once()
