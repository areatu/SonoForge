"""Row painting for the server study browser (study cards + series rows).

Qt's stock tree rows render a checkbox, a branch arrow and one line of text per
column.  For a clinical study list that wastes the horizontal space the user
actually scans, so the loader paints its own rows:

* a large, unambiguous checkbox (hit-tested by :class:`CheckableTreeWidget`);
* a rounded thumbnail with a modality badge;
* a multi-line text block with elided titles and dim metadata;
* right-aligned date / size.

Row content is carried by two small row models (:class:`StudyRow`,
:class:`SeriesRow`) stored in ``ROLE_ROW``; the mutable parts (check state,
thumbnail) live in their own roles.  Everything is drawn from the active semantic tokens, so dark, light, graphite
and VS Code themes keep working without new assets.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from PySide6.QtCore import QModelIndex, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

from echo_personal_tool.domain.models.orthanc import SeriesInfo, StudyInfo
from echo_personal_tool.presentation.dark_theme import get_theme_tokens

# ── Item data roles ─────────────────────────────────────────────────
ROLE_ROW = Qt.ItemDataRole.UserRole  # StudyRow | SeriesRow
ROLE_CHECKED = Qt.ItemDataRole.UserRole + 1  # bool
ROLE_PARTIAL = Qt.ItemDataRole.UserRole + 2  # bool (study: only some series picked)
ROLE_PIXMAP = Qt.ItemDataRole.UserRole + 3  # QPixmap (thumbnail)
ROLE_STATE = Qt.ItemDataRole.UserRole + 4  # str — transient status badge
ROLE_SORT_KEY = Qt.ItemDataRole.UserRole + 5  # str — explicit sorting
ROLE_COMPLETED = Qt.ItemDataRole.UserRole + 7  # bool — separate from download selection
ROLE_UID = Qt.ItemDataRole.UserRole + 6  # str — study or series UID

# ── Metrics (px) ────────────────────────────────────────────────────
ROW_PADDING_X = 10
ROW_PADDING_Y = 8
CHECKBOX_SIZE = 20
CHECKBOX_GAP = 12
THUMB_RADIUS = 5.0
STUDY_THUMB = QSize(96, 72)
SERIES_THUMB = QSize(76, 57)
STUDY_ROW_HEIGHT = 92
SERIES_ROW_HEIGHT = 74
BADGE_HEIGHT = 18
BADGE_RADIUS = 9.0
BADGE_PADDING_X = 8

_OVERLAY_COLOR = QColor(0, 0, 0, 165)


@dataclass(frozen=True)
class Badge:
    """Small pill label under a study title."""

    text: str
    kind: str = "default"  # default | accent | success | warning | error


@dataclass(frozen=True)
class StudyRow:
    study: StudyInfo
    title: str
    demographics: str = ""
    description: str = ""
    date_text: str = ""
    badges: tuple[Badge, ...] = ()
    thumb_badge: str = ""
    state_text: str = ""
    state_kind: str = "warning"

    def with_state(self, state_text: str, kind: str = "warning") -> StudyRow:
        return replace(self, state_text=state_text, state_kind=kind)


@dataclass(frozen=True)
class SeriesRow:
    series: SeriesInfo
    title: str
    subtitle: str = ""
    size_text: str = ""
    thumb_badge: str = ""
    state_text: str = ""
    state_kind: str = "warning"

    def with_state(self, state_text: str, kind: str = "warning") -> SeriesRow:
        return replace(self, state_text=state_text, state_kind=kind)


def checkbox_rect(row_rect: QRect) -> QRect:
    """Where a row's checkbox lives — used by the list widget for hit testing."""
    size = CHECKBOX_SIZE
    x = row_rect.left() + ROW_PADDING_X
    y = row_rect.top() + (row_rect.height() - size) // 2
    return QRect(x, y, size, size)


def completed_checkbox_rect(row_rect: QRect) -> QRect:
    """Completion marker at the right edge, separate from selection."""
    return QRect(
        row_rect.right() - ROW_PADDING_X - CHECKBOX_SIZE + 1,
        row_rect.top() + (row_rect.height() - CHECKBOX_SIZE) // 2,
        CHECKBOX_SIZE,
        CHECKBOX_SIZE,
    )


def _color(tokens: dict[str, str], key: str) -> QColor:
    return QColor(tokens[key])


def _dim_font(base: QFont, delta: float, *, bold: bool = False) -> QFont:
    font = QFont(base)
    font.setPointSizeF(max(7.5, base.pointSizeF() - delta))
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return font


class OrthancRowDelegate(QStyledItemDelegate):
    """Paint study / series rows as compact information cards."""

    def __init__(self, parent=None, *, kind: str = "study") -> None:
        super().__init__(parent)
        self._kind = kind
        self.row_height = STUDY_ROW_HEIGHT if kind == "study" else SERIES_ROW_HEIGHT
        self.thumb_size = STUDY_THUMB if kind == "study" else SERIES_THUMB

    # ── geometry ────────────────────────────────────────────────────
    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802 (Qt API)
        return QSize(option.rect.width(), self.row_height)

    # ── painting ────────────────────────────────────────────────────
    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        tokens = get_theme_tokens()
        row = index.data(ROLE_ROW)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = option.rect
        self._paint_background(painter, option, rect, tokens)

        box = checkbox_rect(rect)
        self._paint_checkbox(painter, box, index, tokens)
        thumb_rect = QRect(
            box.right() + CHECKBOX_GAP,
            rect.top() + (rect.height() - self.thumb_size.height()) // 2,
            self.thumb_size.width(),
            self.thumb_size.height(),
        )
        self._paint_thumbnail(painter, thumb_rect, index, tokens)
        text_left = thumb_rect.right() + 12
        text_rect = QRect(
            text_left,
            rect.top() + ROW_PADDING_Y,
            max(40, rect.width() - text_left - ROW_PADDING_X),
            rect.height() - 2 * ROW_PADDING_Y,
        )
        if isinstance(row, StudyRow):
            text_rect.setRight(max(text_rect.left(), completed_checkbox_rect(rect).left() - 8))
            self._paint_completion_checkbox(painter, completed_checkbox_rect(rect), index, tokens)
            self._paint_study_text(painter, text_rect, row, tokens)
        elif isinstance(row, SeriesRow):
            self._paint_series_text(painter, text_rect, row, tokens)
        painter.restore()

    # ── pieces ──────────────────────────────────────────────────────
    def _paint_background(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        rect: QRect,
        tokens: dict[str, str],
    ) -> None:
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected:
            painter.fillRect(rect, _color(tokens, "surface.3"))
            painter.fillRect(
                QRect(rect.left(), rect.top(), 3, rect.height()),
                _color(tokens, "accent"),
            )
        elif hovered:
            painter.fillRect(rect, _color(tokens, "surface.1"))
        else:
            painter.fillRect(rect, _color(tokens, "surface.0"))
        painter.setPen(QPen(_color(tokens, "line.1"), 1.0))
        painter.drawLine(rect.left(), rect.bottom(), rect.right(), rect.bottom())

    def _paint_checkbox(
        self,
        painter: QPainter,
        box: QRect,
        index: QModelIndex,
        tokens: dict[str, str],
    ) -> None:
        checked = bool(index.data(ROLE_CHECKED))
        partial = bool(index.data(ROLE_PARTIAL))
        accent = _color(tokens, "accent")
        box_rect = QRectF(box).adjusted(1.0, 1.0, -1.0, -1.0)
        path = QPainterPath()
        path.addRoundedRect(box_rect, 5.0, 5.0)
        if checked or partial:
            painter.fillPath(path, accent)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_color(tokens, "control.checkmark"), 1.0))
            painter.drawPath(path)
            if checked:
                self._paint_check_mark(painter, box_rect, tokens)
            else:
                pen = QPen(_color(tokens, "control.checkmark"), 2.0)
                painter.setPen(pen)
                dash = QRectF(box_rect).adjusted(box_rect.width() * 0.26, 0, -box_rect.width() * 0.26, 0)
                painter.drawLine(QPointF(dash.left(), dash.center().y()), QPointF(dash.right(), dash.center().y()))
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(_color(tokens, "line.1"), 1.4))
            painter.drawPath(path)

    def _paint_completion_checkbox(self, painter, box, index, tokens) -> None:
        box_rect = QRectF(box).adjusted(1.0, 1.0, -1.0, -1.0)
        path = QPainterPath()
        path.addRoundedRect(box_rect, 5.0, 5.0)
        checked = bool(index.data(ROLE_COMPLETED))
        painter.setBrush(_color(tokens, "accent") if checked else Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color(tokens, "line.1"), 1.4))
        painter.drawPath(path)
        if checked:
            self._paint_check_mark(painter, box_rect, tokens)

    @staticmethod
    def _paint_check_mark(painter: QPainter, box_rect: QRectF, tokens: dict[str, str]) -> None:
        pen = QPen(_color(tokens, "control.checkmark"), 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        path = QPainterPath()
        path.moveTo(box_rect.left() + box_rect.width() * 0.24, box_rect.center().y())
        path.lineTo(box_rect.left() + box_rect.width() * 0.44, box_rect.bottom() - box_rect.height() * 0.28)
        path.lineTo(box_rect.right() - box_rect.width() * 0.22, box_rect.top() + box_rect.height() * 0.28)
        painter.drawPath(path)

    def _paint_thumbnail(
        self,
        painter: QPainter,
        rect: QRect,
        index: QModelIndex,
        tokens: dict[str, str],
    ) -> None:
        pixmap = index.data(ROLE_PIXMAP)
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), THUMB_RADIUS, THUMB_RADIUS)
        painter.save()
        painter.setClipPath(path)
        painter.fillRect(rect, _color(tokens, "surface.thumbnail"))
        if isinstance(pixmap, QPixmap) and not pixmap.isNull():
            scaled = pixmap.scaled(
                rect.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            painter.drawPixmap(
                rect.left() + (rect.width() - scaled.width()) // 2,
                rect.top() + (rect.height() - scaled.height()) // 2,
                scaled,
            )
        else:
            painter.fillRect(rect, _color(tokens, "surface.2"))
            self._paint_placeholder(painter, rect, tokens)
        painter.restore()

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color(tokens, "line.1"), 1.0))
        painter.drawPath(path)

        row = index.data(ROLE_ROW)
        label = getattr(row, "thumb_badge", "")
        if label:
            self._paint_corner_badge(painter, rect, str(label), tokens)

    def _paint_placeholder(self, painter: QPainter, rect: QRect, tokens: dict[str, str]) -> None:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(_color(tokens, "text.2"), 1.3))
        frame = QRectF(rect).adjusted(
            rect.width() * 0.30,
            rect.height() * 0.24,
            -rect.width() * 0.30,
            -rect.height() * 0.24,
        )
        painter.drawRect(frame)

    def _paint_corner_badge(
        self,
        painter: QPainter,
        rect: QRect,
        text: str,
        tokens: dict[str, str],
    ) -> None:
        font = _dim_font(painter.font(), 4.0, bold=True)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        width = min(rect.width() - 6, metrics.horizontalAdvance(text) + 10)
        badge = QRectF(rect.left() + 3, rect.bottom() - 18, width, 15)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_OVERLAY_COLOR)
        painter.drawRoundedRect(badge, 3.5, 3.5)
        painter.setPen(_color(tokens, "text.1"))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)

    # ── text blocks ─────────────────────────────────────────────────
    def _paint_study_text(
        self,
        painter: QPainter,
        rect: QRect,
        row: StudyRow,
        tokens: dict[str, str],
    ) -> None:
        text_color = _color(tokens, "text.1")
        dim_color = _color(tokens, "text.2")

        title_rect = QRect(rect.left(), rect.top(), rect.width(), 22)
        if row.date_text:
            date_font = _dim_font(painter.font(), 0.0, bold=True)
            date_width = QFontMetrics(date_font).horizontalAdvance(row.date_text) + 12
            painter.setFont(date_font)
            painter.setPen(text_color)
            painter.drawText(
                QRect(rect.right() - date_width, rect.top(), date_width, 22),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                row.date_text,
            )
            title_rect.setRight(rect.right() - date_width)

        name_font = _dim_font(painter.font(), -1.0, bold=True)
        painter.setFont(name_font)
        painter.setPen(text_color)
        metrics = QFontMetrics(name_font)
        name = metrics.elidedText(row.title, Qt.TextElideMode.ElideRight, title_rect.width())
        painter.drawText(title_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, name)
        used = metrics.horizontalAdvance(name)
        if row.demographics:
            info_font = _dim_font(painter.font(), 3.0)
            painter.setFont(info_font)
            painter.setPen(dim_color)
            info_rect = QRect(
                title_rect.left() + used + 10,
                title_rect.top(),
                max(0, title_rect.width() - used - 10),
                22,
            )
            painter.drawText(
                info_rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                QFontMetrics(info_font).elidedText(row.demographics, Qt.TextElideMode.ElideRight, info_rect.width()),
            )

        if row.description:
            desc_font = _dim_font(painter.font(), 1.0)
            painter.setFont(desc_font)
            painter.setPen(dim_color)
            desc_rect = QRect(rect.left(), rect.top() + 23, rect.width(), 17)
            painter.drawText(
                desc_rect,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                QFontMetrics(desc_font).elidedText(row.description, Qt.TextElideMode.ElideRight, desc_rect.width()),
            )

        badge_font = _dim_font(painter.font(), 3.0, bold=True)
        x = rect.left()
        y = rect.top() + 46
        badges = list(row.badges)
        if row.state_text:
            badges.append(Badge(row.state_text, row.state_kind))
        for badge in badges:
            if not badge.text:
                continue
            width = self._badge_width(painter, badge_font, badge.text)
            if x + width > rect.right() and x > rect.left():
                break
            self._draw_badge(painter, x, y, badge, badge_font, tokens)
            x += width + 6

    def _paint_series_text(
        self,
        painter: QPainter,
        rect: QRect,
        row: SeriesRow,
        tokens: dict[str, str],
    ) -> None:
        text_color = _color(tokens, "text.1")
        dim_color = _color(tokens, "text.2")

        title_rect = QRect(rect.left(), rect.top() + 2, rect.width(), 21)
        if row.size_text:
            size_font = _dim_font(painter.font(), 1.0, bold=True)
            width = QFontMetrics(size_font).horizontalAdvance(row.size_text) + 10
            painter.setFont(size_font)
            painter.setPen(text_color)
            painter.drawText(
                QRect(rect.right() - width, rect.top(), width, 21),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                row.size_text,
            )
            title_rect.setRight(rect.right() - width)

        title_font = _dim_font(painter.font(), 0.5, bold=True)
        painter.setFont(title_font)
        painter.setPen(text_color)
        painter.drawText(
            title_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            QFontMetrics(title_font).elidedText(row.title, Qt.TextElideMode.ElideRight, title_rect.width()),
        )

        subtitle_font = _dim_font(painter.font(), 2.5)
        painter.setFont(subtitle_font)
        painter.setPen(dim_color)
        subtitle_rect = QRect(rect.left(), rect.top() + 26, rect.width(), 16)
        painter.drawText(
            subtitle_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            QFontMetrics(subtitle_font).elidedText(row.subtitle, Qt.TextElideMode.ElideRight, subtitle_rect.width()),
        )
        if row.state_text:
            badge_font = _dim_font(painter.font(), 3.0, bold=True)
            self._draw_badge(
                painter,
                rect.left(),
                rect.top() + 44,
                Badge(row.state_text, row.state_kind),
                badge_font,
                tokens,
            )

    # ── badge helpers ───────────────────────────────────────────────
    @staticmethod
    def _badge_width(painter: QPainter, font: QFont, text: str) -> int:
        painter.setFont(font)
        return QFontMetrics(font).horizontalAdvance(text) + 2 * BADGE_PADDING_X

    @staticmethod
    def _draw_badge(
        painter: QPainter,
        x: int,
        y: int,
        badge: Badge,
        font: QFont,
        tokens: dict[str, str],
    ) -> None:
        metrics = QFontMetrics(font)
        rect = QRectF(x, y, metrics.horizontalAdvance(badge.text) + 2 * BADGE_PADDING_X, BADGE_HEIGHT)
        if badge.kind == "accent":
            fg, bg = _color(tokens, "accent.action.text"), _color(tokens, "accent")
        elif badge.kind == "success":
            fg, bg = _color(tokens, "badge.success.text"), _color(tokens, "state.ok")
        elif badge.kind in {"warning", "error"}:
            fg = _color(tokens, "badge.status.text")
            bg = _color(tokens, "state.warn" if badge.kind == "warning" else "state.err")
        else:
            fg = _color(tokens, "text.2")
            bg = _color(tokens, "surface.2")
        painter.setFont(font)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg)
        painter.drawRoundedRect(rect, BADGE_RADIUS, BADGE_RADIUS)
        painter.setPen(fg)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, badge.text)


def configure_pacs_tab_order(dlg: Any) -> None:
    """Wire reading-order keyboard Tab chain across PACS study browser controls (issue 484)."""
    from PySide6.QtWidgets import QPushButton

    max_btn = dlg.findChild(QPushButton, "maximizeButton")
    chain: tuple[QWidget, ...] = (
        dlg._search_edit,
        dlg._find_btn,
        dlg._source_combo,
        dlg._sort_combo,
        dlg._thumbs_check,
        *dlg._period_buttons.values(),
        *dlg._date_picker.focus_chain(),
        dlg._select_all_btn,
        dlg._clear_selection_btn,
        *dlg._mode_buttons.values(),
        dlg._stress_chip,
        dlg._ste_chip,
        dlg._device_combo,
        dlg._modality_combo,
        dlg._studies_list,
        dlg._series_all_btn,
        dlg._series_none_btn,
        dlg._series_list,
        dlg._load_btn,
        dlg._save_disk_btn,
        dlg._cancel_btn,
        *((max_btn,) if max_btn is not None else ()),
        dlg._close_btn,
    )
    for first, second in zip(chain, chain[1:]):
        dlg.setTabOrder(first, second)


def render_study_details_banner(
    study: StudyInfo,
    *,
    stats: Any = None,
    enrichment: Any = None,
    series: list[SeriesInfo] | tuple[SeriesInfo, ...] | None = None,
    extra_demographics: tuple[str, ...] = (),
) -> str:
    """Render HTML study details banner for the PACS loader right pane."""
    import html

    from echo_personal_tool.application.localization import tr
    from echo_personal_tool.domain.services.patient_display import format_study_details
    from echo_personal_tool.domain.services.study_mode_classifier import MODE_ORDER

    stress_text = ""
    ste_text = ""
    if enrichment is not None:
        if getattr(enrichment, "is_stress", False):
            stages = " / ".join(getattr(enrichment, "stress_stages", ()) or ())
            views = " / ".join(getattr(enrichment, "stress_views", ()) or ())
            if stages or views:
                stress_text = tr("orthanc.tooltip_stress", stages=stages or "—", views=views or "—")
            else:
                stress_text = tr("orthanc.badge_stress")
        if getattr(enrichment, "ste_candidate", False):
            ste_text = tr("orthanc.badge_ste")

    plain = format_study_details(
        study,
        stats=stats,
        enrichment=enrichment,
        series=series,
        sex_labels={
            "M": tr("orthanc.sex_male"),
            "F": tr("orthanc.sex_female"),
            "O": tr("orthanc.sex_other"),
        },
        age_year_forms=(
            tr("orthanc.age_year_one"),
            tr("orthanc.age_year_few"),
            tr("orthanc.age_year_many"),
        ),
        dob_fmt=tr("orthanc.detail_dob", date="{date}"),
        extra_demographics=extra_demographics,
        no_description=tr("orthanc.no_description"),
        series_badge_fmt=tr("orthanc.badge_series", count="{count}"),
        instances_badge_fmt=tr("orthanc.badge_instances", count="{count}"),
        mb_label=tr("orthanc.detail_mb"),
        gb_label=tr("orthanc.detail_gb"),
        receiving_label=tr("orthanc.badge_receiving"),
        mode_order=tuple(MODE_ORDER),
        stress_text=stress_text,
        ste_text=ste_text,
        uid_fmt=tr("orthanc.detail_uid", uid="{uid}"),
    )
    lines = plain.splitlines()
    if not lines:
        return ""
    head = f"<b>{html.escape(lines[0])}</b>"
    tail = "".join(f"<br>{html.escape(line)}" for line in lines[1:])
    return head + tail


def build_study_badges(study: StudyInfo, stats: Any = None, enrich: Any = None) -> tuple[Badge, ...]:
    """Assemble metadata badges painted in the study tree row."""
    from echo_personal_tool.application.localization import tr
    from echo_personal_tool.domain.services.patient_display import format_size_mb
    from echo_personal_tool.domain.services.study_mode_classifier import MODE_ORDER

    badges: list[Badge] = []
    modalities = (study.modalities_in_study or "").strip()
    if modalities:
        badges.append(Badge(modalities.replace(", ", "/"), "accent"))
    if study.series_count:
        badges.append(Badge(tr("orthanc.badge_series", count=study.series_count)))
    if study.instances_count:
        badges.append(Badge(tr("orthanc.badge_instances", count=study.instances_count)))
    if stats is not None:
        size = format_size_mb(stats.size_mb, mb=tr("orthanc.detail_mb"), gb=tr("orthanc.detail_gb"))
        if size:
            badges.append(Badge(f"≈ {size}"))
        if stats.is_stable is False:
            badges.append(Badge(tr("orthanc.badge_receiving"), "warning"))
    accession = (study.accession_number or "").strip()
    if accession:
        badges.append(Badge(f"№ {accession}"))
    if enrich is not None:
        ordered_modes = [mode for mode in MODE_ORDER if mode in enrich.modes]
        if ordered_modes:
            badges.append(Badge("/".join(ordered_modes)))
        if enrich.is_stress:
            badges.append(Badge(tr("orthanc.badge_stress"), "warning"))
        if enrich.ste_candidate:
            badges.append(Badge(tr("orthanc.badge_ste"), "accent"))
        if enrich.device_kind:
            badges.append(Badge(enrich.device_kind))
    return tuple(badges)
