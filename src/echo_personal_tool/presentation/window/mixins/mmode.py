"""Feature methods for WindowMmode (extracted)."""

from __future__ import annotations

from typing import Any, cast

from PySide6.QtWidgets import QSplitter

from echo_personal_tool.presentation.mmode_widget import MModeWidget
from echo_personal_tool.presentation.window.mmode_surface import (
    finish_mmode_deactivation,
    prepare_mmode_splitter,
    sync_mmode_surface_visibility,
    toggle_mmode,
)


class WindowMmodeMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _mmode_active: Any
    _mmode_widget: Any

    def _toggle_mmode(self: Any) -> None:
        return toggle_mmode(self)

    def _on_mmode_deactivate_requested(self: Any) -> None:
        """The trace's «×» closes M-mode; it must never toggle it back on."""
        if self._mmode_active:
            self._toggle_mmode()
        elif self._mmode_vertical_splitter is not None:
            self._deactivate_mmode()

    def _ensure_mmode_widget(self: Any) -> MModeWidget:
        if self._mmode_widget is None:
            widget = MModeWidget()
            widget.deactivate_requested.connect(self._on_mmode_deactivate_requested)
            widget.teichholz_ed_complete.connect(self._on_teichholz_ed_complete)
            widget.teichholz_es_complete.connect(self._on_teichholz_es_complete)
            self._mmode_widget = widget
        return cast(MModeWidget, self._mmode_widget)

    def _prepare_mmode_splitter(self: Any) -> QSplitter:
        return prepare_mmode_splitter(self)

    def _sync_mmode_surface_visibility(self: Any) -> None:
        return sync_mmode_surface_visibility(self)

    def _activate_mmode(self: Any) -> None:
        self._mmode_active = True
        self._prepare_mmode_splitter()
        # Assemble through the layout document instead of guessing the current
        # parent: every preset keeps the same viewer + trace column.
        self._rebuild_layout()
        self._sync_tool_panel_context()

    def _deactivate_mmode(self: Any) -> None:
        self._mmode_active = False
        self._finish_mmode_deactivation()

    def _finish_mmode_deactivation(self: Any) -> None:
        return finish_mmode_deactivation(self)
