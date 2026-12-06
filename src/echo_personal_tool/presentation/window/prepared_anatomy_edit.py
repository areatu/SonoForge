"""Prepared teaching-anatomy creation and display styling."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QMessageBox as MessageBox

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.prepared_anatomy import AnnotationError, create_annotation


def create_prepared_anatomy(self: Any, *, QMessageBox: type[MessageBox]) -> None:
    if not self._confirm_prepared_discard():
        return
    state = self._controller.state_manager.snapshot
    instance = state.instance
    if (
        instance is None
        or not instance.path
        or self._viewer.frame_shape is None
        or self._displayed_frame_source != Path(instance.path).resolve()
        or self._displayed_frame_index != state.current_frame_index
    ):
        QMessageBox.warning(self, tr("teaching_anatomy.title"), tr("teaching_anatomy.error"))
        return
    controls = self._tool_panel.controls.prepared_anatomy
    try:
        source = Path(instance.path).resolve()
        annotation, identity = create_annotation(
            source,
            self._viewer.frame_shape,
            controls.view_combo.currentData(),
            "other",
        )
    except (AnnotationError, OSError, ValueError):
        QMessageBox.warning(self, tr("teaching_anatomy.title"), tr("teaching_anatomy.error"))
        return
    self._prepared_draw.cancel()
    self._prepared_source = source
    self._prepared_stat = identity
    self._prepared_display_index = state.current_frame_index
    self._prepared_anatomy.annotation = annotation
    controls.set_annotation(annotation)
    self._mark_prepared_dirty()
    self._update_prepared_anatomy_style()


def update_prepared_anatomy_style(self: Any) -> None:
    controls = self._tool_panel.controls.prepared_anatomy
    layer = self._prepared_anatomy
    layer.enabled = controls.show_checkbox.isChecked()
    layer.labels = controls.labels_checkbox.isChecked()
    layer.line_width = int(controls.width_combo.currentData())
    layer.fill_alpha = int(controls.fill_combo.currentData())
    layer.smoothing_level = int(controls.smoothing_slider.value())
    layer.visible = {key for key, (_row, check, _button) in controls.structure_rows.items() if check.isChecked()}
    layer.colors = dict(controls.colors)
    state = self._controller.state_manager.snapshot
    if (
        layer.annotation is not None
        and self._prepared_source_matches(state)
        and state.current_frame_index == self._prepared_display_index
    ):
        layer.render(state.current_frame_index, self._viewer.frame_shape)
    else:
        layer.clear()
    self._presenter.sync_prepared_anatomy(layer if layer.annotation is not None else None)
