"""Feature methods for WindowPreparedAnatomy (extracted)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.prepared_anatomy import AnnotationError, Shape, replace_shape, update_shape_label
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.presentation.prepared_anatomy_draw import PreparedDrawTool
from echo_personal_tool.presentation.prepared_anatomy_layer import PreparedAnatomyLayer
from echo_personal_tool.presentation.viewer_widget import ViewerWidget
from echo_personal_tool.presentation.window.prepared_anatomy_edit import update_prepared_anatomy_style
from echo_personal_tool.presentation.window.prepared_anatomy_io import load_prepared_anatomy, save_prepared_anatomy
from echo_personal_tool.presentation.window.presenter_menu import build_presenter_menu


class WindowPreparedAnatomyMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _displayed_frame_index: Any
    _displayed_frame_source: Any
    _prepared_anatomy: Any
    _prepared_cleanup_done: Any
    _prepared_dirty: Any
    _prepared_display_index: Any
    _prepared_draw: Any
    _prepared_source: Any
    _prepared_stat: Any

    def _create_viewer_with_prepared_anatomy(self: Any) -> ViewerWidget:
        viewer = ViewerWidget()
        self._prepared_anatomy = PreparedAnatomyLayer(viewer)
        self._prepared_anatomy.on_label_edited = self._apply_prepared_label_edit
        self._prepared_draw = PreparedDrawTool(viewer, self._on_prepared_shape)
        viewer._view._prepared_draw_tool = self._prepared_draw
        self._prepared_dirty = False
        self._prepared_cleanup_done = False
        self._prepared_source: Path | None = None
        self._prepared_stat: tuple[int, int, int, int, int] | None = None
        self._prepared_display_index: int | None = None
        self._displayed_frame_source: Path | None = None
        self._displayed_frame_index: int | None = None
        return viewer

    def _apply_prepared_label_edit(self: Any, frame_index: int, structure: str, label: str | None) -> None:
        state = self._controller.state_manager.snapshot
        annotation = self._prepared_anatomy.annotation
        if annotation is None or not self._prepared_source_matches(state) or state.is_playing:
            return
        try:
            updated = update_shape_label(annotation, frame_index, structure, label)
        except AnnotationError:
            self._show_status(tr("teaching_anatomy.error"))
            return
        self._prepared_anatomy.annotation = updated
        self._tool_panel.controls.prepared_anatomy.set_annotation(updated)
        self._mark_prepared_dirty()
        self._update_prepared_anatomy_style()

    def _build_tool_panel_with_prepared_controls(self: Any) -> None:
        self._build_tool_panel()
        anatomy_controls = self._tool_panel.controls.prepared_anatomy
        anatomy_controls.load_requested.connect(lambda: load_prepared_anatomy(self))
        anatomy_controls.clear_requested.connect(self._request_clear_prepared_anatomy)
        anatomy_controls.changed.connect(self._update_prepared_anatomy_style)
        anatomy_controls.create_requested.connect(self._create_prepared_anatomy)
        anatomy_controls.draw_requested.connect(self._draw_prepared_anatomy)
        anatomy_controls.erase_requested.connect(self._erase_prepared_anatomy)
        anatomy_controls.save_requested.connect(lambda: save_prepared_anatomy(self))

    def _request_clear_prepared_anatomy(self: Any) -> None:
        if self._confirm_prepared_discard():
            self._clear_prepared_anatomy()

    def _draw_prepared_anatomy(self: Any) -> None:
        state = self._controller.state_manager.snapshot
        controls = self._tool_panel.controls.prepared_anatomy
        if (
            self._prepared_anatomy.annotation is None
            or not self._prepared_source_matches(state)
            or self._displayed_frame_index != state.current_frame_index
            or state.is_playing
        ):
            self._show_status(tr("teaching_anatomy.pause_first"))
            return
        # An unfinished measurement tool must not share a gesture with teaching.
        self._viewer.cancel_active_tool()
        self._prepared_draw.arm(controls.draw_structure.currentData())
        self._show_status(tr("teaching_anatomy.draw_hint"))

    def _on_prepared_shape(self: Any, shape: Shape) -> None:
        state = self._controller.state_manager.snapshot
        annotation = self._prepared_anatomy.annotation
        if (
            annotation is None
            or not self._prepared_source_matches(state)
            or state.current_frame_index != self._displayed_frame_index
            or state.is_playing
        ):
            return
        try:
            updated = replace_shape(annotation, state.current_frame_index, shape, shape.structure)
        except AnnotationError:
            self._show_status(tr("teaching_anatomy.error"))
            return
        self._prepared_anatomy.annotation = updated
        self._tool_panel.controls.prepared_anatomy.set_annotation(updated)
        self._mark_prepared_dirty()
        self._update_prepared_anatomy_style()

    def _erase_prepared_anatomy(self: Any) -> None:
        self._prepared_draw.cancel()
        state = self._controller.state_manager.snapshot
        annotation = self._prepared_anatomy.annotation
        if (
            annotation is None
            or not self._prepared_source_matches(state)
            or state.current_frame_index != self._displayed_frame_index
            or state.is_playing
        ):
            return
        structure = self._tool_panel.controls.prepared_anatomy.draw_structure.currentData()
        self._prepared_anatomy.annotation = replace_shape(annotation, state.current_frame_index, None, structure)
        self._tool_panel.controls.prepared_anatomy.set_annotation(self._prepared_anatomy.annotation)
        self._mark_prepared_dirty()
        self._update_prepared_anatomy_style()

    def _mark_prepared_dirty(self: Any) -> None:
        self._prepared_dirty = True
        self._tool_panel.controls.prepared_anatomy.save_button.setText(tr("teaching_anatomy.save_dirty"))

    def _clear_prepared_anatomy(self: Any) -> None:
        self._prepared_draw.cancel()
        if self._prepared_dirty:
            self._show_status(tr("teaching_anatomy.discarded"))
        self._prepared_dirty = False
        self._tool_panel.controls.prepared_anatomy.save_button.setText(tr("teaching_anatomy.save"))
        self._prepared_anatomy.clear()
        self._prepared_anatomy.annotation = None
        self._prepared_source = None
        self._prepared_stat = None
        self._prepared_display_index = None
        self._tool_panel.controls.prepared_anatomy.set_annotation(None)
        self._presenter.sync_prepared_anatomy(None)

    def _prepared_source_matches(self: Any, state: ViewerState) -> bool:
        if self._prepared_source is None or state.instance is None or not state.instance.path:
            return False
        try:
            path = Path(state.instance.path).resolve()
            stat = path.stat() if path == self._prepared_source else None
        except OSError:
            return False
        return (
            stat is not None
            and (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns) == self._prepared_stat
        )

    def _update_prepared_anatomy_style(self: Any) -> None:
        return update_prepared_anatomy_style(self)

    def _presenter_active_changed(self: Any, active: bool) -> None:
        """Sync the system-bar button with the mirror state."""
        self._system_bar.set_presenter_active(active)
        if active:
            self._presenter.sync_prepared_anatomy(self._prepared_anatomy)
        self._install_presenter_menu()

    def _install_presenter_menu(self: Any) -> None:
        """(Re)build the Presenter options menu, updating it in place."""
        if self._system_bar._btn_presenter is None:
            return  # full profile — no Presenter UI
        self._system_bar._btn_presenter.setMenu(build_presenter_menu(self))
