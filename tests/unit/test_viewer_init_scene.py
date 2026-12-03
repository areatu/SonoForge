"""Unit tests for assembling the viewer scene (seam 141).

``presentation.viewer.init_scene.build_viewer_scene`` is the first phase
of ``ViewerWidget.__init__``: the graphics widget with its aspect-locked
view box and image item, the Doppler / M-mode controllers (their signals
are re-emitted by the widget) and the speckle / sensitivity overlays.  The
assertions use the public widget API and the declared ``contract`` seam.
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


def test_the_constructor_delegates_the_scene_phase(monkeypatch) -> None:
    import echo_personal_tool.presentation.viewer_widget as viewer_module
    from echo_personal_tool.presentation.viewer.init_scene import build_viewer_scene

    calls: list[object] = []

    def recorder(widget):
        calls.append(widget)
        return build_viewer_scene(widget)

    monkeypatch.setattr(viewer_module, "build_viewer_scene", recorder)

    w = viewer_module.ViewerWidget()
    try:
        assert calls == [w]
    finally:
        w.close()
        w.deleteLater()


def test_the_view_box_hosts_the_image_item(viewer) -> None:
    from echo_personal_tool.presentation.viewer.graphics_items import ContourViewBox

    view = viewer.overlay_view
    assert isinstance(view, ContourViewBox)
    assert view is viewer.contract.view
    assert viewer.contract.image_item in view.addedItems
    # the graphics widget is the first item of the viewer's own layout
    assert viewer.layout().itemAt(0).widget() is viewer.contract.graphics


def test_the_modality_controllers_are_owned_by_the_widget(viewer) -> None:
    from echo_personal_tool.presentation.viewer.doppler_controller import DopplerController
    from echo_personal_tool.presentation.viewer.mmode_controller import MModeController

    assert isinstance(viewer.doppler, DopplerController)
    assert isinstance(viewer.mmode, MModeController)
    assert viewer.doppler.parent() is viewer
    assert viewer.mmode.parent() is viewer


def test_controller_signals_are_re_emitted_by_the_widget(viewer) -> None:
    markers: list[object] = []
    lines: list[tuple[object, object]] = []
    viewer.doppler_markers_changed.connect(markers.append)
    viewer.mmode_line_completed.connect(lambda start, end: lines.append((start, end)))

    payload = object()
    viewer.doppler.markers_changed.emit(payload)
    viewer.mmode.line_completed.emit((1.0, 2.0), (3.0, 4.0))

    assert markers == [payload]
    assert lines == [((1.0, 2.0), (3.0, 4.0))]


def test_overlays_and_caliper_slots_start_idle(viewer) -> None:
    from echo_personal_tool.presentation.viewer.init_scene import VERTICAL_CALIPER_LABELS

    assert not viewer.contract.speckle_overlay.isVisible()
    assert viewer.contract.vessel_sensitivity is not None
    assert viewer.contract.linear_caliper_line_item is None
    assert viewer.contract.calibration_line_item is None
    assert viewer.contract.current_state is None
    # the vertical label set is a per-widget copy: M-mode may extend it
    labels = viewer.contract.vertical_caliper_labels
    assert labels == set(VERTICAL_CALIPER_LABELS)
    labels.add("X")
    assert "X" not in VERTICAL_CALIPER_LABELS
