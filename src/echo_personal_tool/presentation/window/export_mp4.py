"""The gallery MP4 export request (extracted from MainWindow).

The export is permission-gated, asks for a frame range, saves to the
chosen MP4 destination, anonymizes the payload with the frame masker
resolved from the file's own header, copies true-MP4 clips without
re-encoding and otherwise starts an :class:`Mp4ExportWorker` whose
progress/finished/failed signals are queued onto the window.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QThreadPool

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.domain.models.user import Permission
from echo_personal_tool.presentation.anonymization_filter import frame_masker
from echo_personal_tool.presentation.coordinators.user_session_coordinator import (
    check_window_permission,
)


def on_export_mp4_requested(w: Any, instance: object) -> None:

    if not check_window_permission(w, Permission.EXPORT_DATA):
        return
    if not isinstance(instance, InstanceMetadata) or instance.path is None:
        return
    frame_range = w._ask_frame_range(instance)
    if frame_range is False:
        return
    # Also accept legacy range-only callers.
    anonymize = True
    if isinstance(frame_range, tuple) and len(frame_range) == 2 and isinstance(frame_range[1], bool):
        frame_range, anonymize = frame_range
    from echo_personal_tool.presentation.styled_dialogs import styled_save_file

    dest, _ = styled_save_file(
        w,
        tr("dialog.export_mp4.title"),
        "",
        "MP4 (*.mp4)",
    )
    if not dest:
        return
    # The mask resolves the profile from the exported file's own header, not
    # from whatever the viewer happens to show, so exporting a clip from the
    # gallery anonymizes it like the preview of that clip does.
    mask = frame_masker(instance.path, enabled=anonymize)
    if instance.media_format == "mp4" and mask is None and frame_range is None:
        import shutil as _shutil

        _shutil.copy2(str(instance.path), dest)
        w._show_status(tr("status.mp4_copied", dest=dest))
        return
    from echo_personal_tool.application.workers.mp4_export_worker import (
        Mp4ExportWorker,
    )

    w._show_status(tr("status.mp4_exporting"))
    worker = Mp4ExportWorker(
        source_path=Path(instance.path),
        dest_path=dest,
        media_format=instance.media_format,
        frame_time_ms=instance.frame_time_ms,
        mask=mask,
        frame_range=frame_range,
        parent=w,
    )
    worker.signals.progress.connect(w._on_mp4_export_progress, Qt.ConnectionType.QueuedConnection)

    worker.signals.finished.connect(w._on_mp4_export_finished, Qt.ConnectionType.QueuedConnection)

    worker.signals.failed.connect(w._on_mp4_export_failed, Qt.ConnectionType.QueuedConnection)

    QThreadPool.globalInstance().start(worker)
