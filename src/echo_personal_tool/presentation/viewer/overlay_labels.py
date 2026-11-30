"""Positioning the floating overlay labels over the image (extracted from ViewerWidget).

One pass repositions every floating label after a resize/refresh: the frame
overlay banner (centred near the top for calibration notices, top-left
otherwise), the results overlay (controller-owned position/pin), the tags
overlay, the view-recognition badge (top-right corner, raised), and the
STE/vessel sensitivity panels when they are visible.
"""

from __future__ import annotations

from typing import Any


def position_overlay_labels(v: Any, *, reposition_results: bool = False) -> None:
    """Reposition every floating label over the current image geometry."""
    geo = v._graphics.geometry()
    if v._overlay_label.isVisible():
        v._overlay_label.adjustSize()
        label_w = v._overlay_label.width()
        label_h = v._overlay_label.height()
        if v._frame_overlay_model.is_calibration_prompt() or v._frame_overlay_model.is_calibration_success():
            x = geo.x() + max((geo.width() - label_w) // 2, 8)
            y = geo.y() + max(geo.height() // 6 - label_h // 2, 8)
        else:
            x = geo.x() + 8
            y = geo.y() + 8
        v._overlay_label.move(x, y)

    # Position/pin ownership lives on the controller alone (issue #420
    # follow-up, slice 3); the widget only decides *whether* a reposition
    # is due this pass, same as for the other overlay labels above.
    v._results_overlay_controller.reposition(reposition_results=reposition_results)

    v.tags_overlay.reposition()

    position_view_badge(v)

    if v._ste_sensitivity.isVisible():
        v._position_ste_overlay()

    if v._vessel_sensitivity.isVisible():
        v._position_vessel_sensitivity_overlay()


def add_view_badge(v: Any, badge: Any) -> None:
    """Mount the view-recognition badge over the image (issue 639)."""
    badge.setParent(v)
    setter = getattr(badge, "set_overlay_mode", None)
    if callable(setter):
        setter(True)
    v._view_badge = badge
    badge.installEventFilter(v)
    position_view_badge(v)


def position_view_badge(v: Any) -> None:
    """Keep the badge in the top-right corner of the image area."""
    badge = v._view_badge
    if badge is None or not badge.isVisible() or v._positioning_view_badge:
        return
    if not hasattr(v, "_graphics"):
        return
    geo = v._graphics.geometry()
    if geo.width() <= 0 or geo.height() <= 0:
        return
    v._positioning_view_badge = True
    try:
        badge.adjustSize()
        x = geo.x() + max(geo.width() - badge.width() - 8, 8)
        y = geo.y() + 8
        badge.move(x, y)
        badge.raise_()
    finally:
        v._positioning_view_badge = False
