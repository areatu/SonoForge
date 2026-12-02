"""Teaching-anatomy annotation persistence (extracted from MainWindow).

The save handler guards on an annotation and a matching prepared
source, asks for a JSON destination (forcing the ``.json`` suffix,
refusing to overwrite the loaded source), confirms overwrites, writes
via :func:`save_annotation` and clears the dirty flag on success.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QFileDialog, QMessageBox

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.prepared_anatomy import (
    AnnotationError,
    bind_to_source,
    load_annotation,
    save_annotation,
)

logger = logging.getLogger(__name__)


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


def load_prepared_anatomy(w: Any) -> None:
    if not w._confirm_prepared_discard():
        return
    state = w._controller.state_manager.snapshot
    instance = state.instance
    if instance is None or not instance.path or w._viewer.frame_shape is None:
        QMessageBox.warning(w, tr("teaching_anatomy.title"), tr("teaching_anatomy.error"))
        return
    if (
        w._displayed_frame_source != Path(instance.path).resolve()
        or w._displayed_frame_index != state.current_frame_index
    ):
        QMessageBox.warning(w, tr("teaching_anatomy.title"), tr("teaching_anatomy.error"))
        return
    path, _ = QFileDialog.getOpenFileName(w, tr("teaching_anatomy.load"), "", "JSON (*.json)")
    if not path:
        return
    try:
        source = Path(instance.path).resolve()
        annotation = load_annotation(Path(path))
        identity = bind_to_source(annotation, source, w._viewer.frame_shape)
    except (AnnotationError, OSError, ValueError) as exc:
        logger.warning("Teaching annotation rejected: %s", type(exc).__name__)
        QMessageBox.warning(w, tr("teaching_anatomy.title"), tr("teaching_anatomy.error"))
        return
    w._prepared_draw.cancel()
    w._prepared_source = source
    w._prepared_stat = identity
    w._prepared_anatomy.annotation = annotation
    w._prepared_display_index = state.current_frame_index
    w._prepared_dirty = False
    w._tool_panel.controls.prepared_anatomy.save_button.setText(tr("teaching_anatomy.save"))
    w._tool_panel.controls.prepared_anatomy.set_annotation(annotation)
    w._update_prepared_anatomy_style()
    w._show_status(tr("teaching_anatomy.loaded"))
