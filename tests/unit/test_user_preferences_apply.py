"""Unit tests for applying UserPreferences to the viewer (seam 26).

``presentation.viewer.user_preferences.apply_user_preferences`` maps one
preferences object onto the widget surface.  The fake viewer records every
write (scalars, stylesheets, controller calls, pen/label refreshes) so each
test pins one slice of the mapping: flags copied verbatim, guarded
controller calls that swallow exceptions, the results-overlay default reset
and the final repositioning.
"""

from __future__ import annotations

from dataclasses import replace as dc_replace
from types import SimpleNamespace

import pytest

from echo_personal_tool.infrastructure.user_preferences import (
    UserPreferences,
    default_user_preferences,
)
from echo_personal_tool.presentation.viewer.user_preferences import (
    apply_user_preferences,
    results_overlay_style,
)


def _prefs(**overrides: object) -> UserPreferences:
    return dc_replace(default_user_preferences(), **overrides)  # type: ignore[arg-type]


class FakeLabel:
    def __init__(self) -> None:
        self.styles: list[str] = []
        self.hidden = 0

    def setStyleSheet(self, sheet: str) -> None:
        self.styles.append(sheet)

    def hide(self) -> None:
        self.hidden += 1


class FakePhiFilter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def set_enabled(self, value: bool) -> None:
        self.calls.append(("enabled", value))

    def set_top_percent(self, value: int) -> None:
        self.calls.append(("top", value))


class FakeTagsOverlay:
    def __init__(self) -> None:
        self.configured: list[tuple] = []
        self.refreshed = 0

    def configure(self, *args: object) -> None:
        self.configured.append(args)

    def refresh(self) -> None:
        self.refreshed += 1


class FakeViewer:
    def __init__(self) -> None:
        self._results_overlay_label = FakeLabel()
        self._phi_filter = FakePhiFilter()
        self.tags_overlay = FakeTagsOverlay()
        self.doppler = SimpleNamespace(
            set_show_calibration_roi=lambda flag: self.calls.append(("doppler.roi", flag)),
            set_auto_calibration_enabled=lambda flag: self.calls.append(("doppler.auto", flag)),
        )
        self.calls: list[tuple] = []
        self._caliper_line_width = 0.0
        self._show_crosshair = True
        self._show_panel_frames = False
        self._show_caliper_labels_on_frame = True
        self._show_caliper_inline_labels = False
        self._calibration_tick_snap_enabled = False
        self._length_display_unit = "mm"
        self._tenth_mm_precision = False
        self._magnetic_snap_weight_threshold = 0
        self._magnetic_snap_release_strength = 0
        self._magnetic_snap_release_max_radial_px = 0
        self._despeckle_enabled = False
        self._magnifier_controller = SimpleNamespace(
            configure=lambda **kw: self.calls.append(("magnifier", kw)),
        )
        self._results_overlay_controller = SimpleNamespace(
            apply_style=lambda size, opacity: self.calls.append(("overlay.style", size, opacity)),
        )
        self.resets = 0
        self.picker_enabled: list[bool] = []
        self.snap_enabled: list[bool] = []
        self._measurement_label = FakeLabel()

    def reset_results_overlay_to_default(self) -> None:
        self.resets += 1

    def set_label_picker_enabled(self, flag: bool) -> None:
        self.picker_enabled.append(flag)

    def set_magnetic_snap_enabled(self, flag: bool) -> None:
        self.snap_enabled.append(flag)

    def _render_persistent_linear_calipers(self) -> None:
        self.calls.append(("render.calipers",))

    def _rebuild_contour_pens(self, preferences: UserPreferences) -> None:
        self.calls.append(("contour.pens", preferences))

    def _refresh_caliper_line_pens(self) -> None:
        self.calls.append(("caliper.pens",))

    def _refresh_rendered_contour_pens(self) -> None:
        self.calls.append(("rendered.pens",))

    def _apply_window_level_preferences(self, preferences: UserPreferences) -> None:
        self.calls.append(("window.level", preferences))

    def _refresh_panel_frame_graphics(self) -> None:
        self.calls.append(("panel.graphics",))

    def _position_overlay_labels(self) -> None:
        self.calls.append(("position.labels",))


@pytest.fixture()
def owner() -> FakeViewer:
    return FakeViewer()


def test_scalar_flags_are_copied_verbatim(owner: FakeViewer) -> None:
    prefs = _prefs(
        caliper_line_width=2.5,
        show_crosshair=False,
        show_panel_frames=True,
        show_caliper_labels_on_frame=False,
        show_caliper_inline_labels=True,
        calibration_tick_snap_enabled=True,
        length_display_unit="cm",
        despeckle_enabled=True,
        magnetic_snap_weight_threshold=7,
        magnetic_snap_release_strength=3,
        magnetic_snap_release_max_radial_px=40,
    )
    apply_user_preferences(owner, prefs)
    assert owner._caliper_line_width == 2.5
    assert owner._show_crosshair is False
    assert owner._show_panel_frames is True
    assert owner._show_caliper_labels_on_frame is False
    assert owner._show_caliper_inline_labels is True
    assert owner._calibration_tick_snap_enabled is True
    assert owner._length_display_unit == "cm"
    assert owner._despeckle_enabled is True
    assert owner._magnetic_snap_weight_threshold == 7
    assert owner._magnetic_snap_release_strength == 3
    assert owner._magnetic_snap_release_max_radial_px == 40


def test_tenth_mm_precision_defaults_to_true_via_getattr(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs())
    assert owner._tenth_mm_precision is True


def test_the_results_overlay_style_follows_font_and_opacity(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs(results_overlay_font_size=14, results_overlay_opacity=0.5))
    sheet = owner._results_overlay_label.styles[-1]
    assert "font-size: 14px" in sheet
    assert "rgba(0, 0, 0, 127)" in sheet  # int(0.5 * 255) truncates


def test_a_shared_default_position_resets_the_overlay(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs(results_overlay_custom_position=False))
    assert owner.resets == 1


def test_a_custom_position_keeps_the_overlay_where_it_is(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs(results_overlay_custom_position=True))
    assert owner.resets == 0


def test_the_phi_filter_follows_anonymization(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs(anonymize_frames=True, phi_mask_top_percent=12))
    assert owner._phi_filter.calls == [("enabled", True), ("top", 12)]


def test_the_magnifier_controller_is_configured(owner: FakeViewer) -> None:
    prefs = _prefs(
        magnifier_enabled=True,
        magnifier_zoom=3.0,
        magnifier_radius_px=90,
        magnifier_linear_persistent=False,
        reduce_motion=True,
    )
    apply_user_preferences(owner, prefs)
    assert (
        "magnifier",
        {
            "enabled": True,
            "zoom": 3.0,
            "radius_px": 90,
            "linear_persistent": False,
            "reduce_motion": True,
        },
    ) in owner.calls


def test_a_failing_magnifier_configure_does_not_abort_the_pass(owner: FakeViewer) -> None:
    def boom(**kw: object) -> None:
        raise RuntimeError("gone")

    owner._magnifier_controller = SimpleNamespace(configure=boom)
    apply_user_preferences(owner, _prefs())
    assert owner.tags_overlay.refreshed == 1
    assert ("position.labels",) in owner.calls


def test_a_failing_overlay_style_does_not_abort_the_pass(owner: FakeViewer) -> None:
    def boom(size: int, opacity: float) -> None:
        raise RuntimeError("gone")

    owner._results_overlay_controller = SimpleNamespace(apply_style=boom)
    apply_user_preferences(owner, _prefs())
    assert owner.tags_overlay.refreshed == 1


def test_the_tags_overlay_is_configured_and_refreshed(owner: FakeViewer) -> None:
    prefs = _prefs(interesting_dicom_tags=("PatientName",), results_overlay_font_size=11)
    apply_user_preferences(owner, prefs)
    assert owner.tags_overlay.configured == [(prefs.interesting_dicom_tags, 11, prefs.results_overlay_opacity)]
    assert owner.tags_overlay.refreshed == 1


def test_doppler_flags_reach_the_controller(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs(show_doppler_calibration_roi=True, doppler_auto_calibration_enabled=False))
    assert ("doppler.roi", True) in owner.calls
    assert ("doppler.auto", False) in owner.calls


def test_picker_and_snap_switches_are_applied(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs(label_picker_enabled=False, magnetic_snap_enabled=True))
    assert owner.picker_enabled == [False]
    assert owner.snap_enabled == [True]


def test_pens_and_panels_refresh_in_order(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs())
    order = [c[0] for c in owner.calls]
    assert order.index("render.calipers") < order.index("caliper.pens")
    assert order.index("contour.pens") < order.index("rendered.pens")
    assert order.index("window.level") < order.index("panel.graphics")


def test_inline_labels_off_hides_the_measurement_label(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs(show_caliper_labels_on_frame=False))
    assert owner._measurement_label.hidden == 1


def test_inline_labels_on_keeps_the_measurement_label(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs(show_caliper_labels_on_frame=True))
    assert owner._measurement_label.hidden == 0


def test_the_overlay_labels_are_positioned_last(owner: FakeViewer) -> None:
    apply_user_preferences(owner, _prefs())
    order = [c[0] for c in owner.calls]
    assert order[-1] == "position.labels"


def test_results_overlay_style_clamps_opacity() -> None:
    assert "rgba(0, 0, 0, 255)" in results_overlay_style(12, 2.0)
    assert "rgba(0, 0, 0, 0)" in results_overlay_style(12, -1.0)
