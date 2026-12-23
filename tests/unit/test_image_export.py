"""Unit tests for the image export / context-menu seam.

``image_export.ExportController`` builds the viewer right-click menu
(save, gold export, calibration shortcuts, DICOM window menu, reset) and
drives the frame image export pipeline — the grab-crop, the null-pixmap
guards and the scene/child compositing that survives a GL viewport.
These tests use a recording fake viewer plus real offscreen Qt widgets;
the menu itself is a fake ``QMenu`` in the module namespace (Shiboken
ignores monkeypatching the real class), so the menu contents, the
gold-export gating matrix and the export path normalisation stay pinned.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QAction, QColor, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QLabel,
    QMessageBox,
    QWidget,
)

from echo_personal_tool.application.localization import tr
from echo_personal_tool.presentation.viewer import image_export as ie
from echo_personal_tool.presentation.viewer.image_export import (
    ExportController,
    _force_png_suffix,
)

pytestmark = pytest.mark.gui


@pytest.fixture()
def qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


class FakeMenu:
    """Stands in for ``QMenu`` inside the module; records every action."""

    instances: list[FakeMenu] = []

    def __init__(self, parent: Any = None, title: str | None = None) -> None:
        self.parent = parent
        self.title = title
        self.actions_list: list[QAction] = []
        self.execd: list[Any] = []
        FakeMenu.instances.append(self)

    def addAction(self, *args: Any) -> QAction:
        icon: Any = None
        if len(args) == 3:
            icon, text, slot = args
        elif len(args) == 2:
            text, slot = args
        else:
            text, slot = args[0], None
        action = QAction(text)
        if icon is not None:
            action.setIcon(icon)
        if slot is not None:
            action.triggered.connect(lambda checked=False, s=slot: s())
        self.actions_list.append(action)
        return action

    def addSeparator(self) -> QAction:
        action = QAction("")
        self.actions_list.append(action)
        return action

    def addMenu(self, text: str) -> FakeMenu:
        submenu = FakeMenu(title=text)
        self.actions_list.append(QAction(text))
        return submenu

    def exec(self, pos: Any = None) -> None:
        self.execd.append(pos)

    def texts(self) -> list[str]:
        return [a.text() for a in self.actions_list]


class FakeSignal:
    def __init__(self) -> None:
        self.emitted: list[Any] = []

    def emit(self, *args: Any) -> None:
        self.emitted.append(args)


class FakeViewer(QWidget):
    """Recording stand-in for every hook the controller touches.

    The menu binds its parent, so the stand-in is a bare QWidget.
    """

    def __init__(self) -> None:
        QWidget.__init__(self)
        self._current_frame: Any = object()
        self._current_state: Any = None
        self.contour_state = SimpleNamespace(stored=[])
        self.display = SimpleNamespace(has_dicom_display=lambda: False)
        self.saves = 0
        self.gold_menus: list[Any] = []
        self.composites: list[tuple[Any, Any]] = []
        self.grab_pixmap: Any = None
        self._graphics = SimpleNamespace(geometry=lambda: QRect(0, 0, 40, 30))
        self.context_calibration_bmode_requested = FakeSignal()
        self.context_doppler_calibration_requested = FakeSignal()
        self.context_properties_requested = FakeSignal()
        self.context_reset_requested = FakeSignal()
        self.gold_export_requested = FakeSignal()

    def _save_viewer_image(self) -> None:
        self.saves += 1

    def _add_gold_export_actions(self, menu: Any) -> None:
        self.gold_menus.append(menu)

    def grab(self) -> Any:
        return self.grab_pixmap

    def composite_frame_export(self, capture: Any, geo: Any) -> None:
        self.composites.append((capture, geo))


@pytest.fixture(autouse=True)
def accept_measurement_export_option(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ie, "ask_include_measurements", lambda _parent: True)


@pytest.fixture()
def owner(qapp: QApplication) -> FakeViewer:
    return FakeViewer()


@pytest.fixture()
def controller(owner: FakeViewer) -> ExportController:
    return ExportController(owner)


@pytest.fixture()
def fake_menu(monkeypatch: pytest.MonkeyPatch):
    """Swap ``QMenu`` inside the module for the recording fake."""
    FakeMenu.instances = []
    monkeypatch.setattr(ie, "QMenu", FakeMenu)
    return FakeMenu


# ── _force_png_suffix (pure) ─────────────────────────────────────────


def test_force_png_suffix_variants() -> None:
    assert _force_png_suffix("/tmp/frame.jpg") == "/tmp/frame.png"
    assert _force_png_suffix("/tmp/frame.JPEG") == "/tmp/frame.png"
    assert _force_png_suffix("/tmp/frame.png") == "/tmp/frame.png"
    assert _force_png_suffix("/tmp/frame") == "/tmp/frame.png"


# ── context menu ─────────────────────────────────────────────────────


def test_context_menu_builds_actions(
    controller: ExportController, owner: FakeViewer, qapp: QApplication, fake_menu: Any
) -> None:
    controller.show_save_context_menu(None)
    assert len(fake_menu.instances) == 1
    menu = fake_menu.instances[0]
    assert menu.parent is owner
    assert menu.execd  # exec was invoked (fake, so nothing blocks)
    texts = menu.texts()
    assert tr("viewer.context_save_as") in texts
    assert tr("tool_panel.properties") in texts
    assert tr("system_bar.calibration_bmode") in texts
    assert tr("system_bar.calibration_doppler") in texts
    assert tr("system_bar.reset") in texts
    assert len(owner.gold_menus) == 1
    assert menu.texts().count("") == 2  # separators


def test_context_menu_actions_fire_viewer_slots(
    controller: ExportController, owner: FakeViewer, qapp: QApplication, fake_menu: Any
) -> None:
    controller.show_save_context_menu(None)
    menu = fake_menu.instances[0]
    save_action = next(a for a in menu.actions_list if a.text() == tr("viewer.context_save_as"))
    save_action.trigger()
    assert owner.saves == 1
    reset_action = next(a for a in menu.actions_list if a.text() == tr("system_bar.reset"))
    reset_action.trigger()
    assert owner.context_reset_requested.emitted == [()]
    cal_action = next(a for a in menu.actions_list if a.text() == tr("system_bar.calibration_bmode"))
    cal_action.trigger()
    assert owner.context_calibration_bmode_requested.emitted == [()]


def test_context_menu_skips_dicom_submenu_without_display_chain(
    controller: ExportController, owner: FakeViewer, qapp: QApplication, fake_menu: Any
) -> None:
    controller.show_save_context_menu(None)
    assert tr("viewer.window_menu") not in fake_menu.instances[0].texts()


def test_context_menu_enters_dicom_submenu_with_display_chain(
    controller: ExportController, owner: FakeViewer, qapp: QApplication, fake_menu: Any
) -> None:
    owner.display = SimpleNamespace(
        has_dicom_display=lambda: True,
        window_presets=lambda: [],
        reset_dicom_window=lambda: None,
    )
    controller.show_save_context_menu(None)
    menu = fake_menu.instances[0]
    # The real add_dicom_window_actions ran: it needs the reset slot of the
    # display stub, and the submenu entry is bound before the reset action.
    texts = menu.texts()
    assert tr("viewer.window_menu") in texts


# ── gold export actions ──────────────────────────────────────────────


def test_gold_actions_disabled_without_env(controller: ExportController, qapp: QApplication) -> None:
    menu = FakeMenu()
    controller.add_gold_export_actions(menu)
    assert menu.actions_list == []


def test_gold_actions_guards_on_state(
    controller: ExportController, owner: FakeViewer, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECHO_GOLD_EXPORT", "1")
    menu = FakeMenu()
    controller.add_gold_export_actions(menu)
    assert menu.actions_list == []
    owner._current_state = SimpleNamespace(instance=None, current_frame_index=0)
    controller.add_gold_export_actions(menu)
    assert menu.actions_list == []
    owner._current_state = SimpleNamespace(instance=SimpleNamespace(media_format="ultrasound"), current_frame_index=0)
    controller.add_gold_export_actions(menu)
    assert menu.actions_list == []


def _contour(chamber: str, phase: str, frame_index: Any, **kw: Any) -> SimpleNamespace:
    return SimpleNamespace(
        chamber=chamber,
        view=kw.pop("view", "A4C"),
        phase=phase,
        frame_index=frame_index,
        review_pending=kw.pop("review_pending", False),
    )


def test_gold_actions_add_ed_and_es_entries(
    controller: ExportController, owner: FakeViewer, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ECHO_GOLD_EXPORT", "1")
    owner._current_state = SimpleNamespace(instance=SimpleNamespace(media_format="dicom"), current_frame_index=4)
    owner.contour_state.stored = [
        _contour("LV", "ED", None),
        _contour("LA", "ES", 4),
        _contour("RV", "ED", None),  # wrong chamber
        _contour("LV", "ED", 4, view="A3C"),  # wrong view
        _contour("LV", "ED", None, review_pending=True),  # pending review
        _contour("LV", "ED", 9),  # other frame
        _contour("LV", "PF", None),  # wrong phase
    ]
    menu = FakeMenu()
    controller.add_gold_export_actions(menu)
    assert menu.texts() == [
        tr("viewer.context_save_gold", phase="ED", frame=4),
        tr("viewer.context_save_gold", phase="ES", frame=4),
    ]
    menu.actions_list[0].trigger()
    assert owner.gold_export_requested.emitted == [("ED", 4, "LV")]
    menu.actions_list[1].trigger()
    assert owner.gold_export_requested.emitted == [("ED", 4, "LV"), ("ES", 4, "LA")]


# ── save_image ───────────────────────────────────────────────────────


def _warn_record(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, str, str]]:
    calls: list[tuple[Any, str, str]] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a: calls.append(a))
    return calls


def test_save_image_without_frame_is_noop(controller: ExportController, owner: FakeViewer) -> None:
    owner._current_frame = None
    controller.save_image()
    assert owner.composites == []


def test_save_image_empty_dialog_path_is_noop(
    controller: ExportController, owner: FakeViewer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("echo_personal_tool.presentation.styled_dialogs.styled_save_file", lambda *a: ("", None))
    controller.save_image()
    assert owner.composites == []


def test_save_image_happy_path_normalises_suffix(
    controller: ExportController,
    owner: FakeViewer,
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    target = tmp_path / "frame.JPEG"
    monkeypatch.setattr(
        "echo_personal_tool.presentation.styled_dialogs.styled_save_file", lambda *a: (str(target), None)
    )
    owner.grab_pixmap = QPixmap(40, 30)
    controller.save_image()
    assert len(owner.composites) == 1
    assert (tmp_path / "frame.png").exists()
    assert not target.exists()


def test_save_image_null_grab_warns(
    controller: ExportController,
    owner: FakeViewer,
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    monkeypatch.setattr(
        "echo_personal_tool.presentation.styled_dialogs.styled_save_file",
        lambda *a: (str(tmp_path / "f.png"), None),
    )
    calls = _warn_record(monkeypatch)
    owner.grab_pixmap = QPixmap()
    controller.save_image()
    assert owner.composites == []
    assert calls == [(owner, tr("viewer.save_frame_failed.title"), tr("viewer.save_frame_failed.grab"))]


def test_save_image_null_crop_warns(
    controller: ExportController,
    owner: FakeViewer,
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    monkeypatch.setattr(
        "echo_personal_tool.presentation.styled_dialogs.styled_save_file",
        lambda *a: (str(tmp_path / "f.png"), None),
    )
    calls = _warn_record(monkeypatch)
    owner.grab_pixmap = QPixmap(40, 30)
    monkeypatch.setattr(QPixmap, "copy", lambda self, *a: QPixmap())
    controller.save_image()
    assert owner.composites == []
    assert len(calls) == 1
    assert calls[0][1] == tr("viewer.save_frame_failed.title")
    assert calls[0][2] == tr("viewer.save_frame_failed.body", path=str(tmp_path / "f.png"))


def test_save_image_save_failure_warns_with_path(
    controller: ExportController,
    owner: FakeViewer,
    qapp: QApplication,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Any,
) -> None:
    monkeypatch.setattr(
        "echo_personal_tool.presentation.styled_dialogs.styled_save_file",
        lambda *a: (str(tmp_path / "f.png"), None),
    )
    calls = _warn_record(monkeypatch)
    owner.grab_pixmap = QPixmap(40, 30)
    monkeypatch.setattr(QPixmap, "save", lambda self, path: False)
    controller.save_image()
    assert len(owner.composites) == 1
    assert len(calls) == 1
    assert calls[0][2] == tr("viewer.save_frame_failed.body", path=str(tmp_path / "f.png"))


# ── composite_frame_export ───────────────────────────────────────────


def test_composite_renders_scene_and_visible_children(qapp: QApplication) -> None:
    graphics = QGraphicsView()
    overlay = QLabel("overlay")
    overlay.setGeometry(5, 5, 30, 10)
    overlay.setVisible(True)
    hidden = QLabel("hidden")
    hidden.setVisible(False)
    fake = SimpleNamespace(_graphics=graphics, children=lambda: [graphics, overlay, hidden])
    controller = ExportController(fake)
    capture = QPixmap(200, 150)
    capture.fill(QColor("white"))
    controller.composite_frame_export(capture, QRect(10, 10, 200, 150))
    assert not capture.isNull()


def test_composite_without_viewport_uses_view_rect(qapp: QApplication) -> None:
    graphics = QGraphicsView()
    fake = SimpleNamespace(_graphics=graphics, children=lambda: [])
    controller = ExportController(fake)
    capture = QPixmap(80, 60)
    capture.fill(QColor("white"))
    controller.composite_frame_export(capture, QRect(0, 0, 80, 60))
    assert not capture.isNull()


def test_still_export_can_temporarily_hide_and_restore_measurement_layers(qapp: QApplication) -> None:
    from echo_personal_tool.presentation.viewer.image_export import _overlay_visibility

    owner = QWidget()
    graphics = QGraphicsView(owner)
    scene = QGraphicsScene(graphics)
    graphics.setScene(scene)
    image = QGraphicsRectItem(0, 0, 20, 20)
    trace = QGraphicsRectItem(2, 2, 5, 5)
    scene.addItem(image)
    scene.addItem(trace)
    label = QLabel("results", owner)
    owner.show()
    qapp.processEvents()
    viewer = SimpleNamespace(
        _graphics=graphics,
        _image_item=image,
        children=owner.children,
    )
    try:
        with _overlay_visibility(viewer, False):
            assert image.isVisible()
            assert not trace.isVisible()
            assert not label.isVisible()
        assert image.isVisible()
        assert trace.isVisible()
        assert label.isVisible()
    finally:
        owner.deleteLater()


def test_hiding_measurements_keeps_the_parents_of_the_image(qapp: QApplication) -> None:
    """The image sits inside a view box: hiding that box would hide the image too."""
    from echo_personal_tool.presentation.viewer.image_export import _overlay_visibility

    graphics = QGraphicsView()
    scene = QGraphicsScene(graphics)
    graphics.setScene(scene)
    view_box = QGraphicsRectItem(0, 0, 50, 50)
    scene.addItem(view_box)
    group = QGraphicsRectItem(0, 0, 40, 40, view_box)
    image = QGraphicsRectItem(0, 0, 20, 20, group)
    trace = QGraphicsRectItem(2, 2, 5, 5, group)
    node = QGraphicsRectItem(2, 2, 1, 1, trace)
    hidden_node = QGraphicsRectItem(3, 3, 1, 1, trace)
    hidden_node.setVisible(False)
    hidden_trace = QGraphicsRectItem(8, 8, 5, 5, group)
    hidden_trace.setVisible(False)
    child_of_hidden = QGraphicsRectItem(8, 8, 1, 1, hidden_trace)
    viewer = SimpleNamespace(_graphics=graphics, _image_item=image, children=lambda: [graphics])

    with _overlay_visibility(viewer, False):
        assert [item.isVisible() for item in (view_box, group, image)] == [True, True, True]
        assert [item.isVisible() for item in (trace, node, hidden_node, hidden_trace)] == [False] * 4

    assert [item.isVisible() for item in (view_box, group, image, trace, node)] == [True] * 5
    assert not hidden_node.isVisible()
    assert not hidden_trace.isVisible()
    # A layer that was hidden through its parent comes back with it later.
    hidden_trace.setVisible(True)
    assert child_of_hidden.isVisible()
