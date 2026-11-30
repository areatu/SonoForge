"""Narrow application-controller providers (extracted from ViewerWidget).

Replaces the untyped ``_controller_ref`` poked onto the widget by
MainWindow/PresenterView (issue 420 follow-up, slice 1): each callback is
exactly the one piece of the application controller this widget needs, set
explicitly instead of discovered through ``hasattr``.  The widget-side
setters live on ViewerWidget; this module only initialises the slots and the
tool controllers that are widget-scoped from birth.
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.presentation.viewer.calibration_press import CalibrationPressController
from echo_personal_tool.presentation.viewer.compare_press import ComparisonPressController
from echo_personal_tool.presentation.viewer.image_export import ExportController
from echo_personal_tool.presentation.viewer.keyboard_dispatch import KeyboardDispatcher
from echo_personal_tool.presentation.viewer.vessel_tools import VesselToolsController


def init_controller_providers(v: Any) -> None:
    """Reset the provider slots and construct the widget-scoped controllers."""
    v._last_segment_roi_provider = None
    v._fusion_result_provider = None
    v._la_assist_request = None
    v._la_assist_ready_signal = None
    v._la_assist_connected = False
    #: Key-event routing (shortcut matching and dispatch order) lives in
    #: ``viewer.keyboard_dispatch.KeyboardDispatcher``; the widget keeps
    #: only the Qt overrides as delegates.
    v._keyboard_dispatcher = KeyboardDispatcher(v)
    #: Two-step comparison-tool workflows (``viewer.compare_press``).
    v._compare_press_controller = ComparisonPressController(v)
    v._calibration_press_controller = CalibrationPressController()
    v._vessel_tools_controller = VesselToolsController(v)
    v._export_controller = ExportController(v)
