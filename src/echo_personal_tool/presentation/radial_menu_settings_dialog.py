"""Settings dialog for the viewer's radial context menu («Ещё…»).

Allows configuring up to 7 measurement tools for each of the four radial modes:
``2D`` (echocardiography), ``M``, ``Doppler``, and ``US`` (2D outside
echocardiography).  Sector 8 stays reserved for «Ещё…».
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.application.localization import get_language, tr
from echo_personal_tool.domain import tool_settings as settings
from echo_personal_tool.domain.measurement_catalog import (
    CATALOG,
    CTX_2D,
    CTX_M,
    CTX_VESSEL,
    CTX_VESSEL_SPATIAL,
    DOPPLER_CONTEXTS,
    SECTIONS,
    ToolSpec,
)
from echo_personal_tool.domain.release_visibility import HIDDEN_TOOL_IDS
from echo_personal_tool.domain.tool_layout_v3 import Layout, decode_layout, default_layout
from echo_personal_tool.domain.tool_panel_view import (
    PANEL_CONTEXT_2D,
    PANEL_CONTEXT_DOPPLER,
    PANEL_CONTEXT_M,
    PANEL_CONTEXT_US,
    RADIAL_MODES,
    default_radial,
    query_variants,
)
from echo_personal_tool.presentation.dark_theme import get_theme_tokens

MAX_RADIAL_TOOLS = 7
_DIRECTION_ARROWS: tuple[str, ...] = ("↑", "↗", "→", "↘", "↓", "↙", "←")
_ORGAN_SECTIONS = frozenset({"general", "vessels", "precerebral", "abdomen", "kidney", "thyroid"})


def _mode_native(tool: ToolSpec, mode: str) -> bool:
    if mode == PANEL_CONTEXT_M:
        return CTX_M in tool.contexts
    if mode == PANEL_CONTEXT_DOPPLER:
        return bool(tool.contexts & (DOPPLER_CONTEXTS | {CTX_VESSEL}))
    if mode == PANEL_CONTEXT_US:
        return bool(tool.contexts & {CTX_2D, CTX_VESSEL_SPATIAL}) and tool.section in _ORGAN_SECTIONS
    return CTX_2D in tool.contexts


def _matches_query(tool: ToolSpec, variants: Sequence[str], language: str) -> bool:
    if not variants:
        return True
    label_cur = tool.label(language)
    label_en = tool.label("en")
    label_ru = tool.label("ru")
    section = SECTIONS.get(tool.section)
    sec_text = section.label(language).short if section is not None else ""
    haystacks = [
        tool.id.casefold(),
        label_cur.short.casefold(),
        label_cur.full.casefold(),
        label_ru.short.casefold(),
        label_en.short.casefold(),
        sec_text.casefold(),
        *(syn.casefold() for syn in tool.synonyms),
    ]
    joined = " ".join(haystacks).replace("ё", "е")
    return any(variant in joined for variant in variants)


class RadialMenuSettingsDialog(QDialog):
    """Modal editor for the 7 radial-menu sectors across ``2D``, ``M``, ``Doppler``, ``US``."""

    def __init__(
        self,
        layout_v3: Layout,
        *,
        initial_mode: str = PANEL_CONTEXT_2D,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("radialMenuSettingsDialog")
        self.setWindowTitle(tr("radial.settings.title"))
        self.setWindowFlag(Qt.WindowType.WindowContextHelpButtonHint, False)
        self.setModal(True)
        self.resize(700, 500)

        self._initial_layout = layout_v3
        self._result_layout: Layout | None = None
        self._language = get_language()
        normalized_mode = initial_mode.strip().lower()
        if normalized_mode == "vessels":
            normalized_mode = PANEL_CONTEXT_US
        self._active_mode: str = normalized_mode if normalized_mode in RADIAL_MODES else PANEL_CONTEXT_2D

        profile = layout_v3.profile()
        self._mode_tools: dict[str, list[str]] = {}
        for mode in RADIAL_MODES:
            configured = profile.radial.get(mode) if profile is not None and mode in profile.radial else None
            raw_ids = configured if configured is not None else default_radial(mode)
            self._mode_tools[mode] = [tid for tid in raw_ids if tid in CATALOG and tid not in HIDDEN_TOOL_IDS][
                :MAX_RADIAL_TOOLS
            ]

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        subtitle = QLabel(tr("radial.settings.subtitle"))
        subtitle.setObjectName("radialSettingsSubtitle")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        mode_row = QHBoxLayout()
        mode_row.setSpacing(6)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_buttons: dict[str, QPushButton] = {}
        for mode in RADIAL_MODES:
            btn = QPushButton(tr(f"radial.settings.mode.{mode}"))
            btn.setObjectName(f"radialModeTab_{mode}")
            btn.setCheckable(True)
            btn.setChecked(mode == self._active_mode)
            btn.clicked.connect(lambda _checked=False, m=mode: self.set_mode(m))
            self._mode_group.addButton(btn)
            self._mode_buttons[mode] = btn
            mode_row.addWidget(btn)
        mode_row.addStretch(1)
        root.addLayout(mode_row)

        columns = QHBoxLayout()
        columns.setSpacing(12)

        # Left column: searchable tool catalog
        left_col = QVBoxLayout()
        left_col.setSpacing(6)
        avail_label = QLabel(tr("radial.settings.available"))
        left_col.addWidget(avail_label)
        self._search_edit = QLineEdit()
        self._search_edit.setObjectName("radialSettingsSearch")
        self._search_edit.setPlaceholderText(tr("radial.settings.search_placeholder"))
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self._refresh_available_list)
        left_col.addWidget(self._search_edit)

        self._available_list = QListWidget()
        self._available_list.setObjectName("radialAvailableList")
        self._available_list.itemDoubleClicked.connect(lambda _item: self._on_add_clicked())
        left_col.addWidget(self._available_list, 1)

        self._add_btn = QPushButton(tr("radial.settings.add"))
        self._add_btn.setObjectName("radialAddToolButton")
        self._add_btn.clicked.connect(self._on_add_clicked)
        left_col.addWidget(self._add_btn)
        columns.addLayout(left_col, 5)

        # Right column: 7 ordered sectors of the active mode
        right_col = QVBoxLayout()
        right_col.setSpacing(6)
        self._selected_label = QLabel()
        right_col.addWidget(self._selected_label)

        self._selected_list = QListWidget()
        self._selected_list.setObjectName("radialSelectedList")
        self._selected_list.itemDoubleClicked.connect(lambda _item: self._on_remove_clicked())
        self._selected_list.currentRowChanged.connect(lambda _row: self._sync_action_buttons())
        right_col.addWidget(self._selected_list, 1)

        slot_actions = QHBoxLayout()
        slot_actions.setSpacing(6)
        self._up_btn = QPushButton(tr("radial.settings.move_up"))
        self._up_btn.clicked.connect(lambda: self._move_selected(-1))
        self._down_btn = QPushButton(tr("radial.settings.move_down"))
        self._down_btn.clicked.connect(lambda: self._move_selected(1))
        self._remove_btn = QPushButton(tr("radial.settings.remove"))
        self._remove_btn.clicked.connect(self._on_remove_clicked)
        self._reset_btn = QPushButton(tr("radial.settings.reset_mode"))
        self._reset_btn.clicked.connect(self._on_reset_mode)
        for btn in (self._up_btn, self._down_btn, self._remove_btn, self._reset_btn):
            slot_actions.addWidget(btn)
        right_col.addLayout(slot_actions)
        columns.addLayout(right_col, 5)

        root.addLayout(columns, 1)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self._cancel_btn = QPushButton(tr("radial.settings.cancel"))
        self._cancel_btn.clicked.connect(self.reject)
        self._save_btn = QPushButton(tr("radial.settings.save"))
        self._save_btn.setObjectName("radialSaveButton")
        self._save_btn.setDefault(True)
        self._save_btn.clicked.connect(self._on_save)
        footer.addWidget(self._cancel_btn)
        footer.addWidget(self._save_btn)
        root.addLayout(footer)

        self._apply_style()
        self._refresh_lists()

    @property
    def active_mode(self) -> str:
        return self._active_mode

    def mode_tools(self, mode: str) -> tuple[str, ...]:
        return tuple(self._mode_tools.get(mode, ()))

    def result_layout(self) -> Layout | None:
        return self._result_layout

    def set_mode(self, mode: str) -> None:
        if mode not in RADIAL_MODES:
            return
        self._active_mode = mode
        if mode in self._mode_buttons:
            self._mode_buttons[mode].setChecked(True)
        self._refresh_lists()

    def set_mode_tools(self, mode: str, tool_ids: Sequence[str]) -> None:
        if mode not in RADIAL_MODES:
            return
        deduped: list[str] = []
        for tid in tool_ids:
            if tid in CATALOG and tid not in HIDDEN_TOOL_IDS and tid not in deduped:
                deduped.append(tid)
            if len(deduped) >= MAX_RADIAL_TOOLS:
                break
        self._mode_tools[mode] = deduped
        if mode == self._active_mode:
            self._refresh_lists()

    def _apply_style(self) -> None:
        tokens = get_theme_tokens()
        self.setStyleSheet(
            f"""
QDialog#radialMenuSettingsDialog {{
    background: {tokens["surface.1"]};
    color: {tokens["text.1"]};
}}
QLabel#radialSettingsSubtitle {{
    color: {tokens["text.2"]};
}}
QPushButton[objectName^="radialModeTab_"] {{
    padding: 5px 12px;
    border-radius: 6px;
    border: 1px solid {tokens["line.1"]};
    background: {tokens["surface.2"]};
    color: {tokens["text.1"]};
}}
QPushButton[objectName^="radialModeTab_"]:checked {{
    background: {tokens["accent"]};
    color: {tokens["accent.on"]};
    border-color: {tokens["accent"]};
}}
QPushButton#radialSaveButton {{
    background: {tokens["accent"]};
    color: {tokens["accent.on"]};
    border: 1px solid {tokens["accent"]};
    padding: 5px 16px;
    border-radius: 6px;
}}
"""
        )

    def _refresh_lists(self) -> None:
        self._refresh_selected_list()
        self._refresh_available_list()

    def _refresh_selected_list(self) -> None:
        chosen = self._mode_tools[self._active_mode]
        prev_row = self._selected_list.currentRow()
        self._selected_list.clear()
        self._selected_label.setText(tr("radial.settings.selected", count=len(chosen)))
        for idx in range(MAX_RADIAL_TOOLS):
            arrow = _DIRECTION_ARROWS[idx]
            if idx < len(chosen):
                tid = chosen[idx]
                spec = CATALOG[tid]
                caption = spec.label(self._language).short
                item = QListWidgetItem(f"{idx + 1} {arrow}   {caption}")
                item.setData(Qt.ItemDataRole.UserRole, tid)
                item.setToolTip(spec.label(self._language).full)
            else:
                item = QListWidgetItem(f"{idx + 1} {arrow}   {tr('radial.settings.slot_empty')}")
                item.setData(Qt.ItemDataRole.UserRole, None)
            self._selected_list.addItem(item)
        if 0 <= prev_row < self._selected_list.count():
            self._selected_list.setCurrentRow(prev_row)
        self._sync_action_buttons()

    def _refresh_available_list(self) -> None:
        chosen_set = set(self._mode_tools[self._active_mode])
        variants = query_variants(self._search_edit.text())
        self._available_list.clear()
        tools = [
            spec
            for spec in CATALOG.values()
            if spec.id not in HIDDEN_TOOL_IDS
            and spec.id not in chosen_set
            and _matches_query(spec, variants, self._language)
        ]
        tools.sort(
            key=lambda spec: (
                0 if _mode_native(spec, self._active_mode) else 1,
                spec.label(self._language).short.casefold(),
            )
        )
        for spec in tools:
            section = SECTIONS.get(spec.section)
            sec_title = section.label(self._language).short if section is not None else ""
            short = spec.label(self._language).short
            display = f"{short}  ·  {sec_title}" if sec_title else short
            item = QListWidgetItem(display)
            item.setData(Qt.ItemDataRole.UserRole, spec.id)
            item.setToolTip(spec.label(self._language).full)
            self._available_list.addItem(item)
        if self._available_list.count() > 0:
            self._available_list.setCurrentRow(0)
        self._sync_action_buttons()

    def _sync_action_buttons(self) -> None:
        chosen = self._mode_tools[self._active_mode]
        row = self._selected_list.currentRow()
        has_valid_row = 0 <= row < len(chosen)
        can_add_or_replace = self._available_list.currentItem() is not None and (
            len(chosen) < MAX_RADIAL_TOOLS or has_valid_row
        )
        self._add_btn.setEnabled(can_add_or_replace)
        self._remove_btn.setEnabled(has_valid_row)
        self._up_btn.setEnabled(has_valid_row and row > 0)
        self._down_btn.setEnabled(has_valid_row and row < len(chosen) - 1)

    def _on_add_clicked(self) -> None:
        current = self._available_list.currentItem()
        if current is None:
            return
        tool_id = current.data(Qt.ItemDataRole.UserRole)
        if not isinstance(tool_id, str) or tool_id in self._mode_tools[self._active_mode]:
            return
        chosen = self._mode_tools[self._active_mode]
        sel_row = self._selected_list.currentRow()
        if len(chosen) < MAX_RADIAL_TOOLS:
            chosen.append(tool_id)
            self._refresh_lists()
            self._selected_list.setCurrentRow(len(chosen) - 1)
        elif 0 <= sel_row < len(chosen):
            chosen[sel_row] = tool_id
            self._refresh_lists()
            self._selected_list.setCurrentRow(sel_row)

    def _on_remove_clicked(self) -> None:
        chosen = self._mode_tools[self._active_mode]
        row = self._selected_list.currentRow()
        if 0 <= row < len(chosen):
            chosen.pop(row)
            self._refresh_lists()
            if chosen:
                self._selected_list.setCurrentRow(min(row, len(chosen) - 1))

    def _move_selected(self, delta: int) -> None:
        chosen = self._mode_tools[self._active_mode]
        row = self._selected_list.currentRow()
        target = row + delta
        if 0 <= row < len(chosen) and 0 <= target < len(chosen):
            chosen[row], chosen[target] = chosen[target], chosen[row]
            self._refresh_selected_list()
            self._selected_list.setCurrentRow(target)

    def _on_reset_mode(self) -> None:
        self._mode_tools[self._active_mode] = [
            tid for tid in default_radial(self._active_mode) if tid in CATALOG and tid not in HIDDEN_TOOL_IDS
        ][:MAX_RADIAL_TOOLS]
        self._refresh_lists()

    def _on_save(self) -> None:
        updated = settings.ensure_editable_profile(self._initial_layout)
        for mode in RADIAL_MODES:
            updated = settings.set_radial(updated, mode, self._mode_tools[mode])
        self._result_layout = updated
        self.accept()


def resolve_window_radial_context(window: Any) -> str:
    """Resolve the active radial-menu mode (``2d``, ``m``, ``doppler``, ``us``, or ``vessels``)."""
    from echo_personal_tool.domain.services.report_profiles import PROFILE_ULTRASOUND
    from echo_personal_tool.domain.study_profiles import study_profile

    tool_panel = window._tool_panel
    measure = getattr(tool_panel, "measure", None) if getattr(tool_panel, "is_v2", False) else None
    if measure is not None and measure.context() == "vessels":
        return "vessels"
    if window._mmode_active or (measure is not None and measure.effective_context() == "m"):
        return "m"
    if window._viewer.doppler.is_context() or (measure is not None and measure.effective_context() == "doppler"):
        return "doppler"
    active_tab = window._tabs.active
    tab_profile = getattr(active_tab, "report_profile_id", "") if active_tab is not None else ""
    if not study_profile(window._study_profile_id()).cardiac or tab_profile == PROFILE_ULTRASOUND:
        return "us"
    return "2d"


def window_layout_v3(window: Any) -> Layout:
    """Decode the window's stored version-3 tool layout (or default)."""
    raw = str(getattr(window._user_preferences, "tool_layout_v3_json", "") or "")
    decoded = decode_layout(raw)
    return decoded if decoded is not None else default_layout()


def apply_radial_layout_to_window(window: Any, layout: Layout) -> None:
    """Persist ``layout`` into the window's preferences and refresh its tool panel."""
    window._on_tool_layout_changed(settings.export_layout(layout))
    window._tool_panel.rebuild_menu_with_preferences(window._user_preferences)


def build_window_radial_controller(window: Any) -> Any:
    """Create a :class:`RadialMenuController` wired to ``window``."""
    from echo_personal_tool.presentation.radial_menu import RadialMenuController

    parent = window if isinstance(window, QWidget) else None
    return RadialMenuController(
        sectors=window._radial_sector_labels,
        on_tool=window._on_radial_tool,
        on_more=lambda: window._viewer._show_save_context_menu(None),
        on_configure=lambda: open_radial_menu_settings(window),
        parent=parent,
    )


def open_radial_menu_settings(window: Any) -> None:
    """Open the «Ещё…» radial-menu editor for ``window`` and apply saved changes."""
    parent = window if isinstance(window, QWidget) else None
    dialog = RadialMenuSettingsDialog(
        window_layout_v3(window),
        initial_mode=resolve_window_radial_context(window),
        parent=parent,
    )
    if dialog.exec() == QDialog.DialogCode.Accepted:
        updated = dialog.result_layout()
        if updated is not None:
            apply_radial_layout_to_window(window, updated)
            window._show_status(tr("radial.settings.saved_status"))
