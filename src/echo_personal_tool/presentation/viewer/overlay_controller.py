"""Results / tags overlay controllers — QH-3 pilot slice.

Spec §7.1: ResultsOverlayController owns layout/visibility/position and render
projection; it never recomputes clinical results from UI text — the single
projection lives in application/domain (measurement_results_formatter,
provenance_notes).  The controller only decides *where* and *whether* to show
the already-formatted string, exactly like the former ViewerWidget did, so the
QH-0 characterization harness stays green.

Lifecycle (§7.3): each controller is owner-scoped (parent = ViewerWidget),
has an idempotent `dispose()` that disconnects signals, hides widgets and
clears references.  Generation checks prevent stale callbacks from writing
after a source switch (S-02/S-05).

``FrameOverlayController`` and ``DebugOverlayController`` were removed in the
issue 420 follow-up (dead-owner cleanup, 2026-11): `ViewerWidget` never delegated
to them (only constructed + registered for lifecycle counting), while the
calibration-banner/per-frame overlay and the debug diagnostics overlay were
always driven directly by `ViewerWidget._overlay_label` /
`ViewerWidget._debug_overlay_label`. See
docs/reviews/2026-11-05-qh-3-bridge-inventory-ru.md §2 and §5.3.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRect, Qt, QTimer, Signal
from PySide6.QtWidgets import QLabel, QWidget

try:
    from echo_personal_tool.resources.bundled_fonts import FONT_FAMILY_MONO
except ImportError:  # Optional only in lightweight test installations.
    FONT_FAMILY_MONO = "monospace"

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.application.dicom_io import read_interesting_dicom_tag_rows

logger = logging.getLogger(__name__)

from echo_personal_tool.presentation.theme.palettes import (
    OVERLAY_DEFAULT_BORDER,
    OVERLAY_DEFAULT_TEXT,
    OVERLAY_RESULTS_BORDER,
    OVERLAY_RESULTS_TEXT,
)
from echo_personal_tool.presentation.viewer.commands import CommandResult, accepted


def _results_overlay_style(font_size: int, opacity: float = 0.70) -> str:
    alpha = int(max(0.0, min(1.0, opacity)) * 255)
    return (
        f" background-color: rgba(0, 0, 0, {alpha});"
        + f" color: {OVERLAY_RESULTS_TEXT};"
        + " padding: 11px 18px;"
        + f" font-family: '{FONT_FAMILY_MONO}', monospace;"
        + f" border: 2px solid {OVERLAY_RESULTS_BORDER};"
        + " border-radius: 5px;"
        + f" font-size: {font_size}px;"
    )


DEFAULT_RESULTS_OVERLAY_Y_RATIO = 0.5
RESULTS_OVERLAY_EDGE_MARGIN = 8


@dataclass(frozen=True, slots=True)
class OverlayPosition:
    x_ratio: float
    y_ratio: float
    custom: bool = False
    pinned: bool = False


# ── ResultsOverlayController ──────────────────────────────────────────────


class ResultsOverlayController(QObject):
    """Position/visibility controller for the measurement summary box."""

    # Mirrors the ViewerWidget signals so MainWindow can still listen
    position_changed = Signal(float, float)
    clear_requested = Signal()
    hide_requested = Signal()
    reset_position_requested = Signal()
    pin_toggled = Signal(bool)
    parameter_clicked = Signal(str)

    def __init__(
        self,
        label: QLabel,
        graphics_geometry_provider: Callable[[], Any],
        *,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._label = label
        self._graphics_geometry_provider = graphics_geometry_provider
        self._custom_position = False
        self._position_just_restored = False
        self._suppressed = False
        self._cleared = False
        self._hidden_by_user = False

        # Wire the draggable label's own signals (ResultsOverlayLabel adds them;
        # a plain QLabel has none, so each one is looked up by name).
        try:
            for signal_name, mirror in (
                ("position_changed", self.position_changed.emit),
                ("clear_requested", self.clear_requested.emit),
                ("hide_requested", self.hide_requested.emit),
                ("reset_position_requested", self.reset_position_requested.emit),
                ("pin_toggled", self.pin_toggled.emit),
                ("parameter_clicked", self.parameter_clicked.emit),
            ):
                signal = getattr(label, signal_name, None)
                if signal is not None:
                    signal.connect(mirror)
        except (AttributeError, RuntimeError, TypeError) as exc:
            # A plain QLabel has no draggable signals; a deleted Qt wrapper can
            # also reject connection. Keep the controller usable and log safely.
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)

    # -- identity for generation checks (set by ViewerWidget facade) --------
    context: Any = None  # set by owner to current ViewerContext

    # -- style --------------------------------------------------------------

    def apply_style(self, font_size: int, opacity: float) -> None:
        self._label.setStyleSheet(_results_overlay_style(font_size, opacity))

    # -- text ---------------------------------------------------------------

    def set_text(self, text: str, *, suppressed: bool | None = None) -> CommandResult:
        if suppressed is not None:
            self._suppressed = bool(suppressed)
        if self._suppressed:
            self._label.hide()
            return accepted(reason="suppressed")
        if self._hidden_by_user and text.strip():
            # «Скрыть» hides the box, it does not erase it: the text keeps
            # being updated in the background and is shown again as soon as
            # the operator leaves this clip or frame (2026-12-25, item 4).
            # An empty text still erases — «Очистить» has to work from here.
            if text != self._label.text():
                self._label.setText(text)
                self._label.adjustSize()
            self._label.hide()
            return accepted(reason="hidden")
        if self._cleared and text.strip():
            return accepted(reason="cleared_until_next_non_empty")
        self._cleared = False
        just_restored = self._position_just_restored
        self._position_just_restored = False
        if text.strip():
            text_changed = text != self._label.text()
            was_visible = self._label.isVisible()
            if text_changed:
                self._label.setText(text)
                self._label.adjustSize()
            if not was_visible:
                self._label.show()
            self._label.raise_()
            if not just_restored and not self._custom_position and (not was_visible or text_changed):
                self._request_reposition()
            return accepted(reason="shown")
        # A clear/reset must ERASE the box, not only hide it: stale text that
        # survived the hide resurrected on the next append (a fresh "HR: …"
        # line dragged the old values back with it), so neither "Очистить" nor
        # "Сброс" appeared to clear anything (issue #420 follow-up, slice 3).
        self._label.clear()
        self._label.hide()
        return accepted(reason="erased")

    def text(self) -> str:
        return self._label.text()

    def mark_cleared(self) -> None:
        """Flag that the box stays empty until the next non-empty ``set_text``.

        Mirrors :meth:`mark_custom_position`: a bare flag flip with no side
        effect on the label, so a caller can set it before running other
        cleanup and then let the subsequent ``set_text("")`` do the erasing.
        """
        self._cleared = True

    def is_cleared(self) -> bool:
        return self._cleared

    def clear(self) -> CommandResult:
        self.mark_cleared()
        self._label.hide()
        # Keep semantics of ViewerWidget._on_results_overlay_clear
        return accepted(reason="cleared")

    def hide(self) -> CommandResult:
        """«Скрыть»: take the box off the image and keep every measurement.

        Deliberately *not* :meth:`clear` — nothing is erased, no caliper and
        no contour is dropped, and the next clip or frame shows the box
        again with its own results.
        """
        self._hidden_by_user = True
        self._label.hide()
        return accepted(reason="hidden")

    def is_hidden(self) -> bool:
        return self._hidden_by_user

    def reset_hidden(self) -> None:
        """Show the box again on the next clip/frame switch."""
        self._hidden_by_user = False

    def set_suppressed(self, suppressed: bool) -> None:
        self._suppressed = bool(suppressed)
        if self._suppressed:
            self._label.hide()

    def is_suppressed(self) -> bool:
        return self._suppressed

    # -- position -----------------------------------------------------------

    def set_position(self, x_ratio: float, y_ratio: float, *, custom: bool = True) -> CommandResult:
        self._custom_position = bool(custom)
        self._position_just_restored = True
        if custom:
            # ResultsOverlayLabel stores ratios itself
            if hasattr(self._label, "set_position_ratios"):
                self._label.set_position_ratios(x_ratio, y_ratio)
        if self._label.isVisible():
            self._request_reposition()
        return accepted()

    def position(self) -> tuple[float, float]:
        if hasattr(self._label, "position_ratios"):
            rx, ry = self._label.position_ratios()
            return (float(rx), float(ry))
        return (1.0, DEFAULT_RESULTS_OVERLAY_Y_RATIO)

    def reset_to_default(self) -> None:
        self._custom_position = False
        if self._label.isVisible():
            self._request_reposition()

    def reset_cleared(self) -> None:
        """Allow measurements to reappear after a state change (study/frame switch).

        Deliberately leaves the «Скрыть» state alone: hiding is a decision of
        the operator about the image on screen, so it survives the ordinary
        state traffic and is only lifted by :meth:`reset_hidden` when the
        clip or the frame actually changes.
        """
        self._cleared = False

    def is_pinned(self) -> bool:
        # Public seam of ResultsOverlayLabel (`pinned`, issue 327). A plain QLabel has no pin state.
        return bool(getattr(self._label, "pinned", False))

    def custom_position(self) -> bool:
        return self._custom_position

    def mark_custom_position(self) -> None:
        self._custom_position = True

    # -- geometry -----------------------------------------------------------

    def reposition(self, *, reposition_results: bool = False) -> None:
        geo = self._graphics_geometry_provider()
        if geo is None:
            return
        if self._label.isVisible() and reposition_results:
            if self.is_pinned():
                return
            self._reposition_results_label(geo)

    def _request_reposition(self) -> None:
        if not self._label.isVisible():
            return
        if self.is_pinned():
            return
        QTimer.singleShot(0, self._reposition_deferred)

    def _reposition_deferred(self) -> None:
        if self._label.isVisible():
            geo = self._graphics_geometry_provider()
            if geo is not None:
                self._reposition_results_label(geo)

    def _reposition_results_label(self, geo: Any) -> None:
        if geo.width() < 16 or geo.height() < 16:
            return
        self._label.adjustSize()
        rw = self._label.width()
        rh = self._label.height()
        if self._custom_position:
            if hasattr(self._label, "position_ratios"):
                x_ratio, y_ratio = self._label.position_ratios()
                x = geo.x() + int(x_ratio * max(geo.width() - rw, 0))
                y = geo.y() + int(y_ratio * max(geo.height() - rh, 0))
            else:
                x = geo.x() + geo.width() - rw - RESULTS_OVERLAY_EDGE_MARGIN - 28
                y = geo.y() + max(int(geo.height() * DEFAULT_RESULTS_OVERLAY_Y_RATIO) + 19, RESULTS_OVERLAY_EDGE_MARGIN)
        else:
            x = geo.x() + geo.width() - rw - RESULTS_OVERLAY_EDGE_MARGIN - 28
            y = geo.y() + max(int(geo.height() * DEFAULT_RESULTS_OVERLAY_Y_RATIO) + 19, RESULTS_OVERLAY_EDGE_MARGIN)
        x = max(geo.x(), min(x, geo.x() + max(geo.width() - rw, 0)))
        y = max(geo.y(), min(y, geo.y() + max(geo.height() - rh, 0)))
        self._label.move(x, y)
        if self._custom_position and hasattr(self._label, "set_position_ratios"):
            self._label.set_position_ratios(
                (x - geo.x()) / max(geo.width(), 1),
                (y - geo.y()) / max(geo.height(), 1),
            )

    # -- lifecycle ----------------------------------------------------------

    def dispose(self) -> None:
        """Idempotent teardown — break signal cycles and hide the label."""
        import warnings

        try:
            self._label.hide()
        except RuntimeError as exc:
            # Deleted C++ widgets are an expected, already-cleaned lifecycle state.
            log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            for sig in (
                self.position_changed,
                self.clear_requested,
                self.hide_requested,
                self.reset_position_requested,
                self.pin_toggled,
                self.parameter_clicked,
            ):
                try:
                    sig.disconnect()
                except (RuntimeError, TypeError) as exc:
                    log_boundary_failure(logger, "ui.cleanup", exc, code="cleanup", level=logging.DEBUG)


# ── TagsOverlayController ─────────────────────────────────────────────────


class TagsOverlayController(QObject):
    """Single owner of the bottom-left DICOM tags overlay."""

    def __init__(
        self, parent: QWidget, geometry_provider: Callable[[], QRect | None], path_provider: Callable[[], Path | None]
    ) -> None:
        super().__init__(parent)
        self._geometry_provider = geometry_provider
        self._path_provider = path_provider
        self._tags: tuple[str, ...] = ()
        self._label = QLabel(parent)
        self._label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self._label.setStyleSheet(
            f"background-color: rgba(0, 0, 0, 180); color: {OVERLAY_DEFAULT_TEXT}; "
            f"padding: 8px; font-size: 12px; border: 1px solid {OVERLAY_DEFAULT_BORDER};"
        )
        self._label.hide()

    @property
    def label(self) -> QLabel:
        return self._label

    def configure(self, tags: str, font_size: int, opacity: float) -> None:
        self._tags = tuple(tag.strip() for tag in tags.split(",") if tag.strip())
        self._label.setStyleSheet(_results_overlay_style(font_size, opacity))

    def refresh(self) -> None:
        path = self._path_provider()
        if path is None or not self._tags:
            self._label.hide()
            return
        try:
            rows = read_interesting_dicom_tag_rows(path, self._tags)
        except Exception as exc:  # optional, unreadable DICOM header  # noqa: BLE001
            log_boundary_failure(logger, "dicom.annotations", exc, code="invalid", level=logging.DEBUG)
            self._label.hide()
            return
        lines = [f"{row.keyword or row.tag_hex}: {row.value}" for row in rows if row.value]
        if not lines:
            self._label.hide()
            return
        self._label.setText("\n".join(lines))
        self._label.adjustSize()
        self._label.show()
        self.reposition()

    def text(self) -> str:
        return "" if self._label.isHidden() else self._label.text()

    def reposition(self) -> None:
        geo = self._geometry_provider()
        if geo is None or self._label.isHidden():
            return
        self._label.adjustSize()
        self._label.move(geo.x() + 8, geo.y() + geo.height() - self._label.height() - 8)

    def dispose(self) -> None:
        self._label.hide()


__all__ = [
    "ResultsOverlayController",
    "TagsOverlayController",
    "OverlayPosition",
]
