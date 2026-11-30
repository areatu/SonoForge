"""Unit tests for the controller provider initialisation (seam 53).

``presentation.viewer.controller_providers.init_controller_providers``
resets the narrow application-controller slots (no ``_controller_ref``)
and constructs the widget-scoped tool controllers on the viewer.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QWidget

from echo_personal_tool.presentation.viewer.controller_providers import init_controller_providers
from echo_personal_tool.presentation.viewer.image_export import ExportController
from echo_personal_tool.presentation.viewer.keyboard_dispatch import KeyboardDispatcher
from echo_personal_tool.presentation.viewer.vessel_tools import VesselToolsController

pytestmark = pytest.mark.gui


@pytest.fixture()
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


def test_the_slots_start_empty(qapp) -> None:
    v = QWidget()
    init_controller_providers(v)
    assert v._last_segment_roi_provider is None
    assert v._fusion_result_provider is None
    assert v._la_assist_request is None
    assert v._la_assist_ready_signal is None
    assert v._la_assist_connected is False


def test_the_widget_scoped_controllers_are_constructed(qapp) -> None:
    v = QWidget()
    init_controller_providers(v)
    assert isinstance(v._keyboard_dispatcher, KeyboardDispatcher)
    assert isinstance(v._vessel_tools_controller, VesselToolsController)
    assert isinstance(v._export_controller, ExportController)
    assert v._compare_press_controller is not None
    assert v._calibration_press_controller is not None


def test_reinit_replaces_the_controllers(qapp) -> None:
    v = QWidget()
    init_controller_providers(v)
    first = v._keyboard_dispatcher
    init_controller_providers(v)
    assert v._keyboard_dispatcher is not first
    assert v._la_assist_connected is False  # the LA-assist wiring resets too
