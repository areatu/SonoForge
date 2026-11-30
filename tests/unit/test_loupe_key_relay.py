"""Unit tests for the focus-scoped Z-key relay (seam 49).

``presentation.viewer.loupe_key_relay`` installs the loupe relay on the
viewer's window (never an application-wide filter), re-attaches it to the
focused control on every focus change (skipping WebEngine internals and the
graphics viewport) and frees it deterministically on removal.
Real QApplication and widgets; the viewer is a minimal QWidget with the
relay attributes.
"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from echo_personal_tool.presentation.viewer.graphics_items import _LoupeKeyRelay
from echo_personal_tool.presentation.viewer.loupe_key_relay import (
    install_loupe_key_relay,
    remove_loupe_key_relay,
    update_loupe_key_relay_focus,
)

pytestmark = pytest.mark.gui


@pytest.fixture()
def qapp():
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    yield app


class RelayViewer(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._loupe_key_relay = None
        self._loupe_focus_connection = None
        self._loupe_focus_widget = None
        self._loupe_window_target = None
        self._graphics = None
        self._update_loupe_key_relay_focus = self._update_focus

    def _update_focus(self, old, focused) -> None:
        update_loupe_key_relay_focus(self, old, focused)


def _fresh_viewer(qapp) -> RelayViewer:
    v = RelayViewer()
    v._loupe_key_relay = None
    v._loupe_focus_connection = None
    v._loupe_focus_widget = None
    v._loupe_window_target = None
    v.show()
    qapp.processEvents()
    return v


def test_install_creates_the_relay_on_the_window(qapp) -> None:
    shell = QWidget()  # the viewer lives inside a window in production
    v = _fresh_viewer(qapp)
    v.setParent(shell)
    qapp.processEvents()
    assert v.window() is shell and v.window() is not v
    install_loupe_key_relay(v)
    assert isinstance(v._loupe_key_relay, _LoupeKeyRelay)
    assert v._loupe_window_target is shell
    assert v._loupe_focus_connection is not None
    remove_loupe_key_relay(v)


def test_a_windowless_viewer_skips_the_window_target(qapp) -> None:
    v = _fresh_viewer(qapp)  # the viewer IS its own window
    install_loupe_key_relay(v)
    assert isinstance(v._loupe_key_relay, _LoupeKeyRelay)
    assert v._loupe_window_target is None
    assert v._loupe_focus_connection is not None
    remove_loupe_key_relay(v)


def test_install_is_idempotent(qapp) -> None:
    v = _fresh_viewer(qapp)
    install_loupe_key_relay(v)
    relay = v._loupe_key_relay
    install_loupe_key_relay(v)
    assert v._loupe_key_relay is relay
    remove_loupe_key_relay(v)


def test_install_without_an_app_is_a_no_op(qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    v = _fresh_viewer(qapp)
    monkeypatch.setattr(QApplication, "instance", lambda: None)
    install_loupe_key_relay(v)
    assert v._loupe_key_relay is None


def test_focus_follows_onto_a_plain_control(qapp) -> None:
    v = _fresh_viewer(qapp)
    install_loupe_key_relay(v)
    button = QLabel("focus me")
    button.show()
    qapp.processEvents()
    v._update_loupe_key_relay_focus(None, button)
    assert v._loupe_focus_widget is button
    remove_loupe_key_relay(v)
    assert v._loupe_focus_widget is None


def test_web_engine_controls_are_skipped(qapp) -> None:
    v = _fresh_viewer(qapp)
    install_loupe_key_relay(v)

    class FakeWebEngineMeta:
        def className(self) -> str:
            return "QtWebEngineCore::WebEngineView"

    class FakeWebEngineWidget:
        def metaObject(self):
            return FakeWebEngineMeta()

        def installEventFilter(self, *_a) -> None:  # must never be called
            raise AssertionError("relay attached to a WebEngine control")

    fake = FakeWebEngineWidget()
    v._update_loupe_key_relay_focus(None, fake)
    assert v._loupe_focus_widget is None
    remove_loupe_key_relay(v)


def test_the_graphics_viewport_is_skipped(qapp) -> None:
    v = _fresh_viewer(qapp)
    install_loupe_key_relay(v)
    from PySide6.QtWidgets import QGraphicsView

    graphics = QGraphicsView()
    v._graphics = graphics
    v._update_loupe_key_relay_focus(None, graphics.viewport())
    assert v._loupe_focus_widget is None
    v._update_loupe_key_relay_focus(None, graphics)
    assert v._loupe_focus_widget is None
    remove_loupe_key_relay(v)


def test_a_stale_cplusplus_object_is_dropped(qapp) -> None:
    v = _fresh_viewer(qapp)
    install_loupe_key_relay(v)
    gone = QLabel("doomed")
    gone.show()
    qapp.processEvents()
    v._update_loupe_key_relay_focus(None, gone)
    assert v._loupe_focus_widget is gone
    gone.deleteLater()
    qapp.processEvents()
    v._update_loupe_key_relay_focus(gone, None)  # must not raise on the dead widget
    assert v._loupe_focus_widget is None
    remove_loupe_key_relay(v)


def test_removal_without_a_relay_is_safe(qapp) -> None:
    v = _fresh_viewer(qapp)
    remove_loupe_key_relay(v)  # must not raise
    assert v._loupe_key_relay is None


def test_removal_clears_every_target(qapp) -> None:
    v = _fresh_viewer(qapp)
    install_loupe_key_relay(v)
    button = QLabel("focused")
    button.show()
    qapp.processEvents()
    v._update_loupe_key_relay_focus(None, button)
    relay = v._loupe_key_relay
    remove_loupe_key_relay(v)
    assert v._loupe_key_relay is None
    assert v._loupe_focus_connection is None
    assert v._loupe_focus_widget is None
    assert v._loupe_window_target is None
    assert relay._viewer is None
