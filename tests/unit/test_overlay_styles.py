"""Style sheets of the viewer overlay labels (seam 145)."""

import re

from echo_personal_tool.presentation.viewer.overlay_styles import DEFAULT_OVERLAY_STYLE, hint_bar_style


def test_the_hint_bar_style_targets_the_named_label_on_black():
    style = hint_bar_style()

    assert style.startswith("QLabel#viewerHintBar {")
    assert "background: #000000" in style
    assert "font-size: 15px" in style
    assert style.count("{") == style.count("}") == 1


def test_the_default_overlay_style_is_a_translucent_notice_box():
    assert "rgba(0, 0, 0, 180)" in DEFAULT_OVERLAY_STYLE
    assert re.search(r"border: 1px solid #[0-9a-f]{6}", DEFAULT_OVERLAY_STYLE)
    assert "{" not in DEFAULT_OVERLAY_STYLE


def test_the_viewer_widget_re_exports_the_calibration_overlay_keys():
    from echo_personal_tool.presentation.viewer import frame_overlay
    from echo_personal_tool.presentation.viewer_widget import (
        CALIBRATION_PROMPT_OVERLAY_KEY,
        CALIBRATION_SUCCESS_OVERLAY_KEY,
    )

    assert CALIBRATION_PROMPT_OVERLAY_KEY is frame_overlay.CALIBRATION_PROMPT_OVERLAY_KEY
    assert CALIBRATION_SUCCESS_OVERLAY_KEY is frame_overlay.CALIBRATION_SUCCESS_OVERLAY_KEY
