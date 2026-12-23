"""Image export and the viewer context menu for ``ViewerWidget``.

Seam of the ViewerWidget decomposition: the right-click context menu
with its save/gold-export/calibration actions and the frame image
export pipeline (``QWidget.grab()`` crop, the pyqtgraph scene repaint
that survives a QOpenGLWidget viewport, the child-widget overlay
compositing) live here (:class:`ExportController`); the path normaliser
is a pure helper (:func:`_force_png_suffix`).

The controller owns no state: the menu binds the viewer's own
delegates (``v._save_viewer_image`` / ``v._add_gold_export_actions``)
and every step calls back into the viewer, so ``patch.object(viewer,
...)`` seams keep intercepting.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QCursor, QPainter, QPixmap
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QMenu, QMessageBox, QVBoxLayout, QWidget

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.icon_loader import load_action_icon
from echo_personal_tool.presentation.viewer.dicom_window_menu import add_dicom_window_actions

_JPEG_SUFFIXES = frozenset({".jpg", ".jpeg", ".jpe", ".jfif"})


def _force_png_suffix(path: str) -> str:
    """Normalise a frame-export path to a single ``.png`` suffix.

    The save dialog only offers PNG, but the typed name may still carry an
    image extension from habit (``frame.jpg``); appending would produce
    ``frame.jpg.png``.
    """
    suffix = Path(path).suffix.lower()
    if suffix in _JPEG_SUFFIXES:
        return f"{path[: -len(suffix)]}.png"
    if suffix == ".png":
        return path
    return f"{path}.png"


def ask_include_measurements(parent: QWidget) -> bool | None:
    """Ask whether a still-image export should include visible measurement layers."""
    from echo_personal_tool.presentation.styled_dialogs import localize_dialog_button_box

    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("viewer.save_frame_overlay_title"))
    label = QLabel(tr("export_range.burn_in_hint"), dialog)
    label.setWordWrap(True)
    check = QCheckBox(tr("export_range.burn_in"), dialog)
    check.setChecked(True)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, dialog)
    localize_dialog_button_box(buttons)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout = QVBoxLayout(dialog)
    layout.addWidget(label)
    layout.addWidget(check)
    layout.addWidget(buttons)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return check.isChecked()


@contextmanager
def _overlay_visibility(viewer: Any, include_measurements: bool) -> Iterator[None]:
    """Temporarily leave only the image visible when the export omits overlays.

    The image lives inside the ``ViewBox`` and its item group, so those parents
    have to stay: hiding a parent hides its children, and the export would be a
    black sheet. Only layers that are visible now are touched — an item that is
    hidden through its parent must not come back as hidden on its own.
    """
    if include_measurements:
        yield
        return
    graphics = getattr(viewer, "_graphics", None)
    scene = graphics.scene() if graphics is not None and callable(getattr(graphics, "scene", None)) else None
    keep: set[Any] = set()
    item = getattr(viewer, "_image_item", None)
    while item is not None:
        keep.add(item)
        item = item.parentItem()
    layers = [item for item in scene.items() if item not in keep and item.isVisible()] if scene is not None else []
    layers += [
        child
        for child in viewer.children()
        if isinstance(child, QWidget) and child is not graphics and child.isVisible()
    ]
    for layer in layers:
        layer.setVisible(False)
    try:
        yield
    finally:
        # Parents come after their children in ``scene.items()``; showing them
        # first lets every child return to its own state.
        for layer in reversed(layers):
            layer.setVisible(True)


class ExportController:
    """Builds the viewer context menu and drives the frame export."""

    def __init__(self, viewer: Any) -> None:
        self._viewer = viewer

    def show_save_context_menu(self, ev: Any) -> None:
        v = self._viewer

        menu = QMenu(v)
        menu.addAction(tr("viewer.context_save_as"), v._save_viewer_image)
        v._add_gold_export_actions(menu)
        add_dicom_window_actions(menu, v.display)
        menu.addSeparator()
        menu.addAction(
            load_action_icon("tune"),
            tr("system_bar.calibration_bmode"),
            v.context_calibration_bmode_requested.emit,
        )
        menu.addAction(
            load_action_icon("show_chart"),
            tr("system_bar.calibration_doppler"),
            v.context_doppler_calibration_requested.emit,
        )
        menu.addAction(tr("tool_panel.properties"), v.context_properties_requested.emit)
        menu.addSeparator()
        menu.addAction(
            load_action_icon("refresh"),
            tr("system_bar.reset"),
            v.context_reset_requested.emit,
        )
        menu.exec(QCursor.pos())

    def add_gold_export_actions(self, menu: QMenu) -> None:
        """Add gold export menu items when conditions are met."""
        v = self._viewer
        import os

        from echo_personal_tool.application.user_preferences import gold_annotation_enabled

        gold_enabled = gold_annotation_enabled()
        if not gold_enabled and os.environ.get("ECHO_GOLD_EXPORT", "") != "1":
            return
        if v._current_state is None or v._current_state.instance is None:
            return
        if v._current_state.instance.media_format != "dicom":
            return

        frame_index = v._current_state.current_frame_index
        for contour in v.contour_state.stored:
            if (
                contour.chamber in ("LV", "LA")
                and contour.view == "A4C"
                and not contour.review_pending
                and (contour.frame_index is None or contour.frame_index == frame_index)
            ):
                phase = contour.phase
                if phase in ("ED", "ES"):
                    chamber = contour.chamber
                    label = tr(
                        "viewer.context_save_gold",
                        phase=phase,
                        frame=frame_index,
                    )

                    def _slot(p: str = phase, fi: int = frame_index, ch: str = chamber) -> None:
                        v.gold_export_requested.emit(p, fi, ch)

                    menu.addAction(label, _slot)

    def save_image(self) -> None:
        v = self._viewer
        if v._current_frame is None:
            return
        include_measurements = ask_include_measurements(v)
        if include_measurements is None:
            return
        from echo_personal_tool.presentation.styled_dialogs import styled_save_file

        path, _ = styled_save_file(
            v,
            tr("viewer.context_save_frame"),
            "",
            "PNG (*.png)",
        )
        if not path:
            return
        path = _force_png_suffix(path)
        with _overlay_visibility(v, include_measurements):
            full = v.grab()
            if full.isNull():
                QMessageBox.warning(v, tr("viewer.save_frame_failed.title"), tr("viewer.save_frame_failed.grab"))
                return
            geo = v._graphics.geometry()
            cropped = full.copy(geo.x(), geo.y(), geo.width(), geo.height())
            if cropped.isNull():
                QMessageBox.warning(
                    v, tr("viewer.save_frame_failed.title"), tr("viewer.save_frame_failed.body", path=path)
                )
                return
            v.composite_frame_export(cropped, geo)
            if not cropped.save(path):
                QMessageBox.warning(
                    v, tr("viewer.save_frame_failed.title"), tr("viewer.save_frame_failed.body", path=path)
                )

    def composite_frame_export(self, capture: QPixmap, geo: QRect) -> None:
        """Paint the pyqtgraph scene and the Qt overlay labels into *capture*.

        ``QWidget.grab()`` cannot read back a QOpenGLWidget viewport: the GL
        scene is drawn into its own framebuffer and is never part of the
        ancestor's paint, so on GPU-backed machines (``useOpenGL=True``) the raw
        capture is a blank sheet showing only the Qt-drawn overlay labels.
        ``QGraphicsView.render()`` draws the scene with a plain QPainter, which
        works for both the GL and the raster viewport; the overlay labels are
        re-drawn on top of it afterwards.
        """
        v = self._viewer
        painter = QPainter(capture)
        try:
            viewport = v._graphics.viewport()
            source = viewport.rect() if viewport is not None else v._graphics.rect()
            v._graphics.render(painter, QRect(QPoint(0, 0), capture.size()), source)
            for child in v.children():
                if not isinstance(child, QWidget) or child is v._graphics:
                    continue
                child_geo = child.geometry()
                if not child.isVisible() or not child_geo.intersects(geo):
                    continue
                painter.save()
                painter.translate(child_geo.x() - geo.x(), child_geo.y() - geo.y())
                child.render(painter, QPoint(0, 0))
                painter.restore()
        finally:
            painter.end()
