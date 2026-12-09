"""Dialog asking whether an export covers the whole clip or a frame range.

Exporting a clip (MP4 or DICOM) first asks this question: the whole file, or
consecutive frames «from … to …» (1-based, inclusive).  ``frame_range()``
returns ``None`` for the whole file or a 0-based inclusive ``(start, end)``
range the export workers slice with.
"""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.styled_dialogs import localize_dialog_button_box


class FrameRangeExportDialog(QDialog):
    """«Whole file or consecutive frames?» before an MP4/DICOM export.

    Offers the two export switches that belong to the *file*, not to its
    destination: de-identification (always on by default) and burning the
    measurement layer into the image (off by default — a burned-in layer cannot
    be edited back out of the file).
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        total_frames: int,
        offer_burn_in: bool = True,
        default_burn_in: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("export_range.title"))
        self._total = max(1, int(total_frames))

        self._whole_radio = QRadioButton(tr("export_range.whole"), self)
        self._range_radio = QRadioButton(tr("export_range.range"), self)
        self._whole_radio.setChecked(True)

        self._from_spin = QSpinBox(self)
        self._from_spin.setRange(1, self._total)
        self._from_spin.setValue(1)
        self._to_spin = QSpinBox(self)
        self._to_spin.setRange(1, self._total)
        self._to_spin.setValue(self._total)
        self._from_spin.valueChanged.connect(self._keep_range_ordered)
        self._to_spin.valueChanged.connect(self._keep_range_ordered)

        range_form = QFormLayout()
        range_form.addRow(tr("export_range.from"), self._from_spin)
        range_form.addRow(tr("export_range.to"), self._to_spin)

        header = QLabel(tr("export_range.header", total=self._total), self)
        header.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self)
        localize_dialog_button_box(buttons)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(8)
        layout.addWidget(header)
        layout.addWidget(self._whole_radio)
        layout.addWidget(self._range_radio)
        range_row = QHBoxLayout()
        range_row.addLayout(range_form)
        layout.addLayout(range_row)
        self._anonymize = QCheckBox(tr("export_range.anonymize"), self)
        self._anonymize.setChecked(True)
        self._anonymize.setToolTip(tr("export_range.anonymize_hint"))
        layout.addWidget(self._anonymize)
        warning = QLabel(tr("export_range.anonymize_hint"), self)
        warning.setWordWrap(True)
        layout.addWidget(warning)
        self._burn_in: QCheckBox | None = None
        if offer_burn_in:
            self._burn_in = QCheckBox(tr("export_range.burn_in"), self)
            self._burn_in.setChecked(bool(default_burn_in))
            self._burn_in.setToolTip(tr("export_range.burn_in_hint"))
            layout.addWidget(self._burn_in)
            burn_in_hint = QLabel(tr("export_range.burn_in_hint"), self)
            burn_in_hint.setWordWrap(True)
            layout.addWidget(burn_in_hint)
        layout.addWidget(buttons)

        self._range_radio.toggled.connect(self._update_enabled)
        self._update_enabled()

    def _keep_range_ordered(self) -> None:
        if self._from_spin.value() > self._to_spin.value():
            self._to_spin.setValue(self._from_spin.value())

    def _update_enabled(self) -> None:
        enabled = self._range_radio.isChecked()
        self._from_spin.setEnabled(enabled)
        self._to_spin.setEnabled(enabled)

    def anonymize(self) -> bool:
        return self._anonymize.isChecked()

    def burn_in(self) -> bool:
        """Whether the measurement layer is burned into the exported frames."""
        return self._burn_in is not None and self._burn_in.isChecked()

    def frame_range(self) -> tuple[int, int] | None:
        """0-based inclusive frame range, or ``None`` for the whole file."""
        if not self._range_radio.isChecked():
            return None
        start = max(0, self._from_spin.value() - 1)
        end = min(self._total - 1, self._to_spin.value() - 1)
        return (start, end)


@dataclass(frozen=True)
class FrameExportChoice:
    """What the export dialog answered, in the one shape the callers read.

    ``frame_range`` is 0-based inclusive, or ``None`` for the whole file.
    """

    frame_range: tuple[int, int] | None
    anonymize: bool
    burn_in: bool


def parse_frame_export_answer(answer: object) -> FrameExportChoice | None:
    """Read a :meth:`_ask_frame_range` answer, or ``None`` when it was declined.

    The asker returns a :class:`FrameExportChoice`; the older ``(range,
    anonymize)`` tuple, a bare range and a bare ``None`` are still accepted
    because tests and third-party call sites build them by hand — plain ``None``
    means «the whole file», as it did before the switch existed.  Only an
    explicit ``False`` is a refusal, and then the export stops.
    """
    if isinstance(answer, bool):
        return None if answer is False else FrameExportChoice(None, True, False)
    if isinstance(answer, FrameExportChoice):
        return answer
    if isinstance(answer, tuple) and len(answer) == 3 and isinstance(answer[1], bool):
        frame_range, anonymize, burn_in = answer
        return FrameExportChoice(frame_range, bool(anonymize), bool(burn_in))
    if isinstance(answer, tuple) and len(answer) == 2 and isinstance(answer[1], bool):
        frame_range, anonymize = answer
        return FrameExportChoice(frame_range, bool(anonymize), False)
    # A bare range: ``(0, 4)`` — or nothing at all, which used to mean the whole
    # file before the switch existed.
    frame_range = answer if isinstance(answer, tuple) else None
    return FrameExportChoice(frame_range, True, False)
