"""Visual-only anatomy overlay shared by Full and Presenter viewers.

Scene items are deliberately NOT Contour objects and cannot flow into the
measurement session, persistence, calculators, or report. A missing annotated
frame is blank: no temporal guess or extrapolation is made.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QPainterPathStroker, QPen
from PySide6.QtWidgets import (
    QDialog,
    QGraphicsItem,
    QGraphicsPathItem,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.prepared_anatomy import (
    MAX_LABEL_CHARS,
    STRUCTURES,
    Annotation,
    Shape,
    smooth_closed_contour,
    zone_label_anchor,
)
from echo_personal_tool.presentation.theme.palettes import (
    TEACHING_BADGE_BORDER,
    TEACHING_BADGE_TEXT,
    TEACHING_LABEL_OUTLINE,
    TEACHING_STRUCTURE_COLORS,
)

DEFAULT_COLORS = TEACHING_STRUCTURE_COLORS


def effective_shape_label(shape: Shape) -> str:
    """Return custom label text, empty string when deleted, or localized default."""
    if shape.label is not None:
        return shape.label
    return tr(f"teaching_anatomy.structure.{shape.structure}")


class TeachingZoneLabelItem(QGraphicsItem):
    """Crisp centered pill label without glyph-choking stroke outlines."""

    def __init__(self, structure: str, text: str, color: QColor) -> None:
        super().__init__()
        self.structure = structure
        self._text = text
        self._color = QColor(color)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        self.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        font = QFont()
        font.setBold(True)
        font.setPointSize(11)
        self._font = font
        metrics = QFontMetricsF(font)
        text_w = max(14.0, metrics.horizontalAdvance(text))
        text_h = max(14.0, metrics.height())
        w = text_w + 16.0
        h = text_h + 6.0
        self._rect = QRectF(-w * 0.5, -h * 0.5, w, h)

    def text(self) -> str:
        return self._text

    def boundingRect(self) -> QRectF:
        return self._rect.adjusted(-1.5, -1.5, 1.5, 1.5)

    def paint(self, painter: QPainter, _option: Any, _widget: QWidget | None = None) -> None:
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        bg = QColor(TEACHING_LABEL_OUTLINE)
        bg.setAlpha(212)
        border_color = QColor(self._color)
        border_color.setAlpha(215)
        border_pen = QPen(border_color, 1.25)
        painter.setPen(border_pen)
        painter.setBrush(bg)
        painter.drawRoundedRect(self._rect, 6.0, 6.0)
        painter.setFont(self._font)
        painter.setPen(self._color)
        painter.drawText(self._rect, Qt.AlignmentFlag.AlignCenter, self._text)
        painter.restore()


class ZoneLabelEditDialog(QDialog):
    """Modal dialog to edit, delete, or restore a teaching zone's label."""

    def __init__(
        self,
        parent: QWidget | None,
        *,
        structure: str,
        current_label: str | None,
    ) -> None:
        super().__init__(parent)
        from echo_personal_tool.presentation.dark_theme import get_theme_tokens

        tokens = get_theme_tokens()
        default_text = tr(f"teaching_anatomy.structure.{structure}")
        self._default_text = default_text
        self._chosen_label: str | None = current_label
        self._accepted_choice = False

        self.setWindowTitle(tr("teaching_anatomy.edit_label_title"))
        self.setModal(True)
        self.setMinimumWidth(340)
        self.setStyleSheet(
            f"QDialog {{ background: {tokens['surface.1']}; color: {tokens['text.1']}; }} "
            f"QLabel {{ color: {tokens['text.1']}; }} "
            f"QLineEdit {{ background: {tokens['surface.2']}; color: {tokens['text.1']}; "
            f"border: 1px solid {tokens['line.1']}; border-radius: 4px; padding: 5px 8px; }} "
            f"QPushButton {{ background: {tokens['surface.2']}; color: {tokens['text.1']}; "
            f"border: 1px solid {tokens['line.1']}; border-radius: 4px; padding: 5px 10px; }} "
            f"QPushButton:hover {{ background: {tokens['surface.3']}; }}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        prompt = QLabel(tr("teaching_anatomy.edit_label_prompt", structure=default_text), self)
        prompt.setWordWrap(True)
        layout.addWidget(prompt)

        self.line_edit = QLineEdit(self)
        self.line_edit.setObjectName("zoneLabelEdit")
        self.line_edit.setMaxLength(MAX_LABEL_CHARS)
        initial = default_text if current_label is None else current_label
        self.line_edit.setText(initial)
        self.line_edit.selectAll()
        self.line_edit.returnPressed.connect(self._on_save)
        layout.addWidget(self.line_edit)

        buttons = QHBoxLayout()
        buttons.setSpacing(6)
        self.reset_button = QPushButton(tr("teaching_anatomy.reset_label"), self)
        self.reset_button.setObjectName("zoneLabelResetButton")
        self.reset_button.clicked.connect(self._on_reset)
        self.delete_button = QPushButton(tr("teaching_anatomy.delete_label"), self)
        self.delete_button.setObjectName("zoneLabelDeleteButton")
        self.delete_button.clicked.connect(self._on_delete)
        self.cancel_button = QPushButton(tr("button.cancel"), self)
        self.cancel_button.setObjectName("zoneLabelCancelButton")
        self.cancel_button.clicked.connect(self.reject)
        self.save_button = QPushButton(tr("button.save"), self)
        self.save_button.setObjectName("zoneLabelSaveButton")
        self.save_button.setDefault(True)
        self.save_button.clicked.connect(self._on_save)

        buttons.addWidget(self.reset_button)
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.save_button)
        layout.addLayout(buttons)

    def _on_save(self) -> None:
        cleaned = "".join(ch for ch in self.line_edit.text() if ord(ch) >= 32).strip()
        self._chosen_label = None if cleaned == self._default_text else cleaned
        self._accepted_choice = True
        self.accept()

    def _on_delete(self) -> None:
        self._chosen_label = ""
        self._accepted_choice = True
        self.accept()

    def _on_reset(self) -> None:
        self._chosen_label = None
        self._accepted_choice = True
        self.accept()

    def outcome(self) -> tuple[bool, str | None]:
        return self._accepted_choice, self._chosen_label


def prompt_zone_label_edit(
    parent: QWidget | None,
    *,
    structure: str,
    current_label: str | None,
) -> tuple[bool, str | None]:
    dlg = ZoneLabelEditDialog(parent, structure=structure, current_label=current_label)
    dlg.exec()
    return dlg.outcome()


class PreparedAnatomyLayer:
    def __init__(self, viewer: Any) -> None:
        self._viewer = viewer
        self._items: list[QGraphicsItem] = []
        self._zone_records: list[tuple[str, QPainterPath, float, QPointF, TeachingZoneLabelItem | None]] = []
        self._last_frame_index: int | None = None
        self._disposed = False
        self.annotation: Annotation | None = None
        self.enabled = True
        self.labels = True
        self.line_width = 3
        self.fill_alpha = 65
        self.smoothing_level = 0
        self.visible = set(STRUCTURES)
        self.colors = dict(DEFAULT_COLORS)
        self.on_label_edited: Callable[[int, str, str | None], None] | None = None
        self.label_prompt_fn: Callable[..., tuple[bool, str | None]] = prompt_zone_label_edit
        view_box = getattr(viewer, "_view", None)
        if view_box is not None:
            view_box._prepared_anatomy_layer = self
        self._badge = QLabel(viewer)
        self._badge.setObjectName("teachingAnatomyBadge")
        self._badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._badge.setStyleSheet(
            f"QLabel {{ background: rgba(9,18,31,225); color: {TEACHING_BADGE_TEXT}; "
            f"border: 1px solid {TEACHING_BADGE_BORDER}; border-radius: 7px; "
            "font-size: 14px; padding: 7px 10px; }"
        )
        self._badge.hide()

    def clear(self) -> None:
        if self._disposed:
            return
        for item in self._items:
            self._viewer._view.removeItem(item)
        self._items.clear()
        self._zone_records.clear()
        self._badge.hide()

    def render(self, frame_index: int, image_size: tuple[int, int] | None) -> None:
        if self._disposed:
            return
        self.clear()
        self._last_frame_index = frame_index
        annotation = self.annotation
        if not self.enabled or annotation is None or image_size != (annotation.height, annotation.width):
            return
        rendered_badges: list[str] = []
        placed_anchors: list[QPointF] = []
        scale_x = float(annotation.width - 1)
        scale_y = float(annotation.height - 1)
        for shape in annotation.frames.get(frame_index, ()):
            if shape.structure not in self.visible:
                continue
            smoothed = smooth_closed_contour(shape.points, self.smoothing_level)
            color = QColor(self.colors[shape.structure])
            path = QPainterPath()
            x0, y0 = smoothed[0]
            path.moveTo(x0 * scale_x, y0 * scale_y)
            for px, py in smoothed[1:]:
                path.lineTo(px * scale_x, py * scale_y)
            path.closeSubpath()
            item = QGraphicsPathItem(path)
            item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
            pen = QPen(color)
            pen.setWidth(self.line_width)
            pen.setCosmetic(True)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            item.setPen(pen)
            fill = QColor(color)
            fill.setAlpha(self.fill_alpha)
            item.setBrush(fill if self.fill_alpha else Qt.BrushStyle.NoBrush)
            item.setZValue(60)
            self._viewer._view.addItem(item)
            self._items.append(item)

            ax_norm, ay_norm = zone_label_anchor(smoothed)
            anchor = QPointF(ax_norm * scale_x, ay_norm * scale_y)
            for prev in placed_anchors:
                if abs(anchor.x() - prev.x()) < 20.0 and abs(anchor.y() - prev.y()) < 16.0:
                    anchor = QPointF(anchor.x(), anchor.y() + 18.0)
            placed_anchors.append(anchor)

            label_text = effective_shape_label(shape)
            badge_caption = label_text or tr(f"teaching_anatomy.structure.{shape.structure}")
            rendered_badges.append(badge_caption)

            label_item: TeachingZoneLabelItem | None = None
            if self.labels and label_text:
                label_item = TeachingZoneLabelItem(shape.structure, label_text, color)
                label_item.setPos(anchor)
                label_item.setZValue(61)
                self._viewer._view.addItem(label_item)
                self._items.append(label_item)

            rect = path.boundingRect()
            area_est = max(1.0, float(rect.width() * rect.height()))
            self._zone_records.append((shape.structure, path, area_est, anchor, label_item))

        view = tr(f"teaching_anatomy.view.{annotation.view.lower()}")
        message = tr("teaching_anatomy.badge", view=view, frame=frame_index + 1)
        if frame_index not in annotation.frames:
            message += "\n" + tr("teaching_anatomy.unmarked")
        elif rendered_badges:
            message += "\n" + " · ".join(rendered_badges)
        self._badge.setText(message)
        self._badge.adjustSize()
        self._badge.move(self._viewer._graphics.x() + 12, self._viewer._graphics.y() + 12)
        self._badge.show()
        self._badge.raise_()

    def _map_scene_to_view(self, scene_pos: QPointF) -> QPointF:
        mapper = getattr(self._viewer._view, "mapSceneToView", None)
        if callable(mapper):
            mapped = mapper(scene_pos)
            if isinstance(mapped, QPointF):
                return mapped
        return scene_pos

    def hit_test_structure(self, scene_pos: QPointF) -> str | None:
        """Return the rendered zone under *scene_pos* (label pill first, then smallest containing polygon)."""
        if self._disposed or not self.enabled or not self._zone_records:
            return None
        graphics = getattr(self._viewer, "_graphics", None)
        map_from_scene = getattr(graphics, "mapFromScene", None) if graphics is not None else None
        map_view_to_scene = getattr(self._viewer._view, "mapViewToScene", None)
        if callable(map_from_scene):
            click_vp = QPointF(map_from_scene(scene_pos))
            for structure, _path, _area, anchor, label_item in reversed(self._zone_records):
                if label_item is None:
                    continue
                anchor_scene = map_view_to_scene(anchor) if callable(map_view_to_scene) else anchor
                anchor_vp = QPointF(map_from_scene(anchor_scene))
                delta = click_vp - anchor_vp
                if label_item.boundingRect().adjusted(-6.0, -6.0, 6.0, 6.0).contains(delta):
                    return structure

        view_pos = self._map_scene_to_view(scene_pos)
        stroke_width_view = max(10.0, float(self.line_width) + 8.0)
        map_to_scene = getattr(graphics, "mapToScene", None) if graphics is not None else None
        if callable(map_from_scene) and callable(map_to_scene):
            vp_pt = map_from_scene(scene_pos)
            shifted_view = self._map_scene_to_view(map_to_scene(vp_pt.x() + 1, vp_pt.y()))
            px_scale = math.hypot(shifted_view.x() - view_pos.x(), shifted_view.y() - view_pos.y())
            if px_scale > 1e-6:
                stroke_width_view *= px_scale
        stroker = QPainterPathStroker()
        stroker.setWidth(stroke_width_view)
        stroker.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        stroker.setCapStyle(Qt.PenCapStyle.RoundCap)
        border_matches = [
            (area, structure)
            for structure, path, area, _anchor, _label_item in self._zone_records
            if stroker.createStroke(path).contains(view_pos)
        ]
        if border_matches:
            border_matches.sort(key=lambda pair: pair[0])
            return border_matches[0][1]

        matches = [
            (area, structure)
            for structure, path, area, _anchor, _label_item in self._zone_records
            if path.contains(view_pos)
        ]
        if not matches:
            return None
        matches.sort(key=lambda pair: pair[0])
        return matches[0][1]

    def handle_double_click(self, scene_pos: QPointF) -> bool:
        """Open the zone label editor when double-clicking a rendered teaching zone."""
        if (
            self._disposed
            or not self.enabled
            or self.annotation is None
            or self._last_frame_index is None
            or self.on_label_edited is None
        ):
            return False
        structure = self.hit_test_structure(scene_pos)
        if structure is None:
            return False
        shapes = self.annotation.frames.get(self._last_frame_index, ())
        shape = next((s for s in shapes if s.structure == structure), None)
        if shape is None:
            return False
        accepted, chosen_label = self.label_prompt_fn(
            self._viewer,
            structure=structure,
            current_label=shape.label,
        )
        if accepted and chosen_label != shape.label:
            self.on_label_edited(self._last_frame_index, structure, chosen_label)
        return True

    def dispose(self) -> None:
        if self._disposed:
            return
        self.clear()
        view_box = getattr(self._viewer, "_view", None)
        if view_box is not None and getattr(view_box, "_prepared_anatomy_layer", None) is self:
            view_box._prepared_anatomy_layer = None
        self._disposed = True
        self._badge.deleteLater()
