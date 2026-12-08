"""The extracted widget mixins remain part of their public facades."""

from __future__ import annotations

import pytest

from echo_personal_tool.presentation.main_window import MainWindow
from echo_personal_tool.presentation.viewer.mixins.contour_editing import ViewerContourEditingMixin
from echo_personal_tool.presentation.viewer.mixins.contours import ViewerContoursMixin
from echo_personal_tool.presentation.viewer.mixins.display import ViewerDisplayMixin
from echo_personal_tool.presentation.viewer.mixins.drag import ViewerDragMixin
from echo_personal_tool.presentation.viewer.mixins.input import ViewerInputMixin
from echo_personal_tool.presentation.viewer.mixins.interaction import ViewerInteractionMixin
from echo_personal_tool.presentation.viewer.mixins.measurement import ViewerMeasurementMixin
from echo_personal_tool.presentation.viewer.mixins.tools import ViewerToolsMixin
from echo_personal_tool.presentation.viewer_widget import ViewerWidget
from echo_personal_tool.presentation.window.mixins.app_events import WindowAppEventsMixin
from echo_personal_tool.presentation.window.mixins.chrome import WindowChromeMixin
from echo_personal_tool.presentation.window.mixins.focus import WindowFocusMixin
from echo_personal_tool.presentation.window.mixins.layout import WindowLayoutMixin
from echo_personal_tool.presentation.window.mixins.measurement_actions import WindowMeasurementActionsMixin
from echo_personal_tool.presentation.window.mixins.mmode import WindowMmodeMixin
from echo_personal_tool.presentation.window.mixins.prepared_anatomy import WindowPreparedAnatomyMixin
from echo_personal_tool.presentation.window.mixins.session import WindowSessionMixin
from echo_personal_tool.presentation.window.mixins.shortcuts import WindowShortcutsMixin
from echo_personal_tool.presentation.window.mixins.tabs import WindowTabsMixin
from echo_personal_tool.presentation.window.mixins.tool_panel import WindowToolPanelMixin
from echo_personal_tool.presentation.window.mixins.tools import WindowToolsMixin
from echo_personal_tool.presentation.window.mixins.viewer_events import WindowViewerEventsMixin


@pytest.mark.parametrize(
    ("owner", "mixin"),
    [
        (ViewerWidget, ViewerContourEditingMixin),
        (ViewerWidget, ViewerContoursMixin),
        (ViewerWidget, ViewerDisplayMixin),
        (ViewerWidget, ViewerDragMixin),
        (ViewerWidget, ViewerInputMixin),
        (ViewerWidget, ViewerInteractionMixin),
        (ViewerWidget, ViewerMeasurementMixin),
        (ViewerWidget, ViewerToolsMixin),
        (MainWindow, WindowAppEventsMixin),
        (MainWindow, WindowChromeMixin),
        (MainWindow, WindowFocusMixin),
        (MainWindow, WindowLayoutMixin),
        (MainWindow, WindowMeasurementActionsMixin),
        (MainWindow, WindowMmodeMixin),
        (MainWindow, WindowPreparedAnatomyMixin),
        (MainWindow, WindowSessionMixin),
        (MainWindow, WindowShortcutsMixin),
        (MainWindow, WindowTabsMixin),
        (MainWindow, WindowToolPanelMixin),
        (MainWindow, WindowToolsMixin),
        (MainWindow, WindowViewerEventsMixin),
    ],
)
def test_widget_facade_includes_extracted_mixin(owner: type, mixin: type) -> None:
    assert issubclass(owner, mixin)
