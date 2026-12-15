from __future__ import annotations

from PySide6.QtWidgets import QDialog, QPlainTextEdit, QPushButton

from echo_personal_tool.presentation.orthanc_dialog import study_comment_controller as comments


def test_loads_comment_without_marking_editor_dirty(qtbot, monkeypatch) -> None:
    host = QDialog()
    editor = QPlainTextEdit(host)
    save_button = QPushButton(host)
    qtbot.addWidget(host)
    monkeypatch.setattr(comments, "load_study_comment", lambda uid: f"note for {uid}")
    saved: list[tuple[str, str]] = []
    monkeypatch.setattr(comments, "save_study_comment", lambda uid, text: saved.append((uid, text)))

    controller = comments.StudyCommentController(host, editor, save_button, lambda _message: None)
    controller.load("1.2.3")

    assert editor.toPlainText() == "note for 1.2.3"
    assert not save_button.isEnabled()
    controller.save()
    assert saved == []


def test_changed_comment_is_saved_and_button_resets(qtbot, monkeypatch) -> None:
    host = QDialog()
    editor = QPlainTextEdit(host)
    save_button = QPushButton(host)
    qtbot.addWidget(host)
    monkeypatch.setattr(comments, "load_study_comment", lambda _uid: "")
    saved: list[tuple[str, str]] = []
    monkeypatch.setattr(comments, "save_study_comment", lambda uid, text: saved.append((uid, text)))

    controller = comments.StudyCommentController(host, editor, save_button, lambda _message: None)
    controller.load("1.2.3")
    editor.setPlainText("reviewed images")
    qtbot.wait(600)  # typing alone must not auto-save and disable the explicit Save action

    assert save_button.isEnabled()
    assert saved == []
    controller.save()
    assert saved == [("1.2.3", "reviewed images")]
    assert not save_button.isEnabled()
