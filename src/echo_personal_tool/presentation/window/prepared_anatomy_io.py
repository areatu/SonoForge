"""Saving a teaching-anatomy annotation (extracted from MainWindow).

The save handler guards on an annotation and a matching prepared
source, asks for a JSON destination (forcing the ``.json`` suffix,
refusing to overwrite the loaded source), confirms overwrites, writes
via :func:`save_annotation` and clears the dirty flag on success.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QFileDialog, QMessageBox

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.prepared_anatomy import AnnotationError, save_annotation


def save_prepared_anatomy(w: Any) -> None:
    annotation = w._prepared_anatomy.annotation
    if annotation is None or not w._prepared_source_matches(w._controller.state_manager.snapshot):
        return
    path, _ = QFileDialog.getSaveFileName(w, tr("teaching_anatomy.save"), "", "JSON (*.json)")
    if not path:
        return
    target = Path(path)
    if target.suffix.lower() != ".json":
        target = target.with_name(target.name + ".json")
    if target.resolve() == w._prepared_source:
        QMessageBox.warning(w, tr("teaching_anatomy.title"), tr("teaching_anatomy.error"))
        return
    if (
        target.exists()
        and QMessageBox.question(
            w,
            tr("teaching_anatomy.save"),
            tr("teaching_anatomy.overwrite"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        != QMessageBox.StandardButton.Yes
    ):
        return
    try:
        save_annotation(annotation, target)
    except AnnotationError:
        QMessageBox.warning(w, tr("teaching_anatomy.title"), tr("teaching_anatomy.save_error"))
        return
    w._prepared_dirty = False
    w._tool_panel.controls.prepared_anatomy.save_button.setText(tr("teaching_anatomy.save"))
    w._show_status(tr("teaching_anatomy.saved"))
