"""Feature methods for WindowLayout (extracted)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, cast

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QDialog, QMenu, QSplitter, QWidget

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models import InstanceMetadata
from echo_personal_tool.presentation.command_catalog import command_label, commands_for_profile, resolve_command
from echo_personal_tool.presentation.command_palette import CommandPalette
from echo_personal_tool.presentation.focus_widgets import FocusHeader, FocusLayer
from echo_personal_tool.presentation.layout.presets import (
    PRESETS,
    SLOT_GALLERY,
    SLOT_RAIL,
    SLOT_TOOL_PANEL,
    SLOT_TOOL_ROW,
    TOOL_BUTTONS_PANEL,
    LayoutConfigV2,
    SlotPlan,
    gallery_mode_for_plan,
    resolve_buttons,
    resolve_document,
    slot_plan,
)
from echo_personal_tool.presentation.multiview_controller import MultiViewController
from echo_personal_tool.presentation.multiview_pane import MultiViewPaneWidget
from echo_personal_tool.presentation.multiview_transport import MultiViewTransportBar
from echo_personal_tool.presentation.tool_buttons.rail import ToolButtonRail
from echo_personal_tool.presentation.tool_buttons.row import ToolButtonRow
from echo_personal_tool.presentation.viewer_column import ViewerColumn
from echo_personal_tool.presentation.viewer_widget import ViewerWidget
from echo_personal_tool.presentation.window.app_menu import build_app_menu, sync_layout_menu_selection
from echo_personal_tool.presentation.window.command_handlers import command_handlers
from echo_personal_tool.presentation.window.layout_visibility import apply_layout_visibility
from echo_personal_tool.presentation.window.rebuild_layout import rebuild_layout
from echo_personal_tool.presentation.window.reference_window import open_reference_window


class WindowLayoutMixin:
    """Grouped facade methods; state remains owned by the widget."""

    _bottom_container: Any
    _focus_header: Any
    _focus_layer: Any
    _layout_document: Any
    _multiview_mode: Any
    _rail_panels_pinned: Any
    _tool_rail: Any
    _tool_row: Any
    _viewer2: Any
    _viewer_column: Any

    def _load_layout_document(self: Any) -> LayoutConfigV2:
        """Version-2 document; the version-1 key is migrated when no version-2 exists.

        A fresh install (both keys empty) gets the defaults: the classic preset
        with the wide tool panel on the right and the gallery on the left.
        """
        return resolve_document(
            self._user_preferences.layout_state_v2_json,
            self._user_preferences.layout_state_json,
        )

    def reset_layout_to_default(self: Any) -> None:
        self._layout_document = LayoutConfigV2()
        self._multiview_mode = False
        self._system_bar.set_multiview_checked(False)
        self._rebuild_layout()
        self._tab_coordinator.finish_comparison_browsing()

    def _show_layout_menu(self: Any) -> None:
        """The «Компоновка» command: the same menu as the logo menu, opened at the logo."""
        anchor = self._title_bar.app_button
        menu = self._build_layout_menu(anchor)
        menu.exec(anchor.mapToGlobal(QPoint(0, anchor.height())))

    def _open_layout_settings(self: Any) -> None:
        """«Настроить…»: the settings dialog opens on the layout section (tab 0)."""
        self._show_user_preferences()

    def _build_app_menu(self: Any) -> QMenu:
        """Composition hook used by the user-session coordinator (avoids an import cycle)."""
        return build_app_menu(self)

    def _sync_command_choices(self: Any) -> None:
        """Feed the completion model with the localized commands of this build."""
        labels = [command_label(command, with_shortcut=False) for command in commands_for_profile(self._profile_name)]
        self._title_bar.set_command_choices(labels)

    def _open_command_palette(self: Any) -> None:
        """Open the searchable TP-6 command palette (Ctrl+K / ⌘K)."""
        palette = CommandPalette(self._profile_name, self)
        if palette.exec() == QDialog.DialogCode.Accepted and palette.selected_command is not None:
            command = palette.selected_command
            self._run_command(command.action)
            self._show_status(tr("title_bar.command_done", label=command_label(command)))

    def _open_calculators(self: Any) -> None:
        """Open the existing calculator tab from the command palette."""
        if not self._profile_capabilities.calculators:
            self._show_status(tr("tool_panel.calculators_unavailable"))
            return
        if self._tool_rail is not None and self._layout_document.rail:
            self._rail_panels_pinned = True
            self._attach_pinned_tool_panel()
        self._tool_panel.show_calculators_tab()
        self._tool_panel.show()

    def _on_command_text_changed(self: Any, _text: str) -> None:
        """The legacy inline field remains available for direct command entry."""
        return None

    def _on_command_submitted(self: Any, query: str) -> None:
        """Enter in the command field: run the first match of the catalogue."""
        command = resolve_command(query, profile=self._profile_name)
        if command is None:
            if query.strip():
                self._show_status(tr("title_bar.command_empty", query=query.strip()))
            self._title_bar.focus_command_field()
            return
        self._run_command(command.action)
        label = command_label(command)
        self._show_status(tr("title_bar.command_done", label=label))
        self._title_bar.set_command_text("")

    def _command_handlers(self: Any) -> dict[str, object]:
        return command_handlers(self)

    def _run_command(self: Any, action: str) -> None:
        """Dispatch a command-catalogue action to the handler it names."""
        from echo_personal_tool.presentation.command_catalog import (
            PROTOCOL_ACTION_PREFIX,
            REFERENCE_PARAM_PREFIX,
        )

        if action.startswith(REFERENCE_PARAM_PREFIX):
            # «Справочник: КДР» of the palette opens S1 on the row (UI-5 PR-2).
            open_reference_window(self, action[len(REFERENCE_PARAM_PREFIX) :])
            return
        if action.startswith(PROTOCOL_ACTION_PREFIX):
            # «Протоколы» of the palette start the runner (TP-6, same as the card).
            self.protocol.select(action[len(PROTOCOL_ACTION_PREFIX) :])
            return
        handler = self._command_handlers().get(action)
        if callable(handler):
            handler()

    def _on_layout_preset_selected(self: Any, preset: str) -> None:
        """A preset radio of the layout menu: rebuild without a restart (G-2)."""
        if preset not in PRESETS or preset == self._layout_document.preset:
            return
        self._layout_document = replace(self._layout_document, preset=preset)
        self._rebuild_layout()
        sync_layout_menu_selection(self)

    def _on_layout_tool_buttons_selected(self: Any, mode: str) -> None:
        """A tool-buttons radio of the layout menu: ``row``/``panel`` wait for PR-3."""
        if mode == self._layout_document.tool_buttons:
            return
        try:
            document = replace(self._layout_document, tool_buttons=mode)
        except ValueError:
            return
        self._layout_document = document
        self._rebuild_layout()
        sync_layout_menu_selection(self)

    def _on_multiview_button(self: Any) -> None:
        """«Сравнить»: toggle the Multiview session mode (spec §4.1)."""
        self._set_multiview_mode(not self._multiview_mode)
        if not self._multiview_mode:
            self._show_status(tr("multiview.status.exited"))

    @property
    def _multiview(self: Any) -> MultiViewController:
        return cast(MultiViewController, self._comparison.session)

    @property
    def _pane_left(self: Any) -> MultiViewPaneWidget | None:
        return cast(MultiViewPaneWidget | None, self._comparison.pane_left)

    @property
    def _pane_right(self: Any) -> MultiViewPaneWidget | None:
        return cast(MultiViewPaneWidget | None, self._comparison.pane_right)

    @property
    def _multiview_transport(self: Any) -> MultiViewTransportBar | None:
        return cast(MultiViewTransportBar | None, self._comparison.transport)

    @property
    def _active_viewer(self: Any) -> ViewerWidget | None:
        return cast(ViewerWidget | None, self._comparison.active_viewer)

    @_active_viewer.setter
    def _active_viewer(self: Any, value: ViewerWidget | None) -> None:
        self._comparison.active_viewer = value

    def _set_multiview_mode(self: Any, enabled: bool) -> None:
        """Flip the session flag, rebuild and keep the «Сравнить» button in sync."""
        self._multiview_mode = enabled
        self._rebuild_layout()
        self._system_bar.set_multiview_checked(enabled)
        if not enabled:
            self._tab_coordinator.finish_comparison_browsing()

    def _enable_multiview_mode(self: Any) -> None:
        """Enter Multiview from a gesture (Ctrl+click, «Открыть справа»)."""
        self._set_multiview_mode(True)

    def _multiview_enabled(self: Any) -> bool:
        return cast(bool, self._comparison.enabled())

    def _ensure_multiview_transport(self: Any) -> None:
        self._comparison.ensure_transport()

    def _teardown_multiview(self: Any) -> None:
        self._comparison.teardown()

    def _ensure_multiview_panes(self: Any) -> None:
        self._comparison.ensure_panes()

    def _multiview_pane_badge_texts(self: Any) -> tuple[str, str]:
        """Current pane badges for the Presenter mirror (Э10 §6.3)."""
        return cast(tuple[str, str], self._comparison.pane_badge_texts())

    def _forward_pane_badges(self: Any, left: str, right: str) -> None:
        """Mirror the Multiview pane badges onto the Presenter window (Э10 §6.3)."""
        self._presenter.forward_pane_badges(left, right)

    def _multiview_tool_blocked(self: Any, tool_name: str) -> bool:
        return cast(bool, self._comparison.tool_blocked(tool_name))

    def _multiview_route_gallery_click(self: Any, selected: InstanceMetadata) -> bool:
        return cast(bool, self._comparison.route_gallery_click(selected))

    def _release_content_layout(self: Any) -> None:
        """Remove widgets from the horizontal content row without destroying them."""
        while self._content_layout.count():
            item = self._content_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(self._content_widget)

    def _teardown_bottom_gallery(self: Any) -> None:
        """Reparent gallery before deleting the bottom strip (avoids destroying gallery)."""
        if self._bottom_container is None:
            return
        bottom_layout = self._bottom_container.layout()
        if bottom_layout is not None:
            while bottom_layout.count():
                item = bottom_layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    widget.setParent(self._content_widget)
        self._root_layout.removeWidget(self._bottom_container)
        self._bottom_container.deleteLater()
        self._bottom_container = None

    def _clear_splitter(self: Any, splitter: QSplitter) -> None:
        while splitter.count():
            child = splitter.widget(0)
            if child is not None:
                child.setParent(self._content_widget)

    def _apply_layout_visibility(
        self: Any,
        document: LayoutConfigV2,
        *,
        multiview: bool,
        plan: SlotPlan,
        use_splitter: bool,
        left: QWidget | None,
        right: QWidget | None,
    ) -> None:
        apply_layout_visibility(
            self, document, multiview=multiview, plan=plan, use_splitter=use_splitter, left=left, right=right
        )

    def _slot_widget(self: Any, slot: str | None) -> QWidget | None:
        """The widget that fills a side slot of the table (the rail is ensured before)."""
        if slot == SLOT_GALLERY:
            return cast(QWidget | None, self._gallery)
        if slot == SLOT_TOOL_PANEL:
            return cast(QWidget | None, self._tool_panel)
        if slot == SLOT_RAIL:
            return cast(QWidget | None, self._tool_rail)
        return None

    def _panel_tool_buttons(self: Any, document: LayoutConfigV2, multiview: bool) -> bool:
        """True when the tool row belongs inside the right panel (layout «panel»).

        Multiview keeps its stage-1 refusal of the tool row (spec §10.2), and
        the focus view shows no study panels at all (§4.8): the row is never
        mounted there — leaving focus reassembles the layout and mounts it.
        """
        return resolve_buttons(document) == TOOL_BUTTONS_PANEL and not multiview and not self._focus_layout_active

    def _sync_gallery_mode(self: Any, plan: SlotPlan | None = None) -> None:
        """Apply the responsive filmstrip policy for the current slot plan."""
        gallery = getattr(self, "_gallery", None)
        document = getattr(self, "_layout_document", None)
        if gallery is None or document is None:
            return
        if plan is None:
            plan = slot_plan(document, multiview=bool(getattr(self, "_multiview_mode", False)))
        dpr = max(0.001, float(self.devicePixelRatioF()))
        physical_width = float(self.width()) * dpr
        horizontal, compact_side_panel = gallery_mode_for_plan(
            plan,
            physical_window_width=physical_width,
        )
        if gallery._horizontal_mode != horizontal or gallery._compact_horizontal_mode != compact_side_panel:
            gallery.set_horizontal_mode(horizontal, compact_side_panel=compact_side_panel)

    def _rebuild_layout(self: Any) -> None:
        rebuild_layout(self)

    def _balance_multiview_splitter(self: Any) -> None:
        if not self._multiview_enabled() or self._content_splitter.count() != 2:
            return
        self._content_layout.activate()
        width = self._content_splitter.contentsRect().width()
        if width <= 0:
            return
        self._content_splitter.setSizes([width, width])

    def _ensure_viewer2(self: Any) -> None:
        """Create the right pane of the Multiview layout (idempotent)."""
        if self._viewer2 is not None:
            try:
                _ = self._viewer2.width()
                return
            except RuntimeError:
                self._viewer2 = None
        viewer = ViewerWidget(loop_controls=False)
        viewer.set_scroll_debounce_ms(self._controller.playback_config.scroll_debounce_ms)
        viewer.installEventFilter(self)
        viewer._graphics.installEventFilter(self)
        viewer._view.installEventFilter(self)
        # Stage 1 of Multiview is view-only: annotations stay pane-local and are
        # never forwarded to the main controller (spec 10.2).
        self._viewer2 = viewer
        self._comparison.attach_right_viewer(viewer)

    def _detach_viewer2(self: Any) -> None:
        if self._viewer2 is None:
            return
        try:
            self._viewer2.hide()
        except RuntimeError:
            self._viewer2 = None

    def _ensure_viewer_column(self: Any) -> ViewerColumn:
        """The column that carries the row, the image and the bars below it.

        §4.1 measures it 42 + image + 58 + 66 pixels; UI-3 and UI-4 add the step
        bar and the cine loop through the same two setters, so the assembly of the
        window does not change again.
        """
        if self._viewer_column is None:
            self._viewer_column = ViewerColumn(self._content_widget)
        return cast(ViewerColumn, self._viewer_column)

    def _ensure_tool_row(self: Any) -> ToolButtonRow:
        """The 42 px strip above the image (created once, then reused)."""
        if self._tool_row is None:
            self._tool_row = ToolButtonRow(self._content_widget)
            self._tool_row.action_requested.connect(self._on_tool_button_requested)
        self._tool_row.set_labels_mode(self._layout_document.tool_labels)
        self._tool_row.set_compact_allowed(self._layout_document.compact_row)
        return cast(ToolButtonRow, self._tool_row)

    def _ensure_tool_rail(self: Any) -> ToolButtonRail:
        """The 70 px rail beside the image: the same tools, taller (§4.1)."""
        if self._tool_rail is None:
            self._tool_rail = ToolButtonRail(self._content_widget)
            self._tool_rail.action_requested.connect(self._on_tool_button_requested)
            self._tool_rail.side_panels_toggled.connect(self._on_rail_panels_toggled)
        self._tool_rail.set_labels_mode(self._layout_document.tool_labels)
        return cast(ToolButtonRail, self._tool_rail)

    def _column_top_widget(self: Any, plan: SlotPlan) -> QWidget | None:
        """The head of the snapshot column: the tool row, or the focus strip.

        §4.8 puts a thin strip above the image instead of the 42 px tool row.
        Both live in the same column slot, so a preset switch and the focus
        toggle use one path; outside focus the row is exactly what the plan
        asked for.
        """
        if plan.top == SLOT_TOOL_ROW:
            return cast(QWidget | None, self._ensure_tool_row())
        if self._focus_layout_active and not self._multiview_mode:
            return cast(QWidget | None, self._ensure_focus_header())
        return None

    def _ensure_focus_header(self: Any) -> FocusHeader:
        """The strip over the snapshot (created on the first focus entry)."""
        if self._focus_header is None:
            self._focus_header = FocusHeader(self._content_widget)
            self._focus_header.exit_requested.connect(self.toggle_focus_mode)
            self._focus_header.update_geometry()
        return cast(FocusHeader, self._focus_header)

    def _ensure_focus_layer(self: Any) -> FocusLayer:
        """The floating card and cine plate, parented to the viewer."""
        if self._focus_layer is None:
            layer = FocusLayer(self._viewer)
            layer.card.copy_requested.connect(self._copy_focus_measurements)
            layer.cine.play_pause_requested.connect(self._toggle_playback_shortcut)
            layer.cine.frame_selected.connect(self._on_focus_frame_selected)
            self._focus_layer = layer
        return cast(FocusLayer, self._focus_layer)
