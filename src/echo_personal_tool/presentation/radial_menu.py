"""Radial tool menu of the viewer (TP-6, spec §4.4, Q-09).

A marking menu: hold the right button on an idle frame and the wheel of
eight sectors appears after :data:`SHOW_DELAY_MS`; a jerk of at least
:data:`JERK_PX` towards a sector picks it without showing the wheel; a quick
click without a jerk falls back to the legacy context menu of the viewer.

Geometry is one contract for the wheel and the gesture: sector *i* covers the
direction ``-90° + i·45°`` measured on the screen (0° is «right», angles grow
clockwise), so sector 0 is straight up, 2 right, 4 down and 6 left.  The wheel
paint iterates the same table.
The wheel itself is dumb geometry — :class:`RadialMenuController` owns the
gesture and the window owns the controller, so ``ViewerWidget`` keeps no
gesture state of its own (the QH-3 rule).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFont,
    QFontMetricsF,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from echo_personal_tool.application.localization import tr

#: Hold time after which the wheel appears.
SHOW_DELAY_MS = 250
#: Minimum travel of the right button that selects a sector without the wheel.
JERK_PX = 24.0
#: Sectors drawn on the wheel: seven tools plus the fixed «Ещё…».
TOTAL_SECTORS = 8
#: Radii of the wheel: the centre disc is the Esc target.
INNER_RADIUS = 44
#: Outer radius: spacious annular band so wrapped multi-word tool names fit cleanly.
OUTER_RADIUS = 154
#: Transparent margin around the ring so the soft outer glow never clips.
WHEEL_MARGIN = 24
#:Angular seam gap (degrees) between adjacent annular cells.
SECTOR_GAP_DEG = 1.4
#: Maximum chord width and vertical slot height for a sector label.
SECTOR_LABEL_MAX_WIDTH = 74.0
SECTOR_LABEL_MAX_HEIGHT = 44.0
SECTOR_LABEL_MAX_LINES = 3
#: Id of the fixed sector that opens the radial-menu customization dialog (or fallback).
MORE_ID = "more"


def sector_at(dx: float, dy: float) -> int:
    """The sector index (0 = top, clockwise) a vector points at."""
    angle = math.degrees(math.atan2(dy, dx))
    return round(((angle + 90.0) % 360.0) / (360.0 / TOTAL_SECTORS)) % TOTAL_SECTORS


def sector_center_angle(index: int) -> float:
    """Direction of sector *index* in screen degrees (0 = right, clockwise).

    The single source of both the paint and the hit test: sector 0 is up
    (−90°), every next one is one step clockwise.
    """
    return -90.0 + index * (360.0 / TOTAL_SECTORS)


def sector_span_angle() -> float:
    """Angular width of one sector, in degrees."""
    return 360.0 / TOTAL_SECTORS


def _split_breakable_tokens(line: str) -> list[str]:
    """Split *line* into tokens while allowing clean breaks after ``-`` and ``/``."""
    tokens: list[str] = []
    for raw_word in line.split():
        start = 0
        for idx, ch in enumerate(raw_word):
            if ch in "-/" and 0 < idx < len(raw_word) - 1:
                tokens.append(raw_word[start : idx + 1])
                start = idx + 1
        if start < len(raw_word):
            tokens.append(raw_word[start:])
    return tokens


def _hyphenate_wide_word(word: str, metrics: QFontMetricsF, max_width: float) -> list[str]:
    """Break a single long token across hyphenated pieces that each fit *max_width*."""
    if metrics.horizontalAdvance(word) <= max_width or len(word) <= 4:
        return [word]
    parts: list[str] = []
    remaining = word
    while len(remaining) > 4 and metrics.horizontalAdvance(remaining) > max_width:
        best_cut = 0
        for cut in range(3, len(remaining) - 1):
            candidate = f"{remaining[:cut]}-"
            if metrics.horizontalAdvance(candidate) <= max_width:
                best_cut = cut
            else:
                break
        if best_cut == 0:
            # Even 3 chars + hyphen is tight: cut at minimum progress.
            best_cut = max(2, min(len(remaining) - 2, 4))
        parts.append(f"{remaining[:best_cut]}-")
        remaining = remaining[best_cut:]
    if remaining:
        parts.append(remaining)
    return parts


def _wrap_for_metrics(text: str, metrics: QFontMetricsF, max_width: float) -> list[str]:
    paragraphs = [part.strip() for part in text.replace(" · ", "\n").splitlines() if part.strip()]
    if not paragraphs:
        return [text.strip()]
    lines: list[str] = []
    for para in paragraphs:
        pieces: list[str] = []
        for token in _split_breakable_tokens(para):
            pieces.extend(_hyphenate_wide_word(token, metrics, max_width))
        current = ""
        for piece in pieces:
            if not current:
                current = piece
                continue
            joiner = (
                "" if current.endswith("-") else (" " if not current.endswith("/") or current.endswith(" /") else "")
            )
            candidate = f"{current}{joiner}{piece}"
            if metrics.horizontalAdvance(candidate) <= max_width:
                current = candidate
            else:
                lines.append(current)
                current = piece
        if current:
            lines.append(current)
    return lines


def format_sector_label(
    caption: str,
    base_font: QFont,
    *,
    hovered: bool = False,
    max_width: float = SECTOR_LABEL_MAX_WIDTH,
    max_lines: int = SECTOR_LABEL_MAX_LINES,
) -> tuple[QFont, tuple[str, ...]]:
    """Choose a crisp font size and wrapped lines so *caption* fits inside one sector."""
    cleaned = " ".join((caption or "").strip().split())
    if not cleaned:
        font = QFont(base_font)
        font.setPixelSize(12)
        return font, ("",)

    weight = QFont.Weight.DemiBold if hovered else QFont.Weight.Medium
    chosen_font = QFont(base_font)
    chosen_lines: list[str] = [cleaned]
    for px in (12, 11, 10, 9):
        candidate_font = QFont(base_font)
        candidate_font.setPixelSize(px)
        candidate_font.setWeight(weight)
        metrics = QFontMetricsF(candidate_font)
        wrapped = _wrap_for_metrics(cleaned, metrics, max_width)
        widest = max((metrics.horizontalAdvance(line) for line in wrapped), default=0.0)
        chosen_font = candidate_font
        chosen_lines = wrapped
        if len(wrapped) <= max_lines and widest <= max_width + 0.5:
            return chosen_font, tuple(chosen_lines)

    metrics = QFontMetricsF(chosen_font)
    if len(chosen_lines) > max_lines:
        head = chosen_lines[: max_lines - 1]
        tail_raw = " ".join(chosen_lines[max_lines - 1 :])
        head.append(metrics.elidedText(tail_raw, Qt.TextElideMode.ElideRight, max_width))
        chosen_lines = head
    return chosen_font, tuple(chosen_lines)


def _annular_sector_path(
    center: QPointF,
    inner_r: float,
    outer_r: float,
    qt_start_deg: float,
    qt_span_deg: float,
) -> QPainterPath:
    """Closed annular wedge between *inner_r* and *outer_r* in Qt degrees (CCW)."""
    outer_rect = QRectF(center.x() - outer_r, center.y() - outer_r, 2.0 * outer_r, 2.0 * outer_r)
    inner_rect = QRectF(center.x() - inner_r, center.y() - inner_r, 2.0 * inner_r, 2.0 * inner_r)
    path = QPainterPath()
    path.arcMoveTo(outer_rect, qt_start_deg)
    path.arcTo(outer_rect, qt_start_deg, qt_span_deg)
    path.arcTo(inner_rect, qt_start_deg + qt_span_deg, -qt_span_deg)
    path.closeSubpath()
    return path


class RadialMenu(QWidget):
    """The wheel: seven tool sectors, «Ещё…» and the centre «Esc»."""

    sector_chosen = Signal(str)  # tool id or MORE_ID
    dismissed = Signal()

    def __init__(self, center: QPointF, sectors: Sequence[tuple[str, str]], parent=None) -> None:
        super().__init__(parent)
        configured = [(tool_id, caption) for tool_id, caption in sectors if tool_id][: TOTAL_SECTORS - 1]
        empty = (TOTAL_SECTORS - 1) - len(configured)
        self._sectors = tuple(configured) + ((MORE_ID, "…"),) * empty
        self._hover = -1
        self._resolved = False
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        side = 2 * (OUTER_RADIUS + WHEEL_MARGIN)
        self._center_in_window = QPointF(side / 2.0, side / 2.0)
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setFixedSize(side, side)
        self.move(
            int(round(center.x() - self._center_in_window.x())),
            int(round(center.y() - self._center_in_window.y())),
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._cursor_timer = QTimer(self)
        self._cursor_timer.setInterval(16)
        self._cursor_timer.timeout.connect(self.follow_cursor)

    def sector_ids(self) -> tuple[str, ...]:
        """The tool ids in wheel order, ending with the fixed «Ещё…»."""
        return tuple(tool_id for tool_id, _ in self._sectors) + (MORE_ID,)

    def select_sector(self, index: int) -> None:
        """Resolve the wheel on a sector (used by the mouse handler and tests)."""
        if self._resolved:
            return
        self._resolved = True
        if 0 <= index < len(self._sectors):
            self.sector_chosen.emit(self._sectors[index][0])
        elif index == len(self._sectors):
            self.sector_chosen.emit(MORE_ID)
        else:
            self.dismissed.emit()
        self.close()

    def showEvent(self, event) -> None:  # noqa: N802 - Qt override
        super().showEvent(event)
        QTimer.singleShot(0, self._start_following)

    def hideEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._cursor_timer.stop()
        super().hideEvent(event)

    def _start_following(self) -> None:
        if self.isVisible():
            self._cursor_timer.start()
            self.follow_cursor()

    def follow_cursor(self) -> None:
        """Highlight the sector the *real* cursor points at."""
        self.set_pointer(self.to_local(QCursor.pos()))

    def to_local(self, global_pos: QPointF) -> QPointF:
        """A global point in this popup's coordinates (``mapFromGlobal`` yields ``QPoint``)."""
        local = self.mapFromGlobal(QPointF(global_pos).toPoint())
        return QPointF(float(local.x()), float(local.y()))

    def set_pointer(self, local_pos: QPointF) -> None:
        """Highlight one window-local point; the tests and ``follow_cursor`` use it."""
        index = self._index_at(local_pos)
        if index != self._hover:
            self._hover = index
            self.update()

    def cursor_index(self) -> int:
        """The sector under the real cursor (−1 for the hub or outside)."""
        return self._index_at(self.to_local(QCursor.pos()))

    def dismiss(self) -> None:
        if not self._resolved:
            self._resolved = True
            self.dismissed.emit()
        self.close()

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        if not self._resolved:
            self._resolved = True
            self.dismissed.emit()
        super().closeEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.set_pointer(event.position())

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        self.release_at(event.position(), button=event.button())

    def release_at(self, local_pos: QPointF, *, button: Qt.MouseButton | None = None) -> None:
        """Resolve the wheel on a release at *local_pos* (mouse handler and controller)."""
        if button is not None and button not in (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton):
            return
        index = self._index_at(local_pos)
        if index < 0:
            self.set_pointer(local_pos)
            self.dismiss()
            return
        self.set_pointer(local_pos)
        self.select_sector(index)

    def _index_at(self, pos: QPointF) -> int:
        """Sector index under a window-local point; the centre disc is −1."""
        delta = pos - self._center_in_window
        if math.hypot(delta.x(), delta.y()) < INNER_RADIUS:
            return -1
        return sector_at(delta.x(), delta.y())

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        del event
        from echo_personal_tool.presentation.dark_theme import get_theme_tokens

        tokens = get_theme_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        center = self._center_in_window
        span = sector_span_angle()
        more = tr("radial.more")
        labels = ["…" if tool_id == MORE_ID else caption for tool_id, caption in self._sectors]
        labels.append(more)

        # 1. Soft ambient outer glow around the wheel perimeter.
        glow_outer = float(OUTER_RADIUS + WHEEL_MARGIN - 2)
        ambient_glow = QRadialGradient(center, glow_outer)
        ring_stop = max(0.0, (OUTER_RADIUS - 4.0) / glow_outer)
        mid_stop = min(1.0, (OUTER_RADIUS + 8.0) / glow_outer)
        ambient_glow.setColorAt(0.0, _with_alpha(tokens["surface.0"], 0))
        ambient_glow.setColorAt(ring_stop, _with_alpha(tokens["accent"], 52))
        ambient_glow.setColorAt(mid_stop, _with_alpha(tokens["accent"], 22))
        ambient_glow.setColorAt(1.0, _with_alpha(tokens["accent"], 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ambient_glow)
        painter.drawEllipse(center, glow_outer, glow_outer)

        # Soft organic outer bloom behind the hovered sector (no hard radial cut).
        if 0 <= self._hover < TOTAL_SECTORS:
            hover_rad = math.radians(sector_center_angle(self._hover))
            bloom_center = QPointF(
                center.x() + math.cos(hover_rad) * (OUTER_RADIUS - 22.0),
                center.y() + math.sin(hover_rad) * (OUTER_RADIUS - 22.0),
            )
            bloom_radius = 44.0
            hover_glow = QRadialGradient(bloom_center, bloom_radius)
            hover_glow.setColorAt(0.0, _with_alpha(tokens["accent"], 115))
            hover_glow.setColorAt(0.55, _with_alpha(tokens["accent"], 48))
            hover_glow.setColorAt(1.0, _with_alpha(tokens["accent"], 0))
            painter.setBrush(hover_glow)
            painter.drawEllipse(bloom_center, bloom_radius, bloom_radius)

        # 2. Annular backing ring so cell gaps read against a subtle dark rim.
        backing_path = _annular_sector_path(center, INNER_RADIUS - 1.5, OUTER_RADIUS + 1.5, 0.0, 360.0)
        painter.setBrush(_with_alpha(tokens["surface.0"], 215))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(backing_path)

        cell_border = _with_alpha(tokens.get("line.2", tokens["text.3"]), 175)
        hover_border = _with_alpha(tokens["accent.on"], 220)
        text_colour = QColor(tokens["text.1"])
        muted_text = QColor(tokens["text.2"])
        hover_text = QColor(tokens["accent.on"])
        base_font = QFont(painter.font())

        # 3. Eight individual annular cells with crisp borders & wrapped labels.
        cell_inner = float(INNER_RADIUS + 2.0)
        cell_outer = float(OUTER_RADIUS - 2.0)
        cell_span = span - SECTOR_GAP_DEG

        for index in range(TOTAL_SECTORS):
            qt_center = -sector_center_angle(index)
            hovered = index == self._hover
            is_more = index == TOTAL_SECTORS - 1
            cell_path = _annular_sector_path(
                center,
                cell_inner,
                cell_outer,
                qt_center - cell_span / 2.0,
                cell_span,
            )

            cell_grad = QRadialGradient(center, cell_outer)
            inner_ratio = cell_inner / cell_outer
            if hovered:
                cell_grad.setColorAt(inner_ratio, _with_alpha(tokens["accent"], 238))
                cell_grad.setColorAt(1.0, _with_alpha(tokens["accent"], 204))
            elif is_more:
                cell_grad.setColorAt(inner_ratio, _with_alpha(tokens.get("surface.3", tokens["surface.2"]), 244))
                cell_grad.setColorAt(1.0, _with_alpha(tokens["surface.2"], 240))
            else:
                cell_grad.setColorAt(inner_ratio, _with_alpha(tokens["surface.2"], 244))
                cell_grad.setColorAt(1.0, _with_alpha(tokens["surface.1"], 242))

            painter.setBrush(cell_grad)
            painter.setPen(QPen(hover_border if hovered else cell_border, 1.5 if hovered else 1.1))
            painter.drawPath(cell_path)

            # Wrapped, auto-fitted label centred in the cell (slightly further out for 3-line labels).
            slot_font, lines = format_sector_label(labels[index], base_font, hovered=hovered)
            effective_radius = INNER_RADIUS + (OUTER_RADIUS - INNER_RADIUS) * (0.60 if len(lines) >= 3 else 0.56)
            screen_angle = math.radians(sector_center_angle(index))
            cx = center.x() + math.cos(screen_angle) * effective_radius
            cy = center.y() + math.sin(screen_angle) * effective_radius
            painter.setFont(slot_font)
            metrics = QFontMetricsF(slot_font)
            line_h = metrics.height()
            total_h = line_h * len(lines)
            painter.setPen(hover_text if hovered else (muted_text if labels[index] == "…" else text_colour))
            start_y = cy - total_h / 2.0
            for line_idx, line_text in enumerate(lines):
                line_rect = QRectF(
                    cx - (SECTOR_LABEL_MAX_WIDTH + 6.0) / 2.0,
                    start_y + line_idx * line_h,
                    SECTOR_LABEL_MAX_WIDTH + 6.0,
                    line_h + 1.0,
                )
                painter.drawText(line_rect, Qt.AlignmentFlag.AlignCenter, line_text)

        # 4. Crisp luminous outer rim and inner hub ring.
        outer_rim = QRectF(
            center.x() - OUTER_RADIUS,
            center.y() - OUTER_RADIUS,
            2.0 * OUTER_RADIUS,
            2.0 * OUTER_RADIUS,
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_with_alpha(tokens["accent"], 135), 1.6))
        painter.drawEllipse(outer_rim)

        hub_radius = float(INNER_RADIUS - 2.0)
        hub_rect = QRectF(center.x() - hub_radius, center.y() - hub_radius, 2.0 * hub_radius, 2.0 * hub_radius)
        hub_grad = QRadialGradient(center, hub_radius)
        hub_grad.setColorAt(0.0, _with_alpha(tokens["surface.2"], 252))
        hub_grad.setColorAt(1.0, _with_alpha(tokens["surface.0"], 252))
        painter.setBrush(hub_grad)
        painter.setPen(QPen(_with_alpha(tokens.get("line.2", tokens["text.3"]), 215), 1.3))
        painter.drawEllipse(hub_rect)

        hub_font = QFont(base_font)
        hub_font.setPixelSize(11)
        hub_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(hub_font)
        painter.setPen(QColor(tokens["text.2"]))
        painter.drawText(hub_rect, Qt.AlignmentFlag.AlignCenter, "Esc")
        painter.end()


def _with_alpha(colour: str, alpha: int) -> QColor:
    """A palette token as a translucent brush."""
    value = QColor(colour)
    value.setAlpha(alpha)
    return value


class RadialMenuController:
    """The three viewer entry points of the wheel (press, move, release)."""

    def __init__(
        self,
        *,
        sectors: Callable[[], Sequence[tuple[str, str]]],
        on_tool: Callable[[str], None],
        on_more: Callable[[], None],
        on_configure: Callable[[], None] | None = None,
        parent=None,
    ) -> None:
        self._sectors_source = sectors
        self._on_tool = on_tool
        self._on_more = on_more
        self._on_configure = on_configure
        self._press: QPointF | None = None
        self._jerk_sector: int | None = None
        self._menu: RadialMenu | None = None
        self._timer = QTimer(parent)
        self._timer.setSingleShot(True)
        self._timer.setInterval(SHOW_DELAY_MS)
        self._timer.timeout.connect(self._show_menu)

    @property
    def gesture_active(self) -> bool:
        return self._press is not None

    @property
    def menu(self) -> RadialMenu | None:
        return self._menu

    def on_right_press(self, global_pos: QPointF) -> bool:
        """Start the hold; the wheel (or the jerk) resolves it later."""
        self.cancel()
        self._press = QPointF(global_pos)
        self._jerk_sector = None
        self._timer.start()
        return True

    def on_pointer_move(self, global_pos: QPointF) -> bool:
        """Track the jerk while the button is held; drive the wheel once it is up."""
        if self._press is None:
            return False
        if self._menu is not None:
            self._menu.set_pointer(self._menu.to_local(global_pos))
            return True
        delta = global_pos - self._press
        if math.hypot(delta.x(), delta.y()) >= JERK_PX:
            self._jerk_sector = sector_at(delta.x(), delta.y())
        return True

    def on_right_release(self, global_pos: QPointF) -> bool:
        """Resolve the gesture: jerk sector, wheel (its own grab) or legacy menu."""
        if self._press is None:
            return False
        if self._menu is not None:
            menu, self._menu = self._menu, None
            self._press = None
            menu.release_at(menu.to_local(global_pos))
            self._timer.stop()
            return True
        self._timer.stop()
        press, self._press = self._press, None
        delta = global_pos - press
        if self._jerk_sector is None and math.hypot(delta.x(), delta.y()) >= JERK_PX:
            self._jerk_sector = sector_at(delta.x(), delta.y())
        jerk, self._jerk_sector = self._jerk_sector, None
        if jerk is not None:
            self._resolve(jerk)
        else:
            self._on_more()
        return True

    def cancel(self) -> None:
        self._timer.stop()
        self._press = None
        self._jerk_sector = None
        if self._menu is not None:
            menu, self._menu = self._menu, None
            menu.close()

    def _show_menu(self) -> None:
        if self._press is None or self._jerk_sector is not None:
            return
        sectors = tuple(self._sectors_source())
        if not sectors:
            (self._on_configure or self._on_more)()
            self._press = None
            return
        menu = RadialMenu(self._press, sectors)
        menu.sector_chosen.connect(self._on_sector_chosen)
        menu.dismissed.connect(self._on_menu_dismissed)
        self._menu = menu
        menu.show()

    def _on_sector_chosen(self, tool_id: str) -> None:
        self._menu = None
        self._press = None
        if tool_id == MORE_ID:
            (self._on_configure or self._on_more)()
        else:
            self._on_tool(tool_id)

    def _on_menu_dismissed(self) -> None:
        self._menu = None
        self._press = None

    def _resolve(self, index: int) -> None:
        sectors = tuple(self._sectors_source())
        if 0 <= index < len(sectors):
            self._on_tool(sectors[index][0])
        elif index == TOTAL_SECTORS - 1 and self._on_configure is not None:
            self._on_configure()
        else:
            self._on_more()
