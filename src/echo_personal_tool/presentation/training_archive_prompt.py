"""Non-modal, default-yes training-only review on the image surface."""

from __future__ import annotations

from collections import deque
from typing import Any

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.application import training_archive_runtime
from echo_personal_tool.application.confirmed_material import ConfirmedMaterial, material_for_receipt
from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.training_archive import MeasurementArchiveCapture
from echo_personal_tool.application.user_preferences import gold_export_status
from echo_personal_tool.domain.models.training_archive import ArchiveDecision
from echo_personal_tool.presentation.dark_theme import get_theme_tokens


class TrainingArchivePrompt(QFrame):
    """The sample is already saved. No excludes that exact material only.

    Receipts contain no pixels or patient identity. An unanswered prompt expires
    as Yes; bounded queues cannot retain frames or block clinical tools.

    Two opt-in checkboxes (default off) fan the same confirmation out to the
    separate Auto-view and Gold sinks. Touching a checkbox stops the auto-Yes
    timer, so those sinks are only ever written after an explicit button click.

    The keyboard focus stays on ``frame`` (the image under the prompt): a click
    here hands it over, and closing the prompt never lets Qt pass it on to the
    next widget of the tab chain, which used to be the thumbnail gallery.
    """

    def __init__(
        self,
        parent: QWidget,
        capture: MeasurementArchiveCapture,
        controller: object | None = None,
        *,
        frame: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("trainingArchivePrompt")
        self.frame = frame if frame is not None else parent
        self.setFocusPolicy(Qt.FocusPolicy.WheelFocus)
        self.setFocusProxy(self.frame)
        self.capture = capture
        self.controller = controller
        self.pending: deque[tuple[ArchiveDecision, ConfirmedMaterial | None]] = deque(maxlen=32)
        self.current: ArchiveDecision | None = None
        self.material: ConfirmedMaterial | None = None
        self.extras_done = False
        layout = QVBoxLayout(self)
        self.caption = QLabel()
        self.context = QLabel()
        layout.addWidget(self.caption)
        layout.addWidget(self.context)
        self.auto_view = QCheckBox()
        self.gold = QCheckBox()
        for box in (self.auto_view, self.gold):
            box.toggled.connect(self.timer_stop)
            layout.addWidget(box)
        buttons = QHBoxLayout()
        self.yes = QPushButton()
        self.no = QPushButton()
        self.yes.clicked.connect(self.confirm_yes)
        self.no.clicked.connect(self.reject)
        buttons.addWidget(self.yes)
        buttons.addWidget(self.no)
        layout.addLayout(buttons)
        for control in (self.auto_view, self.gold, self.yes, self.no):
            # Reachable with Tab, but a click falls through to the focus proxy.
            control.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(8000)
        self.timer.timeout.connect(self.accept)
        parent.installEventFilter(self)
        capture.saved = self.offer
        self.destroyed.connect(lambda: setattr(capture, "saved", None))
        self.hide()

    def offer(self, decision: ArchiveDecision) -> None:
        if self.capture.paused:
            return
        # Paired synchronously: ``saved`` fires inside ``confirm_archive``.
        material = training_archive_runtime.in_flight_material(self.controller) if self.controller is not None else None
        # A newer version of this slot supersedes its old prompt.
        self.pending = deque(((d, m) for d, m in self.pending if d.sample_id != decision.sample_id), maxlen=32)
        if self.current is not None and self.current.sample_id == decision.sample_id:
            self.current = None
        self.pending.append((decision, material_for_receipt(material, decision)))
        if self.current is None:
            self.advance()

    def timer_stop(self, *_args: object) -> None:
        self.timer.stop()

    def advance(self) -> None:
        self.timer.stop()
        self.current, self.material = self.pending.popleft() if self.pending else (None, None)
        self.extras_done = False
        if self.current is None or self.capture.paused:
            self.release_focus()
            self.hide()
            return
        self.refresh_extras()
        tokens = get_theme_tokens()
        self.setStyleSheet(
            f"QFrame#trainingArchivePrompt {{ background: {tokens['surface.2']}; "
            f"color: {tokens['text.1']}; border: 1px solid {tokens['line.1']}; border-radius: 6px; }}"
        )
        self.caption.setText(tr("ml.contour_prompt"))
        self.context.setText(
            tr(
                "ml.contour_prompt_context",
                chamber=self.current.chamber,
                phase=self.current.phase,
                frame=self.current.frame_index + 1,
            )
        )
        self.yes.setText(tr("ml.contour_yes"))
        self.no.setText(tr("ml.contour_no"))
        self.no.setToolTip(tr("ml.contour_no_tip"))
        self.setToolTip(tr("ml.contour_default_yes"))
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self.timer.start()

    def release_focus(self) -> None:
        """Return a focus held by one of the controls to the image.

        A focus that is somewhere else (the timer may fire while the user types
        in a search field) is left alone.
        """
        focused = QApplication.focusWidget()
        if focused is not None and self.isAncestorOf(focused):
            self.frame.setFocus(Qt.FocusReason.OtherFocusReason)

    def refresh_extras(self) -> None:
        """Reset both opt-in boxes to unchecked and reflect each sink's gate."""
        material = self.material
        for box in (self.auto_view, self.gold):
            box.blockSignals(True)
            box.setChecked(False)
            box.blockSignals(False)
        ready = material is not None and material.auto_view_ready
        self.auto_view.setText(tr("ml.save_auto_view", view=material.view if ready and material else "—"))
        self.auto_view.setEnabled(ready)
        self.auto_view.setToolTip("" if ready else tr("ml.save_auto_view_unavailable"))
        self.gold.setText(tr("ml.save_gold"))
        if material is None:
            gold_ok, reason = False, "ml.save_gold_unavailable"
        elif material.media_format != "dicom":
            gold_ok, reason = False, "ml.save_gold_dicom_only"
        else:
            gold_ok, reason = gold_export_status()
        self.gold.setEnabled(gold_ok)
        self.gold.setToolTip("" if gold_ok else tr(reason))
        has_material = material is not None
        self.auto_view.setVisible(has_material)
        self.gold.setVisible(has_material)

    def export_extras(self) -> None:
        """Write the checked optional sinks once per receipt; never the archive."""
        if self.extras_done or self.current is None or self.material is None or self.controller is None:
            return
        self.extras_done = True
        notify = getattr(getattr(self.controller, "status_message", None), "emit", None)
        if self.auto_view.isEnabled() and self.auto_view.isChecked():
            saved = training_archive_runtime.export_auto_view(self.controller, self.material)
            if callable(notify):
                key = "ml.auto_view_saved" if saved is not None else "ml.auto_view_failed"
                notify(tr(key, view=self.material.view))
        if self.gold.isEnabled() and self.gold.isChecked():
            done = training_archive_runtime.export_gold(
                self.controller, self.material, chamber=self.current.chamber, phase=self.current.phase
            )
            if not done and callable(notify):
                notify(tr("ml.gold_clip_changed"))

    def confirm_yes(self) -> None:
        self.export_extras()
        self.accept()

    def accept(self) -> None:
        self.advance()

    def reject(self) -> None:
        if self.current is None:
            return
        # Separate sinks: "No" opts out of the training archive only.
        self.export_extras()
        if not self.capture.reject(self.current):
            self.context.setText(tr("ml.contour_reject_failed"))
            self.timer.stop()  # allow retry; do not claim exclusion on failed I/O
            return
        self.advance()

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is not None:
            self.move(max(8, (parent.width() - self.width()) // 2), 12)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.reposition()
        return False


def install_training_archive_prompt(window: Any) -> None:
    from echo_personal_tool.application.composition import services_of

    services = services_of(window._controller)
    capture = services.training_archive if services is not None else None
    if capture is not None and window._viewer.findChild(TrainingArchivePrompt) is None:
        TrainingArchivePrompt(window._viewer, capture, window._controller, frame=window._viewer._graphics)
