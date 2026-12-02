"""Unit tests for assembling the viewer stack and start page (seam 102).

``presentation.window.init_viewer_stack.build_viewer_stack`` creates the
ultrasound viewer, connects it to the controller and presenter, builds
the start page with its actions, assembles ``viewerStack`` (viewer +
CT/MR surface + start page + loading overlay) and seeds saved-records
state.  Assertions use public Qt introspection only.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QStackedWidget

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_the_delegate_forwards_the_window_and_view_coordinator(monkeypatch, make_main_window) -> None:
    import echo_personal_tool.presentation.main_window as main_window_module
    from echo_personal_tool.presentation.window.init_viewer_stack import build_viewer_stack

    calls: list[tuple[object, object]] = []

    def recorder(window, coordinator):
        calls.append((window, coordinator))
        return build_viewer_stack(window, None)

    monkeypatch.setattr(main_window_module, "build_viewer_stack", recorder)
    sentinel = object()

    window = make_main_window(view_coordinator=sentinel)

    assert calls == [(window, sentinel)]


def test_the_viewer_stack_hosts_the_viewer_start_page_and_overlay(
    make_main_window,
) -> None:
    from echo_personal_tool.presentation.start_page import StartPage
    from echo_personal_tool.presentation.study_loading_overlay import StudyLoadingOverlay
    from echo_personal_tool.presentation.viewer_widget import ViewerWidget

    window = make_main_window()

    viewer_stack = window.findChild(QStackedWidget, "viewerStack")
    assert viewer_stack is not None
    viewer = viewer_stack.findChild(ViewerWidget)
    start_page = viewer_stack.findChild(StartPage)
    overlay = viewer_stack.findChild(StudyLoadingOverlay)
    assert viewer is not None
    assert start_page is not None
    assert overlay is not None
    assert viewer_stack.currentWidget() is start_page


def test_the_loop_coordinator_is_parented_to_the_window(make_main_window) -> None:
    from echo_personal_tool.presentation.loop_coordinator import LoopCoordinator

    window = make_main_window()

    assert window.findChild(LoopCoordinator) is not None
