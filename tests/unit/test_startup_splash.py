"""Actual startup checkpoints, early-import boundary and first-paint hand-off."""

from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from echo_personal_tool.application.localization import set_language, tr
from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.busy_indicator import BusySpinner
from echo_personal_tool.presentation.startup_splash import STAGES, StartupSplash

pytestmark = pytest.mark.gui


@pytest.fixture
def splash(qtbot):
    set_language("ru")
    widget = StartupSplash(UserPreferences(theme_mode="graphite", reduce_motion=True))
    qtbot.addWidget(widget)
    yield widget
    widget.finish()


def test_compact_card_has_real_version_translations_and_no_percentage(splash):
    from echo_personal_tool import __version__

    splash.stage("workspace")
    splash.present()
    assert (splash.width(), splash.height()) == (420, 260)
    texts = [label.text() for label in splash.findChildren(QLabel)]
    assert any(__version__ in text for text in texts)
    assert not any("%" in text for text in texts)
    assert splash.accessibleName() == tr("splash.workspace")
    assert splash.findChild(QLabel, "splashMarker_graphics").text() == "✓"
    assert splash.findChild(QLabel, "splashMarker_window").text() == "·"
    assert not splash.windowFlags() & Qt.WindowType.WindowStaysOnTopHint
    assert not splash.grab().isNull()


def test_stage_never_advances_on_a_timer(splash, qtbot):
    splash.stage("services")
    splash.present()
    qtbot.wait(120)
    assert splash.accessibleName() == tr("splash.services")
    assert splash.findChild(QLabel, "splashMarker_services").isHidden()
    assert splash.findChild(QLabel, "splashMarker_appearance").text() == "·"
    assert all(not ring.is_animating for ring in splash.findChildren(BusySpinner))


def test_only_first_painted_final_window_finishes_splash(splash, qtbot):
    window = QWidget()
    qtbot.addWidget(window)
    splash.stage("window")
    splash.present()
    splash.finish_after_paint(window)
    emitted = []
    splash.ready.connect(lambda: emitted.append(True))
    QApplication.sendEvent(window, QEvent(QEvent.Type.Show))
    QApplication.processEvents()
    assert splash.isVisible() and emitted == []
    window.show()
    qtbot.waitUntil(lambda: not splash.isVisible())
    assert emitted == [True]
    window.repaint()
    QApplication.processEvents()
    assert emitted == [True]
    assert all(not ring.is_animating for ring in splash.findChildren(BusySpinner))


def test_cleanup_before_ready_never_schedules_last_session(splash):
    emitted = []
    splash.ready.connect(lambda: emitted.append(True))
    splash.present()
    splash.finish()
    splash.finish()
    splash.present()
    assert not splash.isVisible()
    assert emitted == []


@pytest.mark.parametrize("theme", ["graphite", "light", "dark", "system"])
def test_saved_theme_controls_card_not_os_unless_system(theme, qtbot, monkeypatch):
    from echo_personal_tool.presentation.theme import system_theme

    queries = []
    monkeypatch.setattr(system_theme, "system_theme_id", lambda: queries.append(True) or "light")
    widget = StartupSplash(UserPreferences(theme_mode=theme, reduce_motion=True))
    qtbot.addWidget(widget)
    widget.present()
    assert bool(queries) is (theme == "system")
    assert not widget.grab().isNull()
    widget.finish()


def test_login_resume_uses_authenticated_language_and_preferences(splash):
    splash.present()
    splash.hide()
    set_language("en")
    splash.configure(UserPreferences(language="en", theme_mode="light", reduce_motion=False))
    splash.stage("workspace")
    splash.present()
    assert splash.findChild(QLabel, "splashStage_workspace").text() == "Building workspace…"
    assert any(ring.is_animating for ring in splash.findChildren(BusySpinner))
    splash.hide()
    assert all(not ring.is_animating for ring in splash.findChildren(BusySpinner))


def test_launch_passes_existing_app_and_closes_splash_on_error(qapp, monkeypatch):
    from echo_personal_tool import launch

    received = []

    def fail(**kwargs):
        received.append(kwargs)
        assert kwargs["splash"].isVisible()
        assert kwargs["app"] is qapp
        raise RuntimeError("startup failure")

    monkeypatch.setattr(sys, "argv", ["sonoforge"])
    monkeypatch.setattr(
        "echo_personal_tool.infrastructure.user_preferences.load_user_preferences",
        lambda: UserPreferences(theme_mode="graphite"),
    )
    monkeypatch.setitem(sys.modules, "echo_personal_tool.main", SimpleNamespace(main=fail))
    with pytest.raises(RuntimeError, match="startup failure"):
        launch.main()
    assert received and not received[0]["splash"].isVisible()


def test_early_import_graph_excludes_analysis_and_window_stack():
    script = """
import sys
from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.startup_splash import StartupSplash
from echo_personal_tool import launch
assert not {'numpy', 'scipy', 'pyqtgraph', 'echo_personal_tool.main',
            'echo_personal_tool.presentation.main_window'} & sys.modules.keys()
# Compatibility exports still resolve to the original implementations on demand.
from echo_personal_tool.domain import services
from echo_personal_tool.domain.services.segmentation_service import prepare_tensor
assert services.prepare_tensor is prepare_tensor
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


def test_version_cli_does_not_create_qapplication_or_import_runtime(monkeypatch, capsys):
    from echo_personal_tool import __version__, launch

    monkeypatch.setattr(sys, "argv", ["sonoforge", "--version"])
    assert launch.main(profile="presenter") == 0
    assert __version__ in capsys.readouterr().out


def test_stage_names_and_locale_keys_are_complete():
    for language in ("ru", "en"):
        set_language(language)
        assert all(tr(f"splash.{stage}") != f"splash.{stage}" for stage in STAGES)


def test_splash_is_painted_before_runtime_import_and_import_failure_dismisses_it():
    script = """
import sys
from PySide6.QtWidgets import QApplication
from echo_personal_tool.presentation.startup_splash import StartupSplash
from echo_personal_tool import launch
painted = []
original = StartupSplash.paintEvent
def paint(self, event):
    painted.append(True)
    original(self, event)
StartupSplash.paintEvent = paint
class Gate:
    def find_spec(self, fullname, path=None, target=None):
        if fullname == 'echo_personal_tool.main':
            assert painted, 'runtime imported before splash paint'
            assert not {'numpy', 'scipy', 'pyqtgraph'} & sys.modules.keys()
            assert any(isinstance(w, StartupSplash) and w.isVisible()
                       for w in QApplication.topLevelWidgets())
            raise ImportError('intentional runtime gate')
sys.meta_path.insert(0, Gate())
try:
    launch.main()
except ImportError as exc:
    assert str(exc) == 'intentional runtime gate'
else:
    raise AssertionError('runtime gate did not execute')
assert not any(isinstance(w, StartupSplash) and w.isVisible() for w in QApplication.topLevelWidgets())
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("scale", ["1", "1.5", "2"])
def test_dpi_is_applied_once_by_qt_not_manual_geometry_multiplication(scale):
    script = """
from PySide6.QtWidgets import QApplication
from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.startup_splash import StartupSplash
app = QApplication([])
splash = StartupSplash(UserPreferences(theme_mode='graphite', reduce_motion=True))
splash.stage('workspace')
splash.present()
app.processEvents()
image = splash.grab()
assert image.width() == round(splash.width() * splash.devicePixelRatioF())
assert splash.width() <= 420
assert splash.height() >= 260
splash.finish()
"""
    environment = dict(os.environ, QT_SCALE_FACTOR=scale, QT_QPA_PLATFORM="offscreen")
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, env=environment, timeout=30)
    assert result.returncode == 0, result.stderr


def test_large_saved_ui_font_grows_card_instead_of_clipping_stage_text(qtbot):
    widget = StartupSplash(UserPreferences(theme_mode="graphite", ui_font_size=24))
    qtbot.addWidget(widget)
    widget.stage("workspace")
    widget.present()
    QApplication.processEvents()
    assert widget.height() > 260
    for stage in STAGES:
        label = widget.findChild(QLabel, f"splashStage_{stage}")
        assert label.font().pixelSize() >= 22
        assert label.mapTo(widget, label.rect().bottomRight()).y() < widget.height()
    widget.finish()


def test_saved_fonts_override_application_styles_before_and_after_login():
    # Isolate application-wide QSS: changing it re-polishes every surviving
    # widget from earlier GUI tests, needlessly exhausting the shard's budget.
    script = """
from PySide6.QtWidgets import QApplication, QLabel
from echo_personal_tool.infrastructure.user_preferences import UserPreferences
from echo_personal_tool.presentation.startup_splash import STAGES, StartupSplash
app = QApplication([])
app.setStyleSheet('QWidget { font-size: 13px; font-weight: 400; }')
preferences = UserPreferences(theme_mode='graphite', ui_font_size=24)
for after_login in (False, True):
    widget = StartupSplash(UserPreferences() if after_login else preferences)
    if after_login:
        widget.configure(preferences)
    widget.stage('workspace')
    widget.present()
    app.processEvents()
    assert widget.height() > 260
    for stage in STAGES:
        label = widget.findChild(QLabel, f'splashStage_{stage}')
        assert label.font().pixelSize() >= 22
        assert label.font().bold() is (stage == 'workspace')
        assert label.mapTo(widget, label.rect().bottomRight()).y() < widget.height()
    title = next(label for label in widget.findChildren(QLabel) if label.text() == 'SonoForge')
    assert title.font().pixelSize() == round(22 * 24 / 13)
    assert title.font().bold()
    widget.finish()
"""
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
