"""Unit tests for assembling the PACS study browser layout (seam 106).

``presentation.orthanc_dialog.build_ui.build_ui`` constructs the PACS
title bar, search/source/sort/thumbnail row, master–detail study/series
splitter, selection summary and progress/status footer;
``OrthancStudyDialog._build_ui`` delegates to it.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QLabel,
    QLineEdit,
    QProgressBar,
    QSplitter,
)

from echo_personal_tool.presentation.orthanc_dialog.build_ui import (
    build_ui,
    make_empty_page,
)
from echo_personal_tool.presentation.orthanc_study_dialog import (
    CheckableTreeWidget,
    OrthancStudyDialog,
)

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def _build_dialog() -> OrthancStudyDialog:
    with patch.object(QTimer, "singleShot"):
        dlg = OrthancStudyDialog(MagicMock(), MagicMock())
    for timer in dlg.findChildren(QTimer):
        timer.stop()
    return dlg


def test_the_dialog_delegates_building_its_ui(monkeypatch) -> None:
    import echo_personal_tool.presentation.orthanc_study_dialog as dialog_module

    calls: list[tuple[object, object]] = []

    def recorder(target, *, tree_cls):
        calls.append((target, tree_cls))
        return build_ui(target, tree_cls=tree_cls)

    monkeypatch.setattr(dialog_module, "build_ui", recorder)

    dlg = _build_dialog()

    assert calls == [(dlg, CheckableTreeWidget)]


def test_the_built_dialog_exposes_master_detail_panes_and_footer() -> None:
    dlg = _build_dialog()

    assert dlg.findChild(CheckableTreeWidget, "studyList") is not None
    assert dlg.findChild(CheckableTreeWidget, "seriesList") is not None
    assert dlg.findChild(QLabel, "patientBanner") is not None
    assert dlg.findChild(QLabel, "selectionSummary") is not None
    assert dlg.findChild(QSplitter) is not None

    search = dlg.findChild(QLineEdit)
    assert search is not None and search.isClearButtonEnabled()

    thumbs = dlg.findChild(QCheckBox)
    assert thumbs is not None and thumbs.isChecked()

    progress = dlg.findChild(QProgressBar)
    assert progress is not None and progress.isHidden()


def test_make_empty_page_centers_a_wrapped_empty_state_label() -> None:
    page, label = make_empty_page("No studies")

    assert label.parent() is page
    assert label.objectName() == "emptyState"
    assert label.wordWrap() is True
    assert label.text() == "No studies"
