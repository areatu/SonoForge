"""Diagnostic ZIP export; the shell supplies its QMessageBox patch point."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, cast

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication
from PySide6.QtWidgets import QMessageBox as MessageBox

from echo_personal_tool.application.diagnostics import log_boundary_failure, safe_error_category
from echo_personal_tool.application.localization import tr

logger = logging.getLogger(__name__)


def save_diagnostics(self: Any, *, QMessageBox: type[MessageBox]) -> None:
    from datetime import datetime

    from echo_personal_tool.application.diagnostics import create_diagnostic_bundle
    from echo_personal_tool.presentation.styled_dialogs import styled_save_file

    default_name = f"SonoForge-diagnostics-{datetime.now().astimezone():%Y%m%d-%H%M%S}.zip"
    destination, _ = styled_save_file(
        self,
        tr("diagnostics.save_dialog_title"),
        str(Path.home() / default_name),
        tr("diagnostics.file_filter"),
    )
    if not destination:
        return
    try:
        saved_path = create_diagnostic_bundle(
            Path(destination), app=cast("QGuiApplication | None", QApplication.instance())
        )
    except Exception as exc:  # report a failed support export to the user  # noqa: BLE001
        log_boundary_failure(logger, "diagnostics.bundle", exc, code="io", level=logging.WARNING)
        QMessageBox.warning(
            self,
            tr("diagnostics.save_dialog_title"),
            tr("diagnostics.error", error=safe_error_category(exc)),
        )
        return
    QMessageBox.information(
        self,
        tr("diagnostics.save_dialog_title"),
        tr("diagnostics.saved", path=str(saved_path)) + "\n\n" + tr("diagnostics.privacy"),
    )
