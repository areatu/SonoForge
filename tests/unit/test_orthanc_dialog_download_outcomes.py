"""Unit tests for OrthancStudyDialog download outcome handlers (seam 117).

``presentation.orthanc_dialog.download_outcomes`` handles per-instance
progress, per-series errors, study completion/failure advancing, partial
batch preservation, full completion, total failure and cancellation.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from echo_personal_tool.application.download_batch import (
    DownloadBatch,
    DownloadBatchAttribute,
)
from echo_personal_tool.presentation.orthanc_dialog.download_outcomes import (
    on_cancelled,
    on_done,
    on_failed,
    on_partial_done,
    on_partial_instance_failure,
    on_progress,
    on_series_done,
    on_single_study_done,
    on_single_study_done_to_disk,
    on_single_study_failed,
)

pytestmark = pytest.mark.gui


class _FakeOutcomeHost:
    _completed_downloads = DownloadBatchAttribute("completed")
    _total_studies = DownloadBatchAttribute("total")
    _downloaded_studies = DownloadBatchAttribute("downloaded_studies")

    def __init__(self) -> None:
        self._alive = True
        self.download_batch = DownloadBatch()
        self._session_id: str | None = "session-12345678"
        self._cache = MagicMock()
        self._progress = MagicMock()
        self._progress.maximum.return_value = 100
        self._cancel_btn = MagicMock()
        self._reject_timer = MagicMock()
        self.statuses: list[str] = []
        self.states: list[tuple[str, str, str]] = []
        self.next_calls: list[str] = []
        self.accepted = False
        self.shut_down = False

    def _is_alive(self) -> bool:
        return self._alive

    def _short_uid(self, uid: str) -> str:
        return uid[:8]

    def _clip(self, text: str, limit: int) -> str:
        return text[:limit]

    def _set_status(self, text: str) -> None:
        self.statuses.append(text)

    def _set_study_state(self, uid: str, text: str, kind: str) -> None:
        self.states.append((uid, text, kind))

    def _start_next_download(self) -> None:
        self.next_calls.append("memory")

    def _start_next_download_to_disk(self) -> None:
        self.next_calls.append("disk")

    def _reset_after_download(self) -> None:
        self.download_batch.finish()

    def _set_lists_enabled(self, _enabled: bool) -> None:
        pass

    def _update_load_button(self) -> None:
        pass

    def _shutdown(self) -> None:
        self.shut_down = True

    def accept(self) -> None:
        self.accepted = True


def test_progress_and_series_error_update_bar_and_status() -> None:
    host = _FakeOutcomeHost()
    host.download_batch.start([("s1", ["ser1"]), ("s2", ["ser2"])])

    on_progress(host, 3, 10, "1.2.840.999999")
    on_series_done(host, "1.2.840.999999", "failed")

    host._progress.setRange.assert_called_once_with(0, 10)
    host._progress.setValue.assert_called_once_with(3)
    assert host.download_batch.progress == 0.15  # for whoever mirrors a hidden dialog
    assert len(host.statuses) == 2


def test_single_study_done_and_failed_advance_memory_and_disk_queues() -> None:
    host = _FakeOutcomeHost()
    host.download_batch.start({"s1": ["ser1"], "s2": ["ser2"], "s3": ["ser3"]})

    on_single_study_done(host, "sess", "s1")
    on_single_study_done_to_disk(host, "sess", "s2")
    on_single_study_failed(host, "s3", "timeout", to_disk=True)

    assert host.download_batch.saved == 2
    assert host.download_batch.failed == 1
    assert host.next_calls == ["memory", "disk", "disk"]


def test_partial_done_and_done_preserve_session_and_warn_when_needed() -> None:
    host = _FakeOutcomeHost()
    host.download_batch.start({"s1": ["ser1"], "s2": ["ser2"]})
    host.download_batch.add_studies([MagicMock(study_uid="s1")])
    host.download_batch.record_completed()
    host.download_batch.record_failed()
    on_partial_instance_failure(host, "s1", "corrupt frame")
    box = MagicMock()

    on_partial_done(host, message_box_cls=box)

    assert host.accepted is True
    assert host.download_batch.result == ("session-12345678", "s1")
    box.warning.assert_called_once()

    host2 = _FakeOutcomeHost()
    host2.download_batch.start({"s1": ["ser1"]})
    box2 = MagicMock()
    on_done(host2, "session-12345678", "s1", message_box_cls=box2)
    assert host2.accepted is True
    box2.warning.assert_not_called()


def test_failed_and_cancelled_clear_session_and_schedule_reject() -> None:
    host = _FakeOutcomeHost()
    box = MagicMock()

    on_failed(host, "s1", "network down", message_box_cls=box)

    host._cache.clear_session.assert_called_once_with("session-12345678")
    assert host._session_id is None
    box.warning.assert_called_once()

    host2 = _FakeOutcomeHost()
    on_cancelled(host2, "session-12345678")
    assert host2.shut_down is True
    host2._reject_timer.start.assert_called_once_with(0)
