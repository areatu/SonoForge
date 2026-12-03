"""Source-first welcome layout. The study-browser feed is not a visible UI.

Keep the old page API while its history consumers migrate: only folder history
is presented. No anonymous study rows, detail pane, or Continue action appear.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPoint, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.dark_theme import get_theme_tokens

MAX_VISIBLE_FOLDERS = 6


class FolderDelegate(QStyledItemDelegate):
    """A recognizable folder name, with a secondary middle-elided path."""

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> None:
        styled = QStyleOptionViewItem(option)
        self.initStyleOption(styled, index)
        name, _, path = str(index.data(Qt.ItemDataRole.DisplayRole) or "").partition("\n")
        styled.text = ""
        painter.save()
        style = option.widget.style() if option.widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, styled, painter, option.widget)
        painter.restore()
        painter.save()
        tokens = get_theme_tokens()
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        metrics = option.fontMetrics
        box = option.rect.adjusted(8, 6, -8, -6)
        line = metrics.lineSpacing()
        painter.setFont(option.font)
        painter.setPen(QColor(tokens["text.selected" if selected else "text.1"]))
        painter.drawText(
            QPoint(box.x(), box.y() + metrics.ascent()),
            metrics.elidedText(name, Qt.TextElideMode.ElideRight, box.width()),
        )
        painter.setPen(QColor(tokens["text.selected" if selected else "text.2"]))
        painter.drawText(
            QPoint(box.x(), box.y() + line + metrics.ascent()),
            metrics.elidedText(path, Qt.TextElideMode.ElideMiddle, box.width()),
        )
        painter.restore()


def build_compact_welcome(page: Any, root: QVBoxLayout) -> None:
    """Rehome useful controls, leaving the compatibility browser hidden."""
    while root.count():
        item = root.takeAt(0)
        widget = item.widget() if item is not None else None
        if widget is not None:
            widget.hide()
    scroll = QScrollArea(page)
    scroll.setObjectName("welcomeScroll")
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QScrollArea.Shape.NoFrame)
    host = QWidget()
    outer = QVBoxLayout(host)
    outer.setContentsMargins(24, 24, 24, 24)
    outer.addStretch(2)
    content = QWidget()
    content.setObjectName("welcomeContent")
    content.setMaximumWidth(680)
    column = QVBoxLayout(content)
    column.setContentsMargins(0, 0, 0, 0)
    column.setSpacing(16)
    brand = QLabel("SonoForge")
    brand.setObjectName("welcomeBrand")
    brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
    column.addWidget(brand)
    page._welcome_subtitle = QLabel()
    page._welcome_subtitle.setObjectName("welcomeSubtitle")
    page._welcome_subtitle.setWordWrap(True)
    page._welcome_subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
    column.addWidget(page._welcome_subtitle)
    actions = QHBoxLayout()
    for button in (page.open_folder_button, page.load_server_button):
        button.setMinimumHeight(46)
        actions.addWidget(button)
    column.addLayout(actions)
    page._welcome_drop = QLabel()
    page._welcome_drop.setObjectName("welcomeDrop")
    page._welcome_drop.setAlignment(Qt.AlignmentFlag.AlignCenter)
    page._welcome_drop.setWordWrap(True)
    column.addWidget(page._welcome_drop)
    column.addSpacing(8)
    column.addWidget(page._places_card)
    page._places_card.show()
    page._places_list.setItemDelegate(FolderDelegate(page._places_list))
    page._places_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    page._places_list.customContextMenuRequested.connect(lambda pos: folder_menu(page, pos))
    page._welcome_all = QPushButton()
    page._welcome_all.setObjectName("welcomeAllFolders")
    page._welcome_all.setProperty("startPageRole", "link")
    page._welcome_all.setCheckable(True)
    page._welcome_all.toggled.connect(lambda _checked: page.refresh_recent_places())
    column.addWidget(page._welcome_all, alignment=Qt.AlignmentFlag.AlignLeft)
    links = QHBoxLayout()
    links.addStretch()
    for button in (page.references_button, page.documents_button, page.help_button):
        links.addWidget(button)
    links.addStretch()
    column.addLayout(links)
    outer.addWidget(content, alignment=Qt.AlignmentFlag.AlignHCenter)
    outer.addStretch(3)
    scroll.setWidget(host)
    root.addWidget(scroll, 1)
    footer = QHBoxLayout()
    footer.setContentsMargins(20, 8, 20, 12)
    page._welcome_language = QToolButton()
    page._welcome_theme = QToolButton()
    for button, combo in ((page._welcome_language, page._language_combo), (page._welcome_theme, page._theme_combo)):
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(button)
        for index in range(combo.count()):
            action = menu.addAction(combo.itemText(index))
            action.triggered.connect(lambda _checked=False, i=index, c=combo: c.setCurrentIndex(i))
        button.setMenu(menu)
        footer.addWidget(button)
    footer.addStretch()
    page.settings_button.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    footer.addWidget(page.settings_button)
    root.addLayout(footer)
    help_menu = QMenu(page.help_button)
    page._welcome_feedback_action = help_menu.addAction(tr("start_page.feedback"))
    page._welcome_feedback_action.triggered.connect(page.feedback_requested.emit)
    page.help_button.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
    page.help_button.customContextMenuRequested.connect(lambda pos: help_menu.exec(page.help_button.mapToGlobal(pos)))
    page._welcome_help_menu = help_menu
    page.help_button.setMenu(help_menu)
    guide = help_menu.addAction(tr("start_page.help"))
    help_menu.insertAction(page._welcome_feedback_action, guide)
    guide.triggered.connect(page.help_requested.emit)


def refresh_compact_text(page: Any) -> None:
    if not hasattr(page, "_welcome_all"):
        return
    page._welcome_subtitle.setText(tr("welcome.subtitle"))
    page._welcome_drop.setText(tr("start_page.drop_hint"))
    page._welcome_all.setText(tr("welcome.fewer" if page._welcome_all.isChecked() else "welcome.all_folders"))
    for button, combo in ((page._welcome_language, page._language_combo), (page._welcome_theme, page._theme_combo)):
        button.setText(combo.currentText())
        for index, action in enumerate(button.menu().actions()):
            action.setText(combo.itemText(index))
    page._welcome_help_menu.actions()[0].setText(tr("start_page.help"))
    page._welcome_feedback_action.setText(tr("start_page.feedback"))
    page._welcome_feedback_action.setVisible(page._show_private_sections)


def folder_menu(page: Any, pos: Any) -> None:
    item = page._places_list.itemAt(pos)
    if item is None:
        return
    path = str(item.data(Qt.ItemDataRole.UserRole))
    menu = QMenu(page)
    remove = menu.addAction(tr("welcome.remove_folder"))
    location = menu.addAction(tr("welcome.open_location"))
    selected = menu.exec(page._places_list.viewport().mapToGlobal(pos))
    if selected is remove:
        page._recent_store.remove(path)
        page.refresh_recent_places()
    elif selected is location:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))
