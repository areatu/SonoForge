"""Assembling the PACS study browser layout (extracted from OrthancStudyDialog).

Builds the frameless PACS title bar, search/source/sort/thumbnail row,
period + enrichment filter rows, master–detail study/series splitter,
selection summary, progress/status footer and keyboard tab order.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.application.localization import tr
from echo_personal_tool.keyboard_shortcuts import shortcut_label
from echo_personal_tool.presentation.orthanc_study_delegate import (
    SERIES_ROW_HEIGHT,
    STUDY_ROW_HEIGHT,
    OrthancRowDelegate,
    configure_pacs_tab_order,
)
from echo_personal_tool.presentation.pacs_title_bar import build_pacs_title_bar

_STATUS_LABEL_MAX_WIDTH = 720


def make_empty_page(text: str) -> tuple[QWidget, QLabel]:
    """A centred «nothing here yet» page plus its label (swapped into a stack)."""
    page = QWidget()
    page_layout = QVBoxLayout(page)
    page_layout.setContentsMargins(24, 24, 24, 24)
    page_layout.addStretch(1)
    label = QLabel(text)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setWordWrap(True)
    label.setObjectName("emptyState")
    page_layout.addWidget(label)
    page_layout.addStretch(1)
    return page, label


def _build_search_row(w: Any) -> QHBoxLayout:
    w._search_edit = QLineEdit()
    w._search_edit.setPlaceholderText(tr("orthanc.patient_name_placeholder"))
    w._search_edit.setClearButtonEnabled(True)
    w._search_edit.returnPressed.connect(w._on_find)
    w._search_edit.textChanged.connect(w._on_search_text_changed)

    w._find_btn = QPushButton(tr("orthanc.find"))
    w._find_btn.setDefault(True)
    w._find_btn.clicked.connect(w._on_find)

    w._source_combo = QComboBox()
    w._source_combo.addItem(tr("server_settings.query_source_dicomweb"), "dicomweb")
    w._source_combo.addItem(tr("server_settings.query_source_dimse"), "dimse")
    w._source_combo.addItem(tr("server_settings.query_source_auto"), "auto")
    if w._query_service is not None:
        source_idx = w._source_combo.findData(w._query_service.source.value)
        w._source_combo.setCurrentIndex(max(source_idx, 0))
    w._source_combo.currentIndexChanged.connect(w._on_source_changed)
    w._source_combo.setToolTip(tr("orthanc.source_tooltip"))

    w._sort_combo = QComboBox()
    for key, label_key in (
        ("date_desc", "orthanc.sort_date_desc"),
        ("date_asc", "orthanc.sort_date_asc"),
        ("name", "orthanc.sort_name"),
        ("size", "orthanc.sort_size"),
    ):
        w._sort_combo.addItem(tr(label_key), key)
    w._sort_combo.currentIndexChanged.connect(w._on_sort_changed)
    w._sort_combo.setToolTip(tr("orthanc.sort_tooltip"))

    w._thumbs_check = QCheckBox(tr("orthanc.thumbnails"))
    w._thumbs_check.setChecked(True)
    w._thumbs_check.toggled.connect(w._on_thumbnails_toggled)
    w._thumbs_check.setToolTip(tr("orthanc.thumbnails_tooltip"))

    search_row = QHBoxLayout()
    search_row.setContentsMargins(10, 8, 10, 0)
    search_row.setSpacing(8)
    search_row.addWidget(w._search_edit, stretch=1)
    search_row.addWidget(w._find_btn)
    search_row.addSpacing(12)
    search_row.addWidget(QLabel(tr("orthanc.source_label")))
    search_row.addWidget(w._source_combo)
    search_row.addWidget(QLabel(tr("orthanc.sort_label")))
    search_row.addWidget(w._sort_combo)
    search_row.addWidget(w._thumbs_check)
    return search_row


def _build_studies_panel(w: Any, tree_cls: Any) -> QWidget:
    w._studies_list = tree_cls(row_height=STUDY_ROW_HEIGHT)
    w._studies_list.setItemDelegate(OrthancRowDelegate(w._studies_list, kind="study"))
    w._studies_list.setObjectName("studyList")
    w._studies_list.checkToggled.connect(w._on_study_check_toggled)
    w._studies_list.completionToggled.connect(w._on_completion_toggled)
    w._studies_list.currentItemChanged.connect(w._on_study_current_changed)
    w._studies_list.itemDoubleClicked.connect(w._on_study_double_clicked)
    w._studies_list.verticalScrollBar().valueChanged.connect(w._on_list_scrolled)
    w._studies_list.setToolTip(
        tr("orthanc.help_hint", shortcut=shortcut_label("orthanc_toggle_study")) + "\n" + tr("orthanc.completion_hint")
    )

    w._studies_header = QLabel()
    left_panel = QWidget()
    left_layout = QVBoxLayout(left_panel)
    left_layout.setContentsMargins(10, 8, 6, 8)
    left_layout.setSpacing(6)
    studies_heading = QHBoxLayout()
    studies_heading.addWidget(w._studies_header, 1)
    completed_heading = QLabel(tr("orthanc.completed_header"))
    completed_heading.setToolTip(tr("orthanc.completion_hint"))
    studies_heading.addWidget(completed_heading)
    left_layout.addLayout(studies_heading)
    w._studies_stack = QStackedWidget()
    w._studies_stack.addWidget(w._studies_list)
    w._empty_studies, w._empty_studies_label = make_empty_page(tr("orthanc.empty_studies"))
    w._studies_stack.addWidget(w._empty_studies)
    left_layout.addWidget(w._studies_stack, stretch=1)
    return left_panel


def _build_series_panel(w: Any, tree_cls: Any) -> QWidget:
    w._series_list = tree_cls(row_height=SERIES_ROW_HEIGHT)
    w._series_list.setItemDelegate(OrthancRowDelegate(w._series_list, kind="series"))
    w._series_list.setObjectName("seriesList")
    w._series_list.checkToggled.connect(w._on_series_check_toggled)
    w._series_list.verticalScrollBar().valueChanged.connect(w._on_list_scrolled)
    w._series_list.setToolTip(tr("orthanc.help_hint", shortcut=shortcut_label("orthanc_toggle_study")))

    w._patient_label = QLabel()
    w._patient_label.setObjectName("patientBanner")
    w._patient_label.setWordWrap(True)
    w._patient_label.setTextFormat(Qt.TextFormat.RichText)
    w._patient_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    w._comment_label = QLabel(tr("orthanc.study_comment"))
    w._comment_edit = QPlainTextEdit()
    w._comment_edit.setObjectName("studyCommentEdit")
    w._comment_edit.setPlaceholderText(tr("orthanc.study_comment_placeholder"))
    w._comment_edit.setMaximumBlockCount(30)
    w._comment_edit.setFixedHeight(68)
    w._comment_edit.setEnabled(False)
    w._comment_edit.textChanged.connect(w._on_study_comment_changed)
    w._comment_save_btn = QPushButton(tr("orthanc.study_comment_save"))
    w._comment_save_btn.clicked.connect(w._save_study_comment)
    w._comment_save_btn.setEnabled(False)
    w._series_header = QLabel()
    w._series_actions = QWidget()
    series_actions_row = QHBoxLayout(w._series_actions)
    series_actions_row.setContentsMargins(0, 0, 0, 0)
    series_actions_row.setSpacing(6)
    w._series_all_btn = QPushButton(tr("orthanc.select_all_series"))
    w._series_all_btn.clicked.connect(lambda: w._set_all_series_checked(True))
    w._series_none_btn = QPushButton(tr("orthanc.clear_series"))
    w._series_none_btn.clicked.connect(lambda: w._set_all_series_checked(False))
    series_actions_row.addWidget(w._series_all_btn)
    series_actions_row.addWidget(w._series_none_btn)
    series_actions_row.addStretch(1)

    right_panel = QWidget()
    right_layout = QVBoxLayout(right_panel)
    right_layout.setContentsMargins(6, 8, 10, 8)
    right_layout.setSpacing(6)
    right_layout.addWidget(w._patient_label)
    comment_heading = QHBoxLayout()
    comment_heading.addWidget(w._comment_label)
    comment_heading.addStretch(1)
    comment_heading.addWidget(w._comment_save_btn)
    right_layout.addLayout(comment_heading)
    right_layout.addWidget(w._comment_edit)
    w._history_panel = QWidget()
    history_row = QHBoxLayout(w._history_panel)
    history_row.setContentsMargins(0, 0, 0, 0)
    history_row.setSpacing(6)
    w._history_label = QLabel()
    w._history_label.setObjectName("panelHeader")
    history_row.addWidget(w._history_label)
    w._history_chips = QWidget()
    w._history_chips_layout = QHBoxLayout(w._history_chips)
    w._history_chips_layout.setContentsMargins(0, 0, 0, 0)
    w._history_chips_layout.setSpacing(6)
    history_row.addWidget(w._history_chips)
    history_row.addStretch(1)
    w._history_panel.hide()
    right_layout.addWidget(w._history_panel)
    header_row = QHBoxLayout()
    header_row.setSpacing(8)
    header_row.addWidget(w._series_header)
    header_row.addWidget(w._series_actions)
    header_row.addStretch(1)
    right_layout.addLayout(header_row)
    w._series_stack = QStackedWidget()
    w._series_stack.addWidget(w._series_list)
    w._empty_series, w._empty_series_label = make_empty_page(tr("orthanc.empty_series"))
    w._series_stack.addWidget(w._empty_series)
    right_layout.addWidget(w._series_stack, stretch=1)
    return right_panel


def build_ui(w: Any, *, tree_cls: Any) -> None:
    from echo_personal_tool.presentation.dark_theme import get_theme_tokens

    p = get_theme_tokens()

    w._drag_pos = None
    title_bar, w._server_pill, w._transport_pill, _title, w._close_btn = build_pacs_title_bar(w, p, on_close=w.reject)
    w._update_transport_pill()

    search_row = _build_search_row(w)
    period_row = w._build_period_row()
    filter_row = w._build_filter_row()

    left_panel = _build_studies_panel(w, tree_cls)
    right_panel = _build_series_panel(w, tree_cls)

    splitter = QSplitter(Qt.Orientation.Horizontal)
    splitter.addWidget(left_panel)
    splitter.addWidget(right_panel)
    splitter.setStretchFactor(0, 5)
    splitter.setStretchFactor(1, 4)
    splitter.setChildrenCollapsible(False)

    w._summary_label = QLabel()
    w._summary_label.setObjectName("selectionSummary")
    w._summary_label.setWordWrap(True)
    w._status_label = QLabel()
    w._status_label.setWordWrap(True)
    w._status_label.setMinimumWidth(0)
    w._status_label.setMaximumWidth(_STATUS_LABEL_MAX_WIDTH)
    w._status_label.setAlignment(Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignTop)
    w._progress = QProgressBar()
    w._progress.hide()

    actions_row = w._build_download_actions()

    status_row = QHBoxLayout()
    status_row.setContentsMargins(10, 0, 10, 0)
    status_row.setSpacing(10)
    status_row.addWidget(w._status_label, 0, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    status_row.addWidget(w._progress, stretch=1)

    layout = QVBoxLayout(w)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(6)
    for item in (title_bar, search_row, period_row, filter_row):
        if isinstance(item, QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)
    layout.addWidget(splitter, stretch=1)
    layout.addLayout(status_row)
    layout.addLayout(actions_row)
    configure_pacs_tab_order(w)

    w._apply_local_style(p)
    w._install_shortcuts()
    w._update_enrichment_controls()
    w._update_selection_summary()
    w._update_empty_states()
