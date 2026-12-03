"""Unit tests for assembling the contour and caliper owners (seam 142).

``presentation.viewer.init_contours_calipers.build_viewer_contours_calipers``
is the second phase of ``ViewerWidget.__init__``: the contour owner and its
theme pens, the measurement/undo state, the label-picker owner, the narrow
controller providers, the armed-next chain, the zoom owner and the
drag / magnetic-snap slots.  Assertions go through the public widget API
and the declared ``contract`` seam.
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


def test_the_constructor_delegates_the_contour_caliper_phase(monkeypatch) -> None:
    import echo_personal_tool.presentation.viewer_widget as viewer_module
    from echo_personal_tool.presentation.viewer.init_contours_calipers import build_viewer_contours_calipers

    calls: list[object] = []

    def recorder(widget):
        calls.append(widget)
        return build_viewer_contours_calipers(widget)

    monkeypatch.setattr(viewer_module, "build_viewer_contours_calipers", recorder)

    w = viewer_module.ViewerWidget()
    try:
        assert calls == [w]
    finally:
        w.close()
        w.deleteLater()


def test_the_contour_owner_and_zoom_owner_are_built(viewer) -> None:
    from echo_personal_tool.presentation.viewer.contours import ViewerContours
    from echo_personal_tool.presentation.viewer.label_picker_owner import ViewerLabelPicker
    from echo_personal_tool.presentation.viewer.zoom import ViewerZoom

    assert isinstance(viewer.contour_state, ViewerContours)
    assert isinstance(viewer.label_picker_owner, ViewerLabelPicker)
    assert isinstance(viewer.zoom, ViewerZoom)
    assert viewer.radial_controller is None
    assert viewer.contract.contour_items == []
    assert viewer.contract.stored_contours == []


def test_contour_pens_follow_the_theme_tokens(viewer) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor

    from echo_personal_tool.presentation import dark_theme

    tokens = dark_theme.get_theme_tokens()
    manual = viewer.contract.contour_pen_manual
    assert manual.color() == QColor(tokens["overlay.contour.manual"])
    assert manual.widthF() == 2
    assert viewer.contract.contour_pen_ai.color() == QColor(tokens["overlay.contour.auto"])
    assert viewer.contract.contour_pen_model.color() == QColor(tokens["overlay.contour.model"])
    mitral = viewer.contract.contour_pen_ma
    assert mitral.style() == Qt.PenStyle.DashLine
    assert mitral.widthF() == 1


def test_measurement_and_drag_slots_start_idle(viewer) -> None:
    from echo_personal_tool.presentation.viewer.init_contours_calipers import (
        MAGNETIC_RELEASE_MAX_RADIAL_PX,
    )

    assert viewer.contract.stored_linear_measurements == {}
    assert viewer.contract.caliper_sequence == []
    assert viewer.contract.drag_session is None
    assert viewer.contract.zone_drag_active is False
    assert viewer.contract.syncing_state is False
    assert viewer.contract.caliper_line_width == 2.0
    assert viewer.contract.show_crosshair is True
    assert viewer.contract.show_panel_frames is False
    assert viewer.contract.panel_frame_items == []
    assert MAGNETIC_RELEASE_MAX_RADIAL_PX == 15.0
