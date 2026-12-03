"""Unit tests for the de-identified disk-export flow (seam 116).

``presentation.orthanc_dialog.disk_export`` orchestrates the export plan,
``DicomExportDialog`` confirmation, ``DicomDeidentifyWorker`` progress and
completion/error reporting for ``OrthancStudyDialog``.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from echo_personal_tool.application.download_batch import DownloadBatch
from echo_personal_tool.presentation.orthanc_dialog.disk_export import (
    fail_disk_export,
    on_disk_download_done,
    on_export_failed,
    on_export_finished,
    on_export_progress,
    start_export_worker,
)

pytestmark = pytest.mark.gui


class _FakeExportHost:
    def __init__(self, tmp_path: Path) -> None:
        self._alive = True
        self._worker: object | None = "busy"
        self._partial_export = False
        self._session_id: str | None = "sess-1"
        self.session_dir = tmp_path / "session"
        self.session_dir.mkdir(exist_ok=True)
        self.target_dir = tmp_path / "target"
        self.target_dir.mkdir(exist_ok=True)
        self._save_to_disk_path = str(self.target_dir)
        self._completed_disk_download_path: Path | None = None
        self._cache = MagicMock()
        self._cache.session_path.return_value = self.session_dir
        self._progress = MagicMock()
        self._progress.maximum.return_value = 10
        self._cancel_btn = MagicMock()
        self.download_batch = DownloadBatch()
        self.statuses: list[str] = []
        self.failed_errors: list[str] = []
        self.accepted = False
        self.lists_enabled: list[bool] = []
        self.plan: list[tuple[Path, Path]] = []
        self.started_worker: tuple[list[tuple[Path, Path]], object] | None = None

    def _is_alive(self) -> bool:
        return self._alive

    def _session_export_plan(
        self,
        _session_dir: Path,
        _target_dir: Path,
    ) -> list[tuple[Path, Path]]:
        return self.plan

    def _fail_disk_export(self, error: str) -> None:
        self.failed_errors.append(error)

    def _on_failed(self, uid: str, message: str) -> None:
        self.failed_errors.append(f"{uid}:{message}")

    def _reset_after_download(self) -> None:
        self._worker = None

    def _set_lists_enabled(self, enabled: bool) -> None:
        self.lists_enabled.append(enabled)

    def _update_load_button(self) -> None:
        pass

    def _set_status(self, text: str) -> None:
        self.statuses.append(text)

    def _clip(self, text: str, limit: int) -> str:
        return text[:limit]

    def _text_detector_enabled(self) -> bool:
        return False

    def _log_deidentification_decision(
        self,
        _dialog: object,
        *,
        accepted: bool,
    ) -> None:
        pass

    def _start_export_worker(
        self,
        plan: list[tuple[Path, Path]],
        options: object,
    ) -> None:
        self.started_worker = (plan, options)

    def _on_export_progress(self, current: int, total: int) -> None:
        pass

    def _on_export_finished(self, summary: object) -> None:
        pass

    def _on_export_failed(self, error: str) -> None:
        self.failed_errors.append(error)

    def accept(self) -> None:
        self.accepted = True


def test_on_disk_download_done_fails_cleanly_when_plan_is_empty(tmp_path: Path) -> None:
    host = _FakeExportHost(tmp_path)

    on_disk_download_done(host)

    assert len(host.failed_errors) == 1
    assert host._worker is None


def test_on_disk_download_done_starts_export_when_dialog_accepted(
    tmp_path: Path,
    monkeypatch,
) -> None:
    from PySide6.QtWidgets import QDialog

    import echo_personal_tool.presentation.dicom_export_dialog as exp_mod
    import echo_personal_tool.presentation.ui_animations as anim_mod

    host = _FakeExportHost(tmp_path)
    src = host.session_dir / "a.dcm"
    src.write_bytes(b"")
    host.plan = [(src, host.target_dir / "a.dcm")]
    fake_dialog = MagicMock()
    fake_dialog.chosen_options.return_value = "opts"
    monkeypatch.setattr(exp_mod, "load_preview_frame", lambda _p: None)
    monkeypatch.setattr(exp_mod, "DicomExportDialog", lambda *a, **kw: fake_dialog)
    monkeypatch.setattr(anim_mod, "exec_animated", lambda _d: QDialog.DialogCode.Accepted)

    on_disk_download_done(host, partial=True)

    assert host._partial_export is True
    assert host.started_worker == (host.plan, "opts")


def test_start_export_worker_and_progress_update_bar(tmp_path: Path) -> None:
    host = _FakeExportHost(tmp_path)
    src = host.session_dir / "a.dcm"
    plan = [(src, host.target_dir / "a.dcm")]
    pool_cls = MagicMock()

    start_export_worker(host, plan, MagicMock(), thread_pool_cls=pool_cls)
    on_export_progress(host, 1, 1)

    pool_cls.globalInstance.return_value.start.assert_called_once()
    host._progress.setValue.assert_called_with(1)


def test_on_export_finished_reports_success_and_accepts(tmp_path: Path) -> None:
    host = _FakeExportHost(tmp_path)
    box = MagicMock()
    summary = SimpleNamespace(
        exported=3,
        failed=0,
        unverified=0,
        lines=("ok",),
        cancelled=False,
    )

    on_export_finished(host, summary, message_box_cls=box)

    assert host._completed_disk_download_path == host.target_dir
    assert host.accepted is True
    box.information.assert_called_once()


def test_on_export_failed_and_fail_disk_export_reset_ui(tmp_path: Path) -> None:
    host = _FakeExportHost(tmp_path)
    box = MagicMock()

    on_export_failed(host, "disk full")
    fail_disk_export(host, "disk full", message_box_cls=box)

    assert host.failed_errors == ["disk full"]
    assert host._session_id is None
    box.warning.assert_called_once()
