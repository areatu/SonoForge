"""Applying :class:`UserPreferences` to the live viewer (extracted from ViewerWidget).

One call maps every preference onto the widget surface: scalar attributes,
the results-overlay stylesheet, the PHI filter, the magnifier controller,
the tags overlay, contour/caliper pens and the window/level pipeline.  The
controller calls are guarded — a failing controller must not abort the rest
of the pass — and the overlay labels are repositioned last, after the
visibility flags they depend on have settled.
"""

from __future__ import annotations

import logging
from typing import Any

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.application.user_preferences import UserPreferences
from echo_personal_tool.resources.bundled_fonts import FONT_FAMILY_MONO

logger = logging.getLogger(__name__)


def results_overlay_style(font_size: int, opacity: float = 0.70) -> str:
    """The shared results-overlay stylesheet (font size and opacity from prefs)."""
    alpha = int(max(0.0, min(1.0, opacity)) * 255)
    return (
        f" background-color: rgba(0, 0, 0, {alpha});"
        + " color: #e8eef4;"
        + " padding: 11px 18px;"
        + f" font-family: '{FONT_FAMILY_MONO}', monospace;"
        + " border: 2px solid #3d7cb8;"
        + " border-radius: 5px;"
        + f" font-size: {font_size}px;"
    )


#: Historical private alias the widget's constructor import keeps using.
_results_overlay_style = results_overlay_style


def apply_user_preferences(v: Any, preferences: UserPreferences) -> None:
    """Map *preferences* onto the widget: flags, controllers, pens, labels."""
    v._caliper_line_width = preferences.caliper_line_width
    if not preferences.results_overlay_custom_position:
        v.reset_results_overlay_to_default()
    v._results_overlay_label.setStyleSheet(
        results_overlay_style(
            preferences.results_overlay_font_size,
            preferences.results_overlay_opacity,
        )
    )
    v._phi_filter.set_enabled(preferences.anonymize_frames)
    v._phi_filter.set_top_percent(preferences.phi_mask_top_percent)
    v._show_crosshair = preferences.show_crosshair
    # Issue 420: applying preferences is one configure() on the single
    # owner — no local copy of the magnifier settings to drift out of sync.
    if hasattr(v, "_magnifier_controller"):
        try:
            v._magnifier_controller.configure(
                enabled=preferences.magnifier_enabled,
                zoom=preferences.magnifier_zoom,
                radius_px=preferences.magnifier_radius_px,
                linear_persistent=preferences.magnifier_linear_persistent,
                reduce_motion=preferences.reduce_motion,
            )
        except Exception as exc:  # noqa: BLE001, S110
            log_boundary_failure(logger, "magnifier.configure", exc, code="ui", level=logging.DEBUG)
    # Overlay style via controller (pure formatting stays in domain)
    if hasattr(v, "_results_overlay_controller"):
        try:
            v._results_overlay_controller.apply_style(
                preferences.results_overlay_font_size, preferences.results_overlay_opacity
            )
        except Exception as exc:  # noqa: BLE001, S110
            log_boundary_failure(logger, "results_overlay.apply_style", exc, code="ui", level=logging.DEBUG)
    v.tags_overlay.configure(
        preferences.interesting_dicom_tags,
        preferences.results_overlay_font_size,
        preferences.results_overlay_opacity,
    )
    v._show_panel_frames = preferences.show_panel_frames
    v._show_caliper_labels_on_frame = preferences.show_caliper_labels_on_frame
    v._show_caliper_inline_labels = preferences.show_caliper_inline_labels
    v.doppler.set_show_calibration_roi(preferences.show_doppler_calibration_roi)
    v._render_persistent_linear_calipers()
    v.doppler.set_auto_calibration_enabled(preferences.doppler_auto_calibration_enabled)
    v._calibration_tick_snap_enabled = preferences.calibration_tick_snap_enabled
    v._length_display_unit = preferences.length_display_unit
    v._tenth_mm_precision = bool(getattr(preferences, "measurement_precision_tenth_mm", True))
    v.set_label_picker_enabled(preferences.label_picker_enabled)
    v.set_magnetic_snap_enabled(preferences.magnetic_snap_enabled)
    v._magnetic_snap_weight_threshold = preferences.magnetic_snap_weight_threshold
    v._magnetic_snap_release_strength = preferences.magnetic_snap_release_strength
    v._magnetic_snap_release_max_radial_px = preferences.magnetic_snap_release_max_radial_px
    v._despeckle_enabled = preferences.despeckle_enabled
    v._rebuild_contour_pens(preferences)
    v._refresh_caliper_line_pens()
    v._refresh_rendered_contour_pens()
    v._apply_window_level_preferences(preferences)
    v._refresh_panel_frame_graphics()
    v.tags_overlay.refresh()
    if not v._show_caliper_labels_on_frame:
        v._measurement_label.hide()
    v._position_overlay_labels()
