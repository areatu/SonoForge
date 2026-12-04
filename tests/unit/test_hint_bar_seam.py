"""The tool-hint strip in the viewport letterbox (seam 145)."""

from types import SimpleNamespace
from unittest.mock import Mock

from echo_personal_tool.presentation.viewer import hint_bar as seam
from echo_personal_tool.presentation.viewer.overlay_styles import hint_bar_style


def bar(height=30):
    return SimpleNamespace(
        setText=Mock(),
        show=Mock(),
        hide=Mock(),
        raise_=Mock(),
        height=Mock(return_value=height),
        setGeometry=Mock(),
        setStyleSheet=Mock(),
    )


def viewer(hint=None, viewport=None):
    v = SimpleNamespace(_graphics=SimpleNamespace(viewport=Mock(return_value=viewport)))
    if hint is not None:
        v._hint_bar = hint
    v._position_hint_bar = Mock(side_effect=lambda: seam.position_hint_bar(v))
    return v


def test_every_entry_point_tolerates_a_viewer_without_the_strip():
    v = viewer()

    seam.show_hint(v, "text")
    seam.position_hint_bar(v)
    seam.refresh_hint_theme(v)

    v._graphics.viewport.assert_not_called()


def test_a_prompt_is_shown_raised_and_pinned():
    hint = bar()
    viewport = SimpleNamespace(height=Mock(return_value=400), width=Mock(return_value=640))
    v = viewer(hint, viewport)

    seam.show_hint(v, "Click the first point")

    hint.setText.assert_called_once_with("Click the first point")
    hint.show.assert_called_once_with()
    hint.raise_.assert_called_once_with()
    hint.setGeometry.assert_called_once_with(0, 370, 640, 30)


def test_empty_text_hides_the_strip():
    hint = bar()
    v = viewer(hint)

    seam.show_hint(v, "")

    hint.setText.assert_called_once_with("")
    hint.hide.assert_called_once_with()
    hint.show.assert_not_called()
    v._position_hint_bar.assert_not_called()


def test_a_tiny_viewport_keeps_the_strip_on_screen():
    hint = bar(height=30)
    viewport = SimpleNamespace(height=Mock(return_value=10), width=Mock(return_value=50))

    seam.position_hint_bar(viewer(hint, viewport))

    hint.setGeometry.assert_called_once_with(0, 0, 50, 30)


def test_a_missing_viewport_leaves_the_geometry_alone():
    hint = bar()

    seam.position_hint_bar(viewer(hint, None))

    hint.setGeometry.assert_not_called()


def test_a_theme_switch_reapplies_the_style_and_re_pins():
    hint = bar()
    viewport = SimpleNamespace(height=Mock(return_value=200), width=Mock(return_value=300))
    v = viewer(hint, viewport)

    seam.refresh_hint_theme(v)

    hint.setStyleSheet.assert_called_once_with(hint_bar_style())
    v._position_hint_bar.assert_called_once_with()
    hint.setGeometry.assert_called_once_with(0, 170, 300, 30)
