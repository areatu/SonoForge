"""Unit tests for finishing main-window construction (seam 103).

``presentation.window.init_finish.finish_window_init`` builds the tool
panel, syncs initial viewer/overlay/display-control state, wires
preferences and UI callbacks, installs the radial controller, populates
the status bar (persistence, research-use-only and version badges) and
opens the initial empty tab.  Assertions use public Qt introspection.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QLabel

from echo_personal_tool import __version__

pytestmark = pytest.mark.gui


@pytest.fixture(scope="module", autouse=True)
def _qapp():
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app


def test_the_delegate_finishes_constructing_the_window(monkeypatch, make_main_window) -> None:
    import echo_personal_tool.presentation.main_window as main_window_module
    from echo_personal_tool.presentation.window.init_finish import finish_window_init

    calls: list[object] = []

    def recorder(window):
        calls.append(window)
        return finish_window_init(window)

    monkeypatch.setattr(main_window_module, "finish_window_init", recorder)

    window = make_main_window()

    assert calls == [window]


def test_the_status_bar_carries_the_permanent_badges(make_main_window) -> None:
    window = make_main_window()

    status_bar = window.statusBar()
    assert status_bar is not None
    texts = [label.text() for label in status_bar.findChildren(QLabel)]
    assert f"SonoForge {__version__}" in texts
    assert len(texts) >= 3


def test_the_window_starts_with_one_empty_tab_and_radial_controller(
    make_main_window,
) -> None:
    from echo_personal_tool.presentation.tab_bar import TabStrip
    from echo_personal_tool.presentation.viewer_widget import ViewerWidget

    window = make_main_window()

    tab_strip = window.findChild(TabStrip)
    viewer = window.findChild(ViewerWidget)
    assert tab_strip is not None
    assert tab_strip.tab_count() == 1
    assert viewer is not None
    assert viewer.radial_controller is not None
