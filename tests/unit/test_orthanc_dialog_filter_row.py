"""Unit tests for building the enrichment filter row (seam 107).

``presentation.orthanc_dialog.filter_row.build_filter_row`` creates the
non-exclusive acquisition-mode chip group, Stress/STE chips and
device/modality combos; ``OrthancStudyDialog._build_filter_row``
delegates to it.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QPushButton, QWidget

from echo_personal_tool.domain.services.study_mode_classifier import MODE_ORDER
from echo_personal_tool.presentation.orthanc_dialog.filter_row import build_filter_row
from echo_personal_tool.presentation.orthanc_study_dialog import OrthancStudyDialog

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


class _FakeHost(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._mode_buttons: dict[str, QPushButton] = {}
        self.filter_changes = 0

    def _on_enrichment_filter_changed(self, *_args: object) -> None:
        self.filter_changes += 1


def test_the_dialog_delegates_building_the_filter_row(monkeypatch) -> None:
    import echo_personal_tool.presentation.orthanc_study_dialog as dialog_module

    calls: list[object] = []

    def recorder(target):
        calls.append(target)
        return build_filter_row(target)

    monkeypatch.setattr(dialog_module, "build_filter_row", recorder)
    with patch.object(QTimer, "singleShot"):
        dlg = OrthancStudyDialog(MagicMock(), MagicMock())
    for timer in dlg.findChildren(QTimer):
        timer.stop()

    assert calls == [dlg]


def test_mode_chips_flags_and_combos_notify_filter_changes() -> None:
    host = _FakeHost()

    row = build_filter_row(host)

    assert row.count() > 0
    assert list(host._mode_buttons) == list(MODE_ORDER)
    assert host._mode_group.exclusive() is False

    host._mode_buttons[MODE_ORDER[0]].setChecked(True)
    host._stress_chip.setChecked(True)
    host._ste_chip.setChecked(True)
    assert host.filter_changes == 3

    modalities = [host._modality_combo.itemData(i) for i in range(host._modality_combo.count())]
    assert modalities == ["", "US", "XA", "SR", "DX", "OT", "RF"]
    host._modality_combo.setCurrentIndex(1)
    assert host.filter_changes == 4
