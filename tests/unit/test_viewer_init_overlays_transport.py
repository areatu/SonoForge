"""Unit tests for assembling the overlays and the transport (seam 143).

``presentation.viewer.init_overlays_transport.build_viewer_overlays_transport``
is the last phase of ``ViewerWidget.__init__``: the PHI filter, the overlay
labels, the owner-scoped overlay / magnifier / debug controllers, the loop
controls, the display owner, the cine transport, the layout with the ECG
strip and the hint strip, and the graphics event filters.  Assertions use
public Qt introspection, the public widget API and the ``contract`` seam.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


@pytest.fixture
def viewer():
    from echo_personal_tool.presentation.viewer_widget import ViewerWidget

    w = ViewerWidget()
    yield w
    w.close()
    w.deleteLater()


@pytest.mark.parametrize("loop_controls", [True, False])
def test_the_constructor_delegates_the_overlay_transport_phase(monkeypatch, loop_controls) -> None:
    import echo_personal_tool.presentation.viewer_widget as viewer_module
    from echo_personal_tool.presentation.viewer.init_overlays_transport import build_viewer_overlays_transport

    calls: list[tuple[object, bool]] = []

    def recorder(widget, *, loop_controls):
        calls.append((widget, loop_controls))
        return build_viewer_overlays_transport(widget, loop_controls=loop_controls)

    monkeypatch.setattr(viewer_module, "build_viewer_overlays_transport", recorder)

    w = viewer_module.ViewerWidget(loop_controls=loop_controls)
    try:
        assert calls == [(w, loop_controls)]
    finally:
        w.close()
        w.deleteLater()


def test_the_layout_stacks_graphics_ecg_strip_and_transport(viewer) -> None:
    layout = viewer.layout()
    assert layout.count() == 3
    assert layout.itemAt(0).widget() is viewer.contract.graphics
    assert layout.itemAt(1).widget() is viewer.contract.ecg_strip
    assert layout.itemAt(2).widget() is viewer.transport.bar
    assert not viewer.contract.ecg_strip.isVisible()


def test_overlay_labels_start_hidden_and_mouse_transparent(viewer) -> None:
    from PySide6.QtCore import Qt

    overlay = viewer.contract.overlay_label
    results = viewer.contract.results_overlay_label
    assert not overlay.isVisibleTo(viewer)
    assert overlay.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    assert not results.isVisibleTo(viewer)
    assert results.accessibleName()
    assert viewer.results_overlay_controller is not None


def test_the_hint_strip_lives_in_the_graphics_viewport(viewer) -> None:
    from echo_personal_tool.presentation.viewer.init_overlays_transport import HINT_BAR_HEIGHT

    hint = viewer.contract.hint_bar
    assert hint.objectName() == "viewerHintBar"
    assert hint.parent() is viewer.contract.graphics.viewport()
    assert hint.height() == HINT_BAR_HEIGHT

    viewer.set_hint("Click the first point")
    assert hint.text() == "Click the first point"
    assert hint.isVisibleTo(viewer.contract.graphics.viewport())
    viewer.set_hint("")
    assert not hint.isVisibleTo(viewer.contract.graphics.viewport())


def test_owner_scoped_controllers_are_inventoried(viewer) -> None:
    assert viewer.qh3_controller_inventory() == [
        "ResultsOverlayController",
        "TagsOverlayController",
        "MagnifierController",
        "DebugOverlayController",
    ]
    assert viewer.magnifier_controller is not None
    assert viewer.get_viewer_context() is not None


def test_phi_masking_and_display_owner_are_ready(viewer) -> None:
    from echo_personal_tool.presentation.viewer.display import ViewerDisplay

    assert viewer.phi_masking_enabled is True
    assert isinstance(viewer.display, ViewerDisplay)


def test_graphics_events_are_filtered_by_the_widget(viewer) -> None:
    from PySide6.QtCore import Qt

    graphics = viewer.contract.graphics
    assert graphics.hasMouseTracking()
    assert graphics.viewport().hasMouseTracking()
    assert graphics.focusPolicy() == Qt.FocusPolicy.WheelFocus
