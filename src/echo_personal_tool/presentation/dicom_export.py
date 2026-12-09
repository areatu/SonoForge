"""Coordinate a DICOM export without conflating its status with MP4 export."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QThreadPool
from PySide6.QtWidgets import QWidget

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.presentation.anonymization_filter import frame_masker

if TYPE_CHECKING:
    from echo_personal_tool.application.controller.burn_in import BurnInSource


def request_dicom_export(
    parent: QWidget,
    instance: object,
    ask_frame_range: Callable,
    show_status: Callable,
    on_failed: Callable,
    burn_layer: BurnInSource | None = None,
) -> None:
    """Export the clip (or a frame range of it) as a JPEG Baseline DICOM.

    ``burn_layer`` is the clip's :class:`BurnInSource`, supplied by the caller
    together with the user's burn-in choice in the asked answer.  It stays
    ``None`` when the window has no measurement layer to offer (the dialog then
    does not ask the question at all) — the export is a plain copy.
    """
    if not isinstance(instance, InstanceMetadata) or instance.path is None:
        return
    from echo_personal_tool.presentation.frame_range_export_dialog import parse_frame_export_answer

    choice = parse_frame_export_answer(ask_frame_range(instance, offer_burn_in=burn_layer is not None))
    if choice is None:
        return
    frame_range, anonymize = choice.frame_range, choice.anonymize
    if not choice.burn_in:
        burn_layer = None
    from echo_personal_tool.presentation.styled_dialogs import styled_save_file

    dest, _ = styled_save_file(
        parent,
        tr("dialog.export_dcm_range.title"),
        ("anonymous.dcm" if anonymize else instance.path.stem + ".dcm"),
        "DICOM (*.dcm)",
    )
    if not dest:
        return
    from echo_personal_tool.application.workers.dcm_export_worker import DcmRangeExportWorker

    show_status(tr("status.dcm_exporting"))
    mask = frame_masker(instance.path) if anonymize else None
    worker = DcmRangeExportWorker(
        source_path=instance.path,
        dest_path=Path(dest),
        frame_range=frame_range,
        anonymize=anonymize,
        mask=mask,
        burn_layer=burn_layer,
        parent=parent,
    )
    worker.signals.progress.connect(
        lambda current, total: show_status(tr("status.dcm_export_progress", current=current, total=total)),
        Qt.ConnectionType.QueuedConnection,
    )
    worker.signals.finished.connect(
        lambda path: show_status(tr("status.dcm_exported", path=path)), Qt.ConnectionType.QueuedConnection
    )
    worker.signals.failed.connect(on_failed, Qt.ConnectionType.QueuedConnection)
    QThreadPool.globalInstance().start(worker)
