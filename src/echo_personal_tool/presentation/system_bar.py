"""The patient line under the window title bar (42 px, UI-1 PR-3).

Spec §4.1 («Строка пациента»): one 42 px row over every layout. The study /
patient label and the heart rate on the left; the study actions on the right —
«Открыть», «PACS ▾» (load / send), «Сравнить» (Multiview), «Презентация»
(Presenter, Lite build only) and «Справочник» (references, the former
«Нормативы») — and, at the far right, the work-mode switch
«Изображения | Отчёт» (UI-4 PR-1): the mode belongs to the tab, this row only
mirrors it and reports the clicks.

The window controls and the tabs live in the title bar
(:class:`~echo_personal_tool.presentation.window_chrome.title_bar.WindowTitleBar`),
the logo and the application menu (settings, layout, help, about, quit) live
there too. Caliper and the layout button left this row for the tool panel and the
logo menu; the calibration buttons are not placed in the row (they were not
visible before either: their entry points are the commands and shortcuts). The
row keeps «Сброс» until the «Ещё» menu of the tool buttons exists (UI-2 PR-3).

The drag and resize gestures come from
:class:`~echo_personal_tool.presentation.window_chrome.caption_drag.CaptionDragMixin`,
the same behaviour the title bar uses.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QResizeEvent
from PySide6.QtWidgets import (
    QBoxLayout,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
)

from echo_personal_tool.keyboard_shortcuts import append_shortcut_hint, shortcut_label
from echo_personal_tool.presentation.icon_loader import ACTION_ICON_EDGE as DEFAULT_ACTION_ICON_EDGE
from echo_personal_tool.presentation.icon_loader import ACTION_ICON_GAP as DEFAULT_ACTION_ICON_GAP
from echo_personal_tool.presentation.ui_animations import HoverButtonMixin
from echo_personal_tool.presentation.ui_metrics import line_height, text_width
from echo_personal_tool.presentation.window_chrome.caption_drag import CaptionDragMixin

if TYPE_CHECKING:
    from echo_personal_tool.application.profile_settings import ProfileCapabilities
    from echo_personal_tool.domain.models.calibration import CalibrationContext

#: Height of the patient line at 100 % (spec §4.1). It grows with the font.
PATIENT_LINE_HEIGHT_PX = 42

#: Logical edge of the glyph on a system-bar button.  Set explicitly: the default
#: icon size of a QPushButton comes from the style (16 px on Fusion, a different
#: value on the Windows style), which is why the same row looked spaced
#: differently on Windows and Linux.
ACTION_ICON_EDGE = DEFAULT_ACTION_ICON_EDGE
#: Gap between that glyph and its caption.  Qt draws a button icon a fixed 4 px
#: from the text and offers no stylesheet knob for it, so the icon box carries
#: the gap itself (see :func:`presentation.icon_loader.load_svg_icon`): the
#: caption sits 4 px of the style plus 4 px of the box away from the glyph, as in
#: the design, instead of the label starting on top of the pictogram.
ACTION_ICON_GAP = DEFAULT_ACTION_ICON_GAP
#: Vertical room kept around the controls of the row when the font is large.
_PATIENT_LINE_PADDING_PX = 16


def _load_icon(name: str) -> QIcon:
    """A bundled glyph tinted with ``text.1`` of the active theme.

    Rasterised through ``QSvgRenderer`` (:mod:`presentation.icon_loader`), not
    through ``QPixmap.loadFromData``: the latter needs Qt's ``qsvg`` image-format
    plugin, which a frozen Windows build does not always ship — the same buttons
    then render without glyphs on Windows and with them on Linux.
    """
    from echo_personal_tool.presentation.icon_loader import load_svg_icon

    return load_svg_icon(name, gap_ratio=ACTION_ICON_GAP / ACTION_ICON_EDGE)


class _ElidingStatusLabel(QLabel):
    """Single-line status text: elide when space is tight; full text in tooltip."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = ""
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(0)

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        return QSize(0, base.height())

    def set_full_text(self, text: str) -> None:
        self._full_text = text
        self._apply_elision()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._apply_elision()

    def _apply_elision(self) -> None:
        if not self._full_text:
            super().setText("")
            self.setToolTip("")
            return
        available = max(self.contentsRect().width(), 0)
        if available <= 0:
            super().setText("")
            self.setToolTip(self._full_text)
            return
        elided = self.fontMetrics().elidedText(
            self._full_text,
            Qt.TextElideMode.ElideRight,
            available,
        )
        super().setText(elided)
        if elided != self._full_text:
            self.setToolTip(self._full_text)
        else:
            self.setToolTip("")


class _CollapsibleHost(QWidget):
    """The mount point of the patient editors.

    It keeps its *size hint* — the line measures it to decide whether the
    editors fit — but it asks for no minimum width: a plain host reports the
    two 76 px fields, their captions and the BSA as its minimum, and the whole
    window then refuses to shrink below ~1210 px (a 1366 × 768 screen at 150 %
    scaling has 911 logical px).  The row squeezes this host to nothing instead,
    and :meth:`SystemBar._fit_patient_metrics` hides it there.
    """

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        return QSize(0, base.height())


class SystemBar(CaptionDragMixin, QWidget):
    """The patient line: study context on the left, study actions on the right.

    This row is *not* a window caption any more (2026-10-27 UI list, item 3).
    Its empty space and its file name sit under the tabs, and dragging there
    moved the whole window instead of letting the user work with the name.  The
    OS resize gesture at the very top edge still works; moving and double-click
    maximize belong to WindowTitleBar only.
    """

    CAPTION_MOVE_ENABLED = False

    open_folder_requested = Signal()
    load_from_server_requested = Signal()
    send_to_server_requested = Signal()
    reset_session_requested = Signal()
    calibration_requested = Signal()
    doppler_calibration_requested = Signal()
    references_requested = Signal()
    heart_rate_requested = Signal()
    #: Double-click on the empty part of the row maximizes the window (the
    #: gesture comes from CaptionDragMixin; the buttons live in the title bar).
    maximize_requested = Signal()
    multiview_toggle_requested = Signal()
    presenter_toggle_requested = Signal()
    #: The work-mode switch (UI-4 PR-1, UD-08): True — «Отчёт», False — «Изображения».
    report_mode_changed = Signal(bool)
    #: The 2D / Doppler viewing-mode switch (Этап 2 backlog): True — «Doppler», False — «2D».
    viewing_mode_changed = Signal(bool)
    #: The study-profile switch (item 11 of the 2026-11-06 list): the id of the
    #: chosen profile.  One button with a menu, not four buttons: the row is
    #: already full at 1366 px.
    study_profile_changed = Signal(str)
    patient_sex_changed = Signal(str)

    def __init__(
        self, parent: QWidget | None = None, *, profile_capabilities: ProfileCapabilities | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("systemBar")
        # Qt paints the stylesheet ground and the hairline of a plain QWidget
        # subclass only with this attribute: without it the patient line had no
        # bottom hairline and blended into the tool row (2026-10-27 list).
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        from echo_personal_tool.application.localization import tr
        from echo_personal_tool.application.profile_settings import get_profile_capabilities

        self._profile_capabilities = profile_capabilities or get_profile_capabilities()
        self._study_label = self._build_study_label()
        # The loaded study/file name; kept so a language reload re-renders it
        # instead of erasing it (2026-11-16 list, item 7).
        self._study_context_label: str | None = None

        self._status_label = _ElidingStatusLabel()

        # Persistent spatial-calibration indicator (#555, 6.2).
        self._calibration_label = self._make_calibration_label()
        self._calibration_context: CalibrationContext | None = None
        self._calibration_reason = ""
        self._calibration_visible = False

        self._progress_bar = QProgressBar()
        self._progress_bar.setMaximumWidth(text_width(self, "100 %", padding=48, minimum=120))
        self._progress_bar.setTextVisible(True)
        self._progress_bar.hide()

        btn_open = QPushButton(tr("system_bar.open_folder"))
        btn_open.setIcon(_load_icon("folder_open"))
        btn_open.setToolTip(append_shortcut_hint(tr("system_bar.open_folder"), "open_folder"))
        btn_open.clicked.connect(self.open_folder_requested.emit)
        self._btn_open = btn_open

        # «PACS ▾»: one button with the two server actions. The menu opens on
        # the button itself (InstantPopup), so the first click already shows both.
        self._btn_pacs = QToolButton()
        self._btn_pacs.setObjectName("pacsButton")
        self._btn_pacs.setIcon(_load_icon("activity_dicom"))
        self._btn_pacs.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._btn_pacs.setText(tr("system_bar.pacs"))
        self._btn_pacs.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._btn_pacs.setToolTip(tr("system_bar.pacs_tooltip"))
        self._pacs_menu = QMenu(self._btn_pacs)
        self._pacs_menu.setObjectName("pacsMenu")
        self._act_load_server = self._pacs_menu.addAction(
            _load_icon("cloud_download"), tr("system_bar.load_from_server")
        )
        self._act_load_server.triggered.connect(self.load_from_server_requested.emit)
        self._act_send_server = self._pacs_menu.addAction(_load_icon("activity_dicom"), tr("system_bar.send_to_server"))
        self._act_send_server.triggered.connect(self.send_to_server_requested.emit)
        self._btn_pacs.setMenu(self._pacs_menu)
        self._btn_pacs.setVisible(self._profile_capabilities.server_dialog)

        # Calibration buttons: not placed in the row (see the module docstring).
        btn_calibration = QPushButton(tr("system_bar.calibration_bmode"))
        btn_calibration.setIcon(_load_icon("tune"))
        btn_calibration.setToolTip(append_shortcut_hint(tr("tools.calibrate_tip"), "calibration_toggle"))
        btn_calibration.clicked.connect(self.calibration_requested.emit)
        self._btn_calibration = btn_calibration

        btn_doppler_calibration = QPushButton(tr("system_bar.calibration_doppler"))
        btn_doppler_calibration.setIcon(_load_icon("show_chart"))
        btn_doppler_calibration.setToolTip(tr("system_bar.calibration_doppler_tip"))
        btn_doppler_calibration.clicked.connect(self.doppler_calibration_requested.emit)
        self._btn_doppler_calibration = btn_doppler_calibration

        # «Справочник» — the former «Нормативы» (spec §4.1, UI-1 PR-3). An ordinary
        # button of the row: its look comes from the theme (UI-0 PR-3 removed the
        # teal inline fill), the window opens the reference dialog (S1).
        self._btn_references = QPushButton(tr("system_bar.references"))
        self._btn_references.setIcon(_load_icon("description"))
        self._btn_references.setToolTip(tr("system_bar.references_tooltip"))
        self._btn_references.clicked.connect(self.references_requested.emit)

        btn_heart_rate = self._build_heart_rate_button(tr("system_bar.heart_rate"), tr("system_bar.heart_rate_tooltip"))

        # «Сброс» stays in the row until the «Ещё» menu of the tool buttons exists.
        btn_reset = QPushButton(tr("system_bar.reset"))
        btn_reset.setIcon(_load_icon("refresh"))
        btn_reset.setObjectName("resetButton")
        btn_reset.setToolTip(tr("system_bar.reset"))
        btn_reset.clicked.connect(self.reset_session_requested.emit)
        self._btn_reset = btn_reset

        # «Сравнить» — the Multiview entry point: two clips of the same study side
        # by side. Kept in sync with the layout-menu checkbox (spec §4.1).
        self._btn_multiview = QPushButton(tr("system_bar.compare"))
        self._btn_multiview.setIcon(_load_icon("two_panes"))
        self._btn_multiview.setObjectName("multiviewButton")
        self._btn_multiview.setCheckable(True)
        self._btn_multiview.setToolTip(tr("multiview.button_tooltip"))
        self._btn_multiview.clicked.connect(self.multiview_toggle_requested.emit)

        # «Презентация» — the Presenter (lite build only). A QToolButton with
        # MenuButtonPopup: the main area toggles the mode, the small arrow opens
        # the options menu (audience display, visual preset, pointer). The full
        # profile gets no button at all (same pattern as «Справочник»).
        self._btn_presenter: QToolButton | None = None
        if self._profile_capabilities.presenter_view:
            self._btn_presenter = QToolButton()
            self._btn_presenter.setIcon(_load_icon("presenter"))
            self._btn_presenter.setObjectName("presenterButton")
            self._btn_presenter.setCheckable(True)
            self._btn_presenter.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self._btn_presenter.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
            self._btn_presenter.setText(tr("presenter.button"))
            self._btn_presenter.setToolTip(tr("presenter.tooltip", shortcut=shortcut_label("presenter_toggle")))
            self._btn_presenter.clicked.connect(self.presenter_toggle_requested.emit)

        self._build_mode_switch()
        self._build_view_mode_switch()
        self._build_sex_button()

        # Install hover lerp mixin on all buttons
        for btn in (
            btn_open,
            self._btn_pacs,
            btn_calibration,
            btn_doppler_calibration,
            self._btn_references,
            btn_heart_rate,
            btn_reset,
            self._btn_multiview,
            self._btn_presenter,
        ):
            if btn is not None:
                btn.setIconSize(QSize(ACTION_ICON_EDGE + ACTION_ICON_GAP, ACTION_ICON_EDGE))
                HoverButtonMixin.install(btn)
        HoverButtonMixin.install(self._btn_mode_images)
        HoverButtonMixin.install(self._btn_mode_report)
        HoverButtonMixin.install(self._btn_view_2d)
        HoverButtonMixin.install(self._btn_view_doppler)

        self._context_column = self._build_context_column(btn_heart_rate)

        self._actions_widget = QWidget()
        self._actions_widget.setSizePolicy(
            QSizePolicy.Policy.Maximum,
            QSizePolicy.Policy.Preferred,
        )
        actions_layout = QHBoxLayout(self._actions_widget)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setSpacing(3)
        # Groups separated by a hairline, as in the design (§4.1, A1): source,
        # view mode, reference set, and the destructive «Сброс» apart from all of
        # them.  Without the separators the row read as one undifferentiated
        # line of equal buttons — the «визуал кнопок не как в концепте» remark.
        self._action_groups: list[tuple[QWidget, ...]] = [
            tuple(button for button in group if button is not None)
            for group in (
                (btn_open, self._btn_pacs),
                (self._btn_multiview, self._btn_presenter),
                (self._btn_references,),
                (btn_reset,),
            )
        ]
        self._action_separators: list[tuple[QWidget, tuple[QWidget, ...]]] = []
        self._separators_enabled = True
        for index, group in enumerate(self._action_groups):
            if index:
                # The hairline belongs to the group before it: it disappears
                # together with the group when a profile hides those actions.
                separator = self._action_separator()
                self._action_separators.append(
                    (separator, self._action_groups[index - 1]),
                )
                actions_layout.addWidget(separator)
            for button in group:
                actions_layout.addWidget(button)
        self._sync_action_separators()

        layout = QHBoxLayout(self)
        layout.setSizeConstraint(QHBoxLayout.SizeConstraint.SetNoConstraint)
        layout.setContentsMargins(12, 6, 12, 6)
        layout.setSpacing(8)
        layout.addWidget(self._context_column, 1)
        layout.addWidget(self._actions_widget, 0)
        layout.addWidget(self._mode_switch, 0)
        layout.addWidget(self._view_switch, 0)
        layout.setStretch(0, 1)
        layout.setStretch(1, 0)
        layout.setStretch(2, 0)
        layout.setStretch(3, 0)

        self._status_label.set_full_text("Ready")
        self._action_captions: dict[QWidget, str] = {}
        # Built last, but placed beside the mode switch: inserting by index is
        # what keeps its position independent of the stretch calls above.
        self._build_study_profile_button()
        self._actions_compact: bool | None = None
        self._capture_action_captions()
        self.update_row_height()
        self._install_refit_timer()

    def _install_refit_timer(self) -> None:
        self._fit_timer = QTimer(self)
        self._fit_timer.setSingleShot(True)
        self._fit_timer.timeout.connect(self._refit_row)
        self.installEventFilter(self)

    def _build_sex_button(self) -> None:
        self._btn_sex = QPushButton(self)
        self._btn_sex.setObjectName("patientSexButton")
        self._btn_sex.setCheckable(True)
        self._btn_sex.setChecked(True)
        self._btn_sex.toggled.connect(self._sex_toggled)
        self._render_sex_button()

    def patient_sex(self) -> str:
        return "M" if self._btn_sex.isChecked() else "F"

    def set_patient_sex(self, sex: str, *, enabled: bool = True) -> None:
        with QSignalBlocker(self._btn_sex):
            self._btn_sex.setChecked(sex != "F")
        self._btn_sex.setEnabled(enabled)
        self._render_sex_button()

    def _sex_toggled(self, checked: bool) -> None:
        self._render_sex_button()
        self.patient_sex_changed.emit("M" if checked else "F")

    def _render_sex_button(self) -> None:
        from echo_personal_tool.application.localization import tr

        male = self._btn_sex.isChecked()
        self._btn_sex.setText(tr("system_bar.sex_male_short" if male else "system_bar.sex_female_short"))
        self._btn_sex.setToolTip(tr("system_bar.sex_tooltip"))
        self._btn_sex.setAccessibleName(tr("report.sex_male" if male else "report.sex_female"))

    def _refit_row(self) -> None:
        self._fit_action_captions()
        self._fit_action_separators()
        self._fit_patient_metrics()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # Windows can relayout on a report round-trip without resizing this
        # row. Refit after the layout settles, not with transient geometry.
        if watched is self and event.type() in (QEvent.Type.LayoutRequest, QEvent.Type.Show):
            if hasattr(self, "_fit_timer") and not self._fit_timer.isActive():
                self._fit_timer.start(0)
        return super().eventFilter(watched, event)

    def _build_study_profile_button(self) -> None:
        """«Эхокардиография ▾» — the study-profile switch (item 11).

        One button with a menu of the four built-in profiles: four separate
        buttons do not fit beside the existing actions on a 1366 px window,
        and the current profile has to be readable at a glance — that is what
        the button caption is for.
        """
        from echo_personal_tool.application.localization import tr
        from echo_personal_tool.domain.release_visibility import HIDDEN_PROFILE_IDS
        from echo_personal_tool.domain.study_profiles import PROFILE_ORDER, PROFILES

        self._btn_study_profile = QToolButton(self)
        self._btn_study_profile.setObjectName("studyProfileButton")
        self._btn_study_profile.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self._btn_study_profile.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._study_profile_menu = QMenu(self._btn_study_profile)
        self._study_profile_menu.setObjectName("studyProfileMenu")
        self._study_profile_actions: dict[str, object] = {}
        for profile_id in PROFILE_ORDER:
            if profile_id in HIDDEN_PROFILE_IDS:
                # Unfinished studies (#650 follow-ups) stay off the release
                # surface; normalize_profile_id routes saved picks to default.
                continue
            action = self._study_profile_menu.addAction(tr(PROFILES[profile_id].title_key))
            action.setCheckable(True)
            action.triggered.connect(lambda _checked=False, chosen=profile_id: self.study_profile_changed.emit(chosen))
            self._study_profile_actions[profile_id] = action
        self._btn_study_profile.setMenu(self._study_profile_menu)
        self._study_profile_id = ""
        layout = self.layout()
        if layout is not None:
            layout.insertWidget(3, self._btn_study_profile, 0)

    def set_study_profile(self, profile_id: str) -> None:
        """Mirror the active study profile without emitting the change."""
        from echo_personal_tool.application.localization import tr
        from echo_personal_tool.domain.study_profiles import normalize_profile_id, study_profile

        chosen = normalize_profile_id(profile_id)
        if chosen == self._study_profile_id:
            return
        self._study_profile_id = chosen
        self._btn_study_profile.setText(tr(study_profile(chosen).title_key))
        self._btn_study_profile.setToolTip(tr("system_bar.study_profile_tooltip"))
        for candidate, action in self._study_profile_actions.items():
            action.setChecked(candidate == chosen)
        self._schedule_refit()

    def add_view_badge(self, badge) -> None:  # type: ignore[no-untyped-def]  # badge widget contract is untyped
        """Place the view-recognition badge next to the study-profile button."""
        layout = self.layout()
        if layout is None:
            return
        # The bar layout is a QBoxLayout; the stub declares insertWidget there.
        # Profile button sits at index 3; the badge goes right after it.
        cast(QBoxLayout, layout).insertWidget(4, badge, 0)

    def _reload_study_profile_text(self) -> None:
        """Re-translate the profile button and its menu after a language switch."""
        from echo_personal_tool.application.localization import tr
        from echo_personal_tool.domain.study_profiles import PROFILES, normalize_profile_id

        for profile_id, action in self._study_profile_actions.items():
            profile = PROFILES.get(profile_id)
            if profile is not None:
                action.setText(tr(profile.title_key))
        chosen = normalize_profile_id(self._study_profile_id)
        profile = PROFILES.get(chosen)
        if profile is not None:
            self._btn_study_profile.setText(tr(profile.title_key))
        self._btn_study_profile.setToolTip(tr("system_bar.study_profile_tooltip"))

    def study_profile(self) -> str:
        """The profile the button shows."""
        from echo_personal_tool.domain.study_profiles import normalize_profile_id

        return normalize_profile_id(self._study_profile_id)

    def set_study_profile_enabled(self, enabled: bool) -> None:
        """A running protocol owns the tool set: the profile waits for it."""
        from echo_personal_tool.application.localization import tr

        self._btn_study_profile.setEnabled(bool(enabled))
        self._btn_study_profile.setToolTip(
            tr("system_bar.study_profile_locked") if not enabled else tr("system_bar.study_profile_tooltip")
        )

    def _build_mode_switch(self) -> None:
        """«Изображения | Отчёт» — the work-mode switch (UI-4 PR-1, spec §4.1).

        A segmented pair of checkable buttons; the mode itself belongs to the
        tab, the bar only mirrors it (set_report_mode) and reports clicks.
        """
        from echo_personal_tool.application.localization import tr

        self._btn_mode_images = QPushButton(tr("system_bar.mode_images"))
        self._btn_mode_images.setObjectName("modeImagesButton")
        self._btn_mode_images.setCheckable(True)
        self._btn_mode_images.setChecked(True)
        self._btn_mode_report = QPushButton(tr("system_bar.mode_report"))
        self._btn_mode_report.setObjectName("modeReportButton")
        self._btn_mode_report.setCheckable(True)
        mode_tooltip = append_shortcut_hint(tr("system_bar.mode_tooltip"), "toggle_report_mode")
        self._btn_mode_images.setToolTip(mode_tooltip)
        self._btn_mode_report.setToolTip(mode_tooltip)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_group.addButton(self._btn_mode_images)
        self._mode_group.addButton(self._btn_mode_report)
        # The report button's own state is the boolean the window wants:
        # checking it emits True, the group unchecking it emits False.
        self._btn_mode_report.toggled.connect(self.report_mode_changed.emit)
        self._mode_switch = QWidget(self)
        self._mode_switch.setObjectName("modeSwitch")
        # The switch never shrinks (spec §6, narrow window): the study label
        # and the action captions give way first.
        self._mode_switch.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        mode_layout = QHBoxLayout(self._mode_switch)
        mode_layout.setContentsMargins(0, 0, 0, 0)
        mode_layout.setSpacing(0)
        mode_layout.addWidget(self._btn_mode_images)
        mode_layout.addWidget(self._btn_mode_report)
        # No local stylesheet: the shell paints only through the global sheet
        # (UI-0 PR-3 keeps widget sheets of the bar free of colour literals),
        # and its QPushButton:checked already marks the active segment.

    def _build_view_mode_switch(self) -> None:
        """«2D | Doppler» — the viewing-mode switch (Этап 2 backlog).

        A segmented pair of checkable buttons; the bar only mirrors clicks and
        reports them through viewing_mode_changed (True — «Doppler», False —
        «2D»).
        """
        from echo_personal_tool.application.localization import tr

        self._btn_view_2d = QPushButton(tr("system_bar.view_2d"))
        self._btn_view_2d.setObjectName("view2dButton")
        self._btn_view_2d.setCheckable(True)
        self._btn_view_2d.setChecked(True)
        self._btn_view_doppler = QPushButton(tr("system_bar.view_doppler"))
        self._btn_view_doppler.setObjectName("viewDopplerButton")
        self._btn_view_doppler.setCheckable(True)
        view_tooltip = tr("system_bar.view_mode_tooltip")
        self._btn_view_2d.setToolTip(view_tooltip)
        self._btn_view_doppler.setToolTip(view_tooltip)
        self._view_mode_group = QButtonGroup(self)
        self._view_mode_group.setExclusive(True)
        self._view_mode_group.addButton(self._btn_view_2d)
        self._view_mode_group.addButton(self._btn_view_doppler)
        # The Doppler button's own state is the boolean the window wants:
        # checking it emits True, the group unchecking it emits False.
        self._btn_view_doppler.toggled.connect(self.viewing_mode_changed.emit)
        self._view_switch = QWidget(self)
        self._view_switch.setObjectName("viewSwitch")
        self._view_switch.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        view_layout = QHBoxLayout(self._view_switch)
        view_layout.setContentsMargins(0, 0, 0, 0)
        view_layout.setSpacing(0)
        view_layout.addWidget(self._btn_view_2d)
        view_layout.addWidget(self._btn_view_doppler)

    def _build_heart_rate_button(self, caption: str, tooltip: str) -> QPushButton:
        """«ЧСС» of the patient line — hidden until the experimental branch is on.

        Click → measure from the cine loop.  The value field of the spec (DICOM
        or measured) comes with the patient metrics in UI-1 PR-4; for now the
        button is the entry point.  Item 5 of the 2026-11-06 list makes the whole
        heart-rate branch experimental, so the button starts hidden.
        """
        btn_heart_rate = QPushButton(caption)
        btn_heart_rate.setObjectName("heartRateButton")
        btn_heart_rate.setIcon(_load_icon("heart_rate"))
        btn_heart_rate.setToolTip(tooltip)
        btn_heart_rate.clicked.connect(self.heart_rate_requested.emit)
        btn_heart_rate.setVisible(False)
        self._btn_heart_rate = btn_heart_rate
        return btn_heart_rate

    def _build_context_column(self, btn_heart_rate: QWidget | None) -> QWidget:
        """The left half of the line: patient, metrics, status, heart rate.

        The patient metrics of the study (height, weight, the derived BSA) are
        part of the patient line, not a strip of their own under it: the window
        used to stack three chrome rows before the image, and the mockup of the
        redesign keeps one (2026-10-27 list, item 5).  The editors themselves
        stay in the tool panel — this is only their host, so there is still one
        copy of the state.  The free space of the row belongs *after* the
        metrics, not between the patient and them: «Иванов · 164 см · 71 кг»
        reads as one phrase.
        """
        left = QWidget()
        left.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        left_layout = QHBoxLayout(left)
        left_layout.setContentsMargins(0, 0, 12, 0)
        left_layout.setSpacing(8)
        left_layout.addWidget(self._study_label, 0)
        # Where the window mounts «Рост · Вес · ППТ» (see ``_fit_patient_metrics``
        # for why the host asks for no minimum width).
        self._metrics_host = _CollapsibleHost(self)
        self._metrics_host.setObjectName("patientMetricsToolbarHost")
        self._metrics_host.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        metrics_layout = QHBoxLayout(self._metrics_host)
        metrics_layout.setContentsMargins(0, 0, 0, 0)
        metrics_layout.setSpacing(8)
        left_layout.addWidget(self._metrics_host, 0)
        # Sex sits with the patient metrics it feeds (BSA), not at the far
        # right of the bar where it read as an unrelated action.
        left_layout.addWidget(self._btn_sex, 0)
        left_layout.addWidget(self._calibration_label, 0)
        left_layout.addWidget(self._status_label, 0)
        left_layout.addWidget(self._progress_bar, 0)
        if btn_heart_rate is not None:
            left_layout.addWidget(btn_heart_rate, 0)
        left_layout.addStretch(1)
        return left

    def patient_metrics_host(self) -> QWidget:
        """The empty host the window mounts the patient editors into."""
        return self._metrics_host

    def set_heart_rate_visible(self, visible: bool) -> None:
        """Show «ЧСС» only when the experimental heart-rate branch is on.

        Item 5 of the 2026-11-06 list.  Hiding the widget also drops its slot
        from the left half, so the status label and the progress bar expand into
        the freed space instead of leaving a gap.
        """
        self._btn_heart_rate.setVisible(visible)
        self._schedule_refit()

    def _fixed_controls_width(self) -> int:
        """The controls of the row that never give way: both switches and the profile.

        The mode and view switches are icon cells, and the study-profile button
        has to stay readable because it names the format the sheet is printed in
        (item 11 of the 2026-11-06 list).  Every measurement of the row's room
        therefore counts all three: with the profile button left out, a 911 px
        row — a 1366 × 768 screen at 150 % scaling — believed the expanded
        captions still fit and overflowed instead of compacting.
        """
        profile = getattr(self, "_btn_study_profile", None)
        return (
            self._mode_switch.sizeHint().width()
            + self._view_switch.sizeHint().width()
            + (profile.sizeHint().width() if profile is not None else 0)
        )

    def _fit_action_separators(self) -> None:
        """Show the hairlines only while the row has room for them.

        The row never shrinks silently: when the window gets narrow the study
        label and the action captions give way first (spec §6).  The hairlines
        are decoration, so they are the first thing dropped — measured without
        them, otherwise showing and hiding would feed back into the measurement.
        """
        if not getattr(self, "_action_groups", None) or not hasattr(self, "_mode_switch"):
            return
        visible = [
            button for group in self._action_groups for button in group if button.isVisibleTo(self._actions_widget)
        ]
        if not visible:
            self.set_action_separators_visible(False)
            return
        needed = sum(button.sizeHint().width() for button in visible)
        needed += 3 * (len(visible) - 1)  # layout spacing inside the row
        needed += 12  # the three hairlines with the spacing they introduce
        needed += self._fixed_controls_width() + 2 * 6 + 2 * 8
        self.set_action_separators_visible(self.width() >= needed)

    def _action_separator(self) -> QFrame:
        """A 1 px hairline between the action groups (styled from tokens)."""
        line = QFrame(self._actions_widget)
        line.setObjectName("systemBarSeparator")
        line.setFrameShape(QFrame.Shape.VLine)
        line.setFixedWidth(1)
        return line

    def set_action_separators_visible(self, visible: bool) -> None:
        """Hide the hairlines when the row is too narrow to afford them."""
        self._separators_enabled = bool(visible)
        self._sync_action_separators()

    def _sync_action_separators(self) -> None:
        """A hairline is shown only between two groups that are both visible."""
        for separator, group in getattr(self, "_action_separators", ()):
            separator.setVisible(
                self._separators_enabled and any(button.isVisibleTo(self._actions_widget) for button in group),
            )

    def minimumSizeHint(self) -> QSize:  # noqa: N802 - Qt override
        # Actions drop their captions on a narrow row; the expanded labels must
        # not prevent the window from shrinking before resizeEvent can run.
        return QSize(0, super().minimumSizeHint().height())

    def _capture_action_captions(self) -> None:
        """Remember translated labels and the expanded action width."""
        from echo_personal_tool.application.localization import tr

        buttons = [button for group in self._action_groups for button in group]
        self._action_captions = {button: button.text() for button in buttons}
        for button, caption in self._action_captions.items():
            if button is not self._btn_multiview:
                button.setAccessibleName(caption)
        self._btn_open.setAccessibleDescription(tr("a11y.open_folder_desc"))
        self._btn_pacs.setAccessibleDescription(tr("system_bar.pacs_tooltip"))
        self._btn_calibration.setAccessibleName(self._btn_calibration.text())
        self._btn_calibration.setAccessibleDescription(tr("a11y.calibration_bmode_desc"))
        self._btn_doppler_calibration.setAccessibleName(self._btn_doppler_calibration.text())
        self._btn_doppler_calibration.setAccessibleDescription(tr("system_bar.calibration_doppler_tip"))
        self._btn_references.setAccessibleDescription(tr("system_bar.references_tooltip"))
        self._btn_multiview.setAccessibleDescription(tr("multiview.button_tooltip"))
        self._btn_mode_images.setAccessibleName(self._btn_mode_images.text())
        self._btn_mode_images.setAccessibleDescription(tr("a11y.mode_images_desc"))
        self._btn_mode_report.setAccessibleName(self._btn_mode_report.text())
        self._btn_mode_report.setAccessibleDescription(tr("a11y.mode_report_desc"))
        self._btn_view_2d.setAccessibleName(self._btn_view_2d.text())
        self._btn_view_doppler.setAccessibleName(self._btn_view_doppler.text())
        self._actions_widget.layout().invalidate()
        self._full_actions_width = self._actions_widget.sizeHint().width()
        self._actions_compact = None

    def _schedule_refit(self) -> None:
        if hasattr(self, "_fit_timer") and not self._fit_timer.isActive():
            self._fit_timer.start(0)

    def _context_beside_width(self) -> int:
        sex = getattr(self, "_btn_sex", None)
        return (
            (sex.width() + 8 if sex is not None else 0)
            + (self._calibration_label.sizeHint().width() + 8 if not self._calibration_label.isHidden() else 0)
            + (self._progress_bar.minimumSizeHint().width() + 8 if not self._progress_bar.isHidden() else 0)
            + (self._btn_heart_rate.sizeHint().width() + 8 if self._btn_heart_rate.isVisibleTo(self) else 0)
        )

    def _study_full_display_text(self) -> str:
        from echo_personal_tool.application.localization import tr

        return self._study_context_label if self._study_context_label else tr("system_bar.no_study")

    def _fit_action_captions(self) -> None:
        # Use the expanded measurement in both states to avoid oscillation.
        # Reserve the context column's real minimum AND, when patient metrics
        # («Рост · Вес · ППТ») are mounted, reserve their natural width too so
        # verbose action captions compact to icon-only BEFORE patient metrics
        # are forced to hide on 1280–1600 px displays.
        context_needed = self._context_column.minimumSizeHint().width()
        host = getattr(self, "_metrics_host", None)
        if host is not None and host.layout() is not None and host.layout().count() > 0:
            full_study = self._study_label.fontMetrics().horizontalAdvance(self._study_full_display_text()) + 8
            study_reserve = min(full_study, 160)
            metrics_reserve = host.sizeHint().width() + 8 + self._context_beside_width() + study_reserve + 12
            context_needed = max(context_needed, metrics_reserve)
        needed = (
            self._full_actions_width
            + self._fixed_controls_width()
            + context_needed
            # The row layout holds five widgets (context, actions, mode,
            # profile, view), so it has four 8 px gaps, and 24 px of margins.
            + 4 * 8
            + 24
        )
        compact = self.width() < needed
        if compact == self._actions_compact:
            return
        self._actions_compact = compact
        for button, caption in self._action_captions.items():
            if isinstance(button, QToolButton):
                button.setToolButtonStyle(
                    Qt.ToolButtonStyle.ToolButtonIconOnly if compact else Qt.ToolButtonStyle.ToolButtonTextBesideIcon
                )
            else:
                button.setText("" if compact else caption)
        actions_layout = self._actions_widget.layout()
        if actions_layout is not None:
            actions_layout.invalidate()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_action_captions()
        self._fit_action_separators()
        self._fit_patient_metrics()

    def _fit_patient_metrics(self) -> None:
        """Drop «Рост · Вес · ППТ» only when even compact actions leave no room."""
        host = getattr(self, "_metrics_host", None)
        if host is None or host.layout() is None or host.layout().count() == 0:
            return
        if not hasattr(self, "_actions_widget") or not hasattr(self, "_mode_switch"):
            return
        actions = self._actions_widget.sizeHint().width() + self._fixed_controls_width()
        # Root margins (12 + 12), four 8 px root gaps, context right margin (12),
        # and the 8 px gap between _study_label and _metrics_host
        # (_context_beside_width already includes 8 px per beside widget).
        overhead = 24 + 4 * 8 + 12 + 8
        full_text = self._study_full_display_text()
        fm = self._study_label.fontMetrics()
        full_study_w = fm.horizontalAdvance(full_text) + 6
        study_min = min(full_study_w, 80)
        beside = self._context_beside_width()
        host_w = host.sizeHint().width()
        fits = self.width() >= actions + overhead + study_min + beside + host_w
        if host.isVisibleTo(self) != fits:
            host.setVisible(fits)
        if fits:
            avail_study = max(study_min, self.width() - (actions + overhead + beside + host_w))
            if full_study_w > avail_study:
                elided = fm.elidedText(full_text, Qt.TextElideMode.ElideRight, max(40, avail_study - 6))
                if self._study_label.text() != elided:
                    self._study_label.setText(elided)
            elif self._study_label.text() != full_text:
                self._study_label.setText(full_text)
        elif self._study_label.text() != full_text:
            self._study_label.setText(full_text)

    def update_row_height(self) -> None:
        """Keep the row at 42 px, and taller only when the font needs it (spec §4.1, Э4)."""
        height = max(PATIENT_LINE_HEIGHT_PX, line_height(self) + _PATIENT_LINE_PADDING_PX)
        self.setFixedHeight(height)
        side = height - 12
        # QSS dimensions describe the content box; keep its 1 px border inside
        # the square and override the ordinary system-bar button height/padding.
        content = side - 2
        self._btn_sex.setStyleSheet(
            f"padding: 0px; min-width: {content}px; max-width: {content}px; "
            f"min-height: {content}px; max-height: {content}px;"
        )
        self._btn_sex.setFixedSize(side, side)

    def set_references_visible(self, visible: bool) -> None:
        """Hide «Справочник» (Presenter builds have no reference UI)."""
        self._btn_references.setVisible(visible)
        self._sync_action_separators()

    def set_multiview_checked(self, checked: bool) -> None:
        """Reflect the Multiview state on the «Сравнить» button."""
        self._btn_multiview.setChecked(checked)

    def report_mode(self) -> bool:
        """The state the switch shows: True — «Отчёт», False — «Изображения»."""
        return self._btn_mode_report.isChecked()

    def set_report_mode(self, report: bool) -> None:
        """Mirror the active tab's mode on the switch, without emitting it."""
        self._fit_timer.start(0)
        if self.report_mode() == bool(report):
            return
        with QSignalBlocker(self._btn_mode_report):
            self._btn_mode_report.setChecked(bool(report))
            self._btn_mode_images.setChecked(not report)

    def viewing_mode(self) -> bool:
        """The state the switch shows: True — «Doppler», False — «2D»."""
        return self._btn_view_doppler.isChecked()

    def set_viewing_mode(self, doppler: bool) -> None:
        """Mirror the viewer's viewing mode on the switch, without emitting it."""
        if self.viewing_mode() == bool(doppler):
            return
        with QSignalBlocker(self._btn_view_doppler):
            self._btn_view_doppler.setChecked(bool(doppler))
            self._btn_view_2d.setChecked(not doppler)

    def set_presenter_active(self, active: bool) -> None:
        """Checked state of the Presenter button (mirror running)."""
        from echo_personal_tool.application.localization import tr

        if self._btn_presenter is None:
            return  # full profile — no Presenter UI
        with QSignalBlocker(self._btn_presenter):
            self._btn_presenter.setChecked(active)
        key = shortcut_label("presenter_toggle")
        tooltip_key = "presenter.tooltip_active" if active else "presenter.tooltip"
        self._btn_presenter.setToolTip(tr(tooltip_key, shortcut=key))

    def _build_study_label(self) -> QLabel:
        """The file/name slot of the patient line.

        No reserved width: the patient phrase («Иванов · 164 см · 71 кг») is
        followed by the metrics, and a 120 px minimum both left a hole after a
        short name and pushed the fields right of it.  Expanding so the name
        absorbs the free space and the action group keeps its natural size.
        """
        from echo_personal_tool.application.localization import tr

        label = QLabel(tr("system_bar.no_study"))
        label.setMinimumWidth(0)
        label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        return label

    def set_study_context(self, label: str, modality: str = "") -> None:
        del modality
        self._study_context_label = label
        self._render_study_label()

    def clear_study_context(self) -> None:
        self._study_context_label = None
        self._render_study_label()

    def _render_study_label(self) -> None:
        """The file/study name slot: the remembered context, or the empty state.

        A language reload used to overwrite the slot with the empty-state text
        («Загрузка не выполнена») even while a study was on screen — the file
        name simply vanished from the patient line (2026-11-16, п.7).
        """
        from echo_personal_tool.application.localization import tr

        label = self._study_context_label
        if label:
            self._study_label.setText(label)
            self._study_label.setToolTip(label)
        else:
            self._study_label.setText(tr("system_bar.no_study"))
            self._study_label.setToolTip("")
        self._schedule_refit()

    def reload_icons(self) -> None:
        """Reload all icons with current theme colors."""
        self._btn_open.setIcon(_load_icon("folder_open"))
        self._btn_pacs.setIcon(_load_icon("activity_dicom"))
        self._act_load_server.setIcon(_load_icon("cloud_download"))
        self._act_send_server.setIcon(_load_icon("activity_dicom"))
        self._btn_calibration.setIcon(_load_icon("tune"))
        self._btn_doppler_calibration.setIcon(_load_icon("show_chart"))
        self._btn_heart_rate.setIcon(_load_icon("heart_rate"))
        self._btn_references.setIcon(_load_icon("description"))
        self._btn_reset.setIcon(_load_icon("refresh"))
        self._btn_multiview.setIcon(_load_icon("two_panes"))
        if self._btn_presenter is not None:
            self._btn_presenter.setIcon(_load_icon("presenter"))

    def reload_text(self) -> None:
        """Update all button text and tooltips for current language."""
        from echo_personal_tool.application.localization import tr

        self._btn_open.setText(tr("system_bar.open_folder"))
        self._btn_open.setToolTip(append_shortcut_hint(tr("system_bar.open_folder"), "open_folder"))
        self._btn_pacs.setText(tr("system_bar.pacs"))
        self._btn_pacs.setToolTip(tr("system_bar.pacs_tooltip"))
        self._act_load_server.setText(tr("system_bar.load_from_server"))
        self._act_send_server.setText(tr("system_bar.send_to_server"))
        self._btn_calibration.setText(tr("system_bar.calibration_bmode"))
        self._btn_calibration.setToolTip(append_shortcut_hint(tr("tools.calibrate_tip"), "calibration_toggle"))
        self._btn_doppler_calibration.setText(tr("system_bar.calibration_doppler"))
        self._btn_references.setText(tr("system_bar.references"))
        self._btn_references.setToolTip(tr("system_bar.references_tooltip"))
        self._btn_heart_rate.setText(tr("system_bar.heart_rate"))
        self._btn_heart_rate.setToolTip(tr("system_bar.heart_rate_tooltip"))
        self._btn_reset.setText(tr("system_bar.reset"))
        self._btn_reset.setToolTip(tr("system_bar.reset"))
        self._btn_multiview.setText(tr("system_bar.compare"))
        self._btn_multiview.setToolTip(tr("multiview.button_tooltip"))
        self._reload_study_profile_text()
        self._btn_multiview.setAccessibleName(tr("multiview.button_tooltip"))
        self._btn_mode_images.setText(tr("system_bar.mode_images"))
        self._btn_mode_report.setText(tr("system_bar.mode_report"))
        mode_tooltip = append_shortcut_hint(tr("system_bar.mode_tooltip"), "toggle_report_mode")
        self._btn_mode_images.setToolTip(mode_tooltip)
        self._btn_mode_report.setToolTip(mode_tooltip)
        self._btn_view_2d.setText(tr("system_bar.view_2d"))
        self._btn_view_doppler.setText(tr("system_bar.view_doppler"))
        view_tooltip = tr("system_bar.view_mode_tooltip")
        self._btn_view_2d.setToolTip(view_tooltip)
        self._btn_view_doppler.setToolTip(view_tooltip)
        if self._btn_presenter is not None:
            self._btn_presenter.setText(tr("presenter.button"))
            self._btn_presenter.setToolTip(tr("presenter.tooltip", shortcut=shortcut_label("presenter_toggle")))
        self._render_study_label()
        self._render_sex_button()
        self._render_calibration()
        for button in self._action_captions:
            if isinstance(button, QToolButton):
                button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self._capture_action_captions()
        self._fit_action_captions()

    @staticmethod
    def _make_calibration_label() -> QLabel:
        label = QLabel()
        label.setObjectName("calibrationBadge")
        label.setProperty("tone", "error")
        label.setVisible(False)
        return label

    def set_calibration_status(
        self, calibration: CalibrationContext | None, reason: str = "", *, visible: bool = True
    ) -> None:
        """Show the persistent scale badge; ``visible=False`` hides it."""
        self._calibration_context = calibration
        self._calibration_reason = reason
        self._calibration_visible = bool(visible)
        self._render_calibration()
        self._schedule_refit()

    def _render_calibration(self) -> None:
        """A narrow colour strip on the patient line (2026-11-16, п.4).

        The long «Масштаб: …» sentence used to overwrite «Рост · Вес · ППТ»;
        the visible badge is now «Калибровка» plus a state word, and the full
        sentence (source, confidence, scope, role) lives in the tooltip and in
        the accessible name.
        """
        from echo_personal_tool.presentation.calibration_status import (
            details,
            indicator_text,
            indicator_unavailable_text,
            reason_text,
            summary,
            tone,
            unavailable_text,
        )

        if not self._calibration_visible:
            self._calibration_label.setVisible(False)
            return
        calibration = self._calibration_context
        if calibration is None:
            text = indicator_unavailable_text()
            tone_name = "error"
            tooltip = reason_text(self._calibration_reason)
            accessible = unavailable_text(self._calibration_reason)
        else:
            text = indicator_text(calibration)
            tone_name = tone(calibration)
            tooltip = details(calibration)
            accessible = summary(calibration)
        self._calibration_label.setText(text)
        self._calibration_label.setToolTip(tooltip)
        self._calibration_label.setAccessibleName(accessible)
        self._calibration_label.setProperty("tone", tone_name)
        self._calibration_label.style().unpolish(self._calibration_label)
        self._calibration_label.style().polish(self._calibration_label)
        self._calibration_label.setVisible(True)

    def set_status_message(self, message: str) -> None:
        self._status_label.set_full_text(message)

    def set_status_visible(self, visible: bool) -> None:
        """Show/hide the inline status text.

        The patient line keeps only the study/file name; load and function
        statuses live in the bottom status bar.
        """
        self._status_label.setVisible(visible)

    def show_decode_progress(self, current: int, total: int) -> None:
        was_hidden = self._progress_bar.isHidden()
        self._progress_bar.show()
        self._progress_bar.setMaximum(total)
        self._progress_bar.setValue(current)
        if was_hidden:
            self._schedule_refit()

    def hide_decode_progress(self) -> None:
        was_visible = not self._progress_bar.isHidden()
        self._progress_bar.hide()
        self._progress_bar.setValue(0)
        if was_visible:
            self._schedule_refit()

    def _caption_double_clicked(self) -> None:
        """Maximize/restore on a double click of the empty row (spec §4.3)."""
        self.maximize_requested.emit()
