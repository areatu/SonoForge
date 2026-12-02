"""Unit tests for assembling the window chrome (seam 101).

``application… → presentation.window.init_chrome.build_window_chrome``
builds the static furniture of ``MainWindow``: central widget + root
layout, system bar, custom title bar with the tab strip, the main
stack, the thumbnail gallery and the content splitter.  ``__init__``
delegates to it; the assertions use public Qt introspection only.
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


def test_the_delegate_builds_the_chrome_for_the_real_window(monkeypatch, make_main_window) -> None:
    import echo_personal_tool.presentation.main_window as main_window_module
    from echo_personal_tool.presentation.window.init_chrome import build_window_chrome

    calls: list[object] = []

    def recorder(window):
        calls.append(window)
        return build_window_chrome(window)

    monkeypatch.setattr(main_window_module, "build_window_chrome", recorder)

    window = make_main_window()

    assert calls == [window]


def test_the_built_window_carries_the_chrome_widgets(make_main_window) -> None:
    from echo_personal_tool.presentation.system_bar import SystemBar
    from echo_personal_tool.presentation.tab_bar import TabStrip
    from echo_personal_tool.presentation.thumbnail_gallery import ThumbnailGalleryWidget
    from echo_personal_tool.presentation.window_chrome import WindowTitleBar

    window = make_main_window()

    assert window.findChild(SystemBar) is not None
    assert window.findChild(WindowTitleBar) is not None
    assert window.findChild(TabStrip) is not None
    assert window.findChild(ThumbnailGalleryWidget) is not None
    # the root layout hosts the title bar, the system bar and the main stack
    assert window.centralWidget().layout().count() == 3


def test_the_title_bar_hosts_the_tab_strip(make_main_window) -> None:
    from echo_personal_tool.presentation.tab_bar import TabStrip
    from echo_personal_tool.presentation.window_chrome import WindowTitleBar

    window = make_main_window()

    title_bar = window.findChild(WindowTitleBar)
    tab_strip = window.findChild(TabStrip)
    assert title_bar is not None and tab_strip is not None
    assert title_bar.tab_strip is tab_strip
