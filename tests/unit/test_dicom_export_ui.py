"""The DICOM export coordinator reports DICOM, independently of MP4."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.presentation import dicom_export

pytestmark = pytest.mark.gui


class ExportSignals(QObject):
    progress = Signal(int, int)
    finished = Signal(str)
    failed = Signal(str)


def test_dicom_export_status_and_worker_connections(qtbot, tmp_path, monkeypatch):
    parent = QWidget()
    qtbot.addWidget(parent)
    instance = InstanceMetadata(
        sop_instance_uid="1",
        series_uid="2",
        modality="US",
        number_of_frames=2,
        pixel_spacing=None,
        frame_time_ms=33.3,
        series_description="",
        path=tmp_path / "in.dcm",
    )
    signals = ExportSignals()
    created = []

    def make_worker(**kwargs):
        worker = SimpleNamespace(signals=signals, arguments=kwargs)
        created.append(worker)
        return worker

    pool = Mock()
    monkeypatch.setattr(dicom_export, "QThreadPool", SimpleNamespace(globalInstance=lambda: pool))
    monkeypatch.setattr("echo_personal_tool.application.workers.dcm_export_worker.DcmRangeExportWorker", make_worker)
    monkeypatch.setattr(
        "echo_personal_tool.presentation.styled_dialogs.styled_save_file",
        lambda *_: (str(tmp_path / "out.dcm"), ""),
    )
    statuses = []
    failed = Mock()
    dicom_export.request_dicom_export(parent, instance, lambda *_a, **_k: (0, 1), statuses.append, failed)
    pool.start.assert_called_once_with(created[0])
    assert created[0].arguments["dest_path"] == Path(tmp_path / "out.dcm")
    signals.progress.emit(1, 2)
    signals.finished.emit("out.dcm")
    signals.failed.emit("export_failed")
    qtbot.waitUntil(lambda: len(statuses) == 3 and failed.called)
    assert all("DICOM" in message and "MP4" not in message for message in statuses)
    assert "out.dcm" in statuses[-1]
    failed.assert_called_once_with("export_failed")


def test_the_burn_in_choice_reaches_the_worker(qtbot, tmp_path, monkeypatch):
    """Choosing «впечатать» hands the clip's layer to the range worker."""
    parent = QWidget()
    qtbot.addWidget(parent)
    instance = _instance(tmp_path)
    signals = ExportSignals()

    def make_worker(**kwargs):
        return SimpleNamespace(signals=signals, arguments=kwargs)

    pool = Mock()
    monkeypatch.setattr(dicom_export, "QThreadPool", SimpleNamespace(globalInstance=lambda: pool))
    monkeypatch.setattr("echo_personal_tool.application.workers.dcm_export_worker.DcmRangeExportWorker", make_worker)
    monkeypatch.setattr(
        "echo_personal_tool.presentation.styled_dialogs.styled_save_file",
        lambda *_: (str(tmp_path / "out.dcm"), ""),
    )
    layer = object()
    asked: dict = {}

    def ask(instance, *, offer_burn_in=True):
        asked["offer_burn_in"] = offer_burn_in
        return ((0, 1), True, True)

    dicom_export.request_dicom_export(parent, instance, ask, lambda _: None, Mock(), layer)
    assert pool.start.called
    assert asked["offer_burn_in"] is True


def test_without_a_layer_the_switch_is_not_offered_and_nothing_is_burned(qtbot, tmp_path, monkeypatch):
    parent = QWidget()
    qtbot.addWidget(parent)
    instance = _instance(tmp_path)
    signals = ExportSignals()
    created = []

    def make_worker(**kwargs):
        worker = SimpleNamespace(signals=signals, arguments=kwargs)
        created.append(worker)
        return worker

    monkeypatch.setattr(dicom_export, "QThreadPool", SimpleNamespace(globalInstance=lambda: Mock()))
    monkeypatch.setattr("echo_personal_tool.application.workers.dcm_export_worker.DcmRangeExportWorker", make_worker)
    monkeypatch.setattr(
        "echo_personal_tool.presentation.styled_dialogs.styled_save_file",
        lambda *_: (str(tmp_path / "out.dcm"), ""),
    )
    asked: dict = {}

    def ask(instance, *, offer_burn_in=True):
        asked["offer_burn_in"] = offer_burn_in
        return ((0, 1), True, False)

    dicom_export.request_dicom_export(parent, instance, ask, lambda _: None, Mock(), None)
    assert asked["offer_burn_in"] is False
    assert created[0].arguments["burn_layer"] is None


def test_declining_the_burn_in_does_not_send_the_layer(qtbot, tmp_path, monkeypatch):
    """The switch exists but the user left it off: the worker gets no layer."""
    parent = QWidget()
    qtbot.addWidget(parent)
    instance = _instance(tmp_path)
    signals = ExportSignals()
    created = []

    def make_worker(**kwargs):
        worker = SimpleNamespace(signals=signals, arguments=kwargs)
        created.append(worker)
        return worker

    monkeypatch.setattr(dicom_export, "QThreadPool", SimpleNamespace(globalInstance=lambda: Mock()))
    monkeypatch.setattr("echo_personal_tool.application.workers.dcm_export_worker.DcmRangeExportWorker", make_worker)
    monkeypatch.setattr(
        "echo_personal_tool.presentation.styled_dialogs.styled_save_file",
        lambda *_: (str(tmp_path / "out.dcm"), ""),
    )

    def ask(instance, *, offer_burn_in=True):
        return ((0, 1), True, False)

    dicom_export.request_dicom_export(parent, instance, ask, lambda _: None, Mock(), object())
    assert created[0].arguments["burn_layer"] is None


def _instance(tmp_path) -> InstanceMetadata:
    return InstanceMetadata(
        sop_instance_uid="1",
        series_uid="2",
        modality="US",
        number_of_frames=2,
        pixel_spacing=None,
        frame_time_ms=33.3,
        series_description="",
        path=tmp_path / "in.dcm",
    )
