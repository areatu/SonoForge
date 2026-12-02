"""Building the enrichment filter row (extracted from OrthancStudyDialog).

Creates the acquisition-mode chip group (MODE_ORDER), Stress/STE chips
and device/modality combo boxes backed by the progressive enrichment
scan.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
)

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.services.study_mode_classifier import MODE_ORDER


def build_filter_row(w: Any) -> QHBoxLayout:
    filter_row = QHBoxLayout()
    filter_row.setContentsMargins(10, 6, 10, 0)
    filter_row.setSpacing(6)
    filter_row.addWidget(QLabel(tr("orthanc.filter_modes_label")))
    w._mode_group = QButtonGroup(w)
    w._mode_group.setExclusive(False)
    for mode in MODE_ORDER:
        button = QPushButton(mode)
        button.setCheckable(True)
        button.setObjectName("periodChip")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.toggled.connect(w._on_enrichment_filter_changed)
        w._mode_group.addButton(button)
        w._mode_buttons[mode] = button
        filter_row.addWidget(button)
    w._stress_chip, w._ste_chip = (
        QPushButton(tr("orthanc.filter_stress")),
        QPushButton(tr("orthanc.filter_ste")),
    )
    for chip, tip in (
        (w._stress_chip, "orthanc.filter_stress_tooltip"),
        (w._ste_chip, "orthanc.filter_ste_tooltip"),
    ):
        chip.setCheckable(True)
        chip.setObjectName("periodChip")
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.toggled.connect(w._on_enrichment_filter_changed)
        chip.setToolTip(tr(tip))
        filter_row.addWidget(chip)
    filter_row.addSpacing(10)
    filter_row.addWidget(QLabel(tr("orthanc.filter_device_label")))
    w._device_combo = QComboBox()
    w._device_combo.addItem(tr("orthanc.filter_all"), "")
    w._device_combo.currentIndexChanged.connect(w._on_enrichment_filter_changed)
    w._device_combo.setToolTip(tr("orthanc.filter_device_tooltip"))
    filter_row.addWidget(w._device_combo)
    filter_row.addWidget(QLabel(tr("orthanc.filter_modality_label")))
    w._modality_combo = QComboBox()
    w._modality_combo.addItem(tr("orthanc.filter_all"), "")
    for modality in ("US", "XA", "SR", "DX", "OT", "RF"):
        w._modality_combo.addItem(modality, modality)
    w._modality_combo.currentIndexChanged.connect(w._on_enrichment_filter_changed)
    filter_row.addWidget(w._modality_combo)
    filter_row.addStretch(1)
    return filter_row
