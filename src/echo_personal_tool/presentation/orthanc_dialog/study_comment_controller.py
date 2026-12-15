"""Local study-comment editing for the Orthanc browser dialog."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Callable

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QPlainTextEdit, QPushButton

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.study_comments import load_study_comment, save_study_comment

log = logging.getLogger(__name__)


class StudyCommentController:
    """Explicit local comment saving, kept outside the large browser dialog."""

    def __init__(
        self,
        parent: QObject,
        editor: QPlainTextEdit,
        save_button: QPushButton,
        set_status: Callable[[str], None],
    ) -> None:
        self._editor = editor
        self._save_button = save_button
        self._set_status = set_status
        self._study_uid = ""
        self._loading = False
        self._dirty = False
        self._editor.textChanged.connect(self._on_text_changed)
        self._save_button.clicked.connect(self.save)

    def load(self, study_uid: str) -> None:
        self._study_uid = study_uid
        self._dirty = False
        self._loading = True
        try:
            self._editor.setPlainText(load_study_comment(study_uid))
        except (OSError, sqlite3.Error) as exc:
            log.warning("Could not load local study comment (%s)", type(exc).__name__)
            self._editor.clear()
        finally:
            self._loading = False
        self._save_button.setEnabled(False)
        self._editor.setEnabled(True)

    def save(self) -> None:
        if not self._dirty or not self._study_uid:
            return
        try:
            save_study_comment(self._study_uid, self._editor.toPlainText())
        except (OSError, sqlite3.Error) as exc:
            log.warning("Could not save local study comment (%s)", type(exc).__name__)
            self._set_status(tr("orthanc.study_comment_save_failed"))
            return
        self._dirty = False
        self._save_button.setEnabled(False)

    def _on_text_changed(self) -> None:
        if self._loading or not self._study_uid:
            return
        self._dirty = True
        self._save_button.setEnabled(True)
