"""Syncing the results overlay (extracted from MainWindow).

The overlay HTML is rebuilt from the controller's overlay snapshot for
the current viewer state, cached per (clip, frame) — FIFO-capped at 500
entries, popped when empty — pushed to the viewer and the presenter,
mirrored onto the patient-metrics plate and the Doppler tool
availability is refreshed.  The text always comes from a fresh snapshot;
the cache only remembers what was shown for which image, so a stale entry
can never reach another clip or another frame (2026-12-25).
"""

from __future__ import annotations

import logging
from typing import Any

from echo_personal_tool.domain.services.measurement_results_formatter import format_results_overlay_html

logger = logging.getLogger(__name__)


def sync_results_overlay(w: Any, state: object) -> None:

    time_calibrated = w._viewer.doppler.is_time_calibrated()
    instance = state.instance
    instance_uid = instance.sop_instance_uid if instance is not None else None
    # The box belongs to one image: the cache is keyed by the clip *and* the
    # frame, so nothing can ever be replayed over a different one.
    frame_index = getattr(state, "current_frame_index", 0)
    cache_key = (instance_uid, frame_index) if instance_uid is not None else None

    overlay_snapshot = w._controller.compute_overlay_snapshot(state)
    fresh_html = format_results_overlay_html(
        overlay_snapshot,
        time_calibrated=time_calibrated,
        length_display_unit=w._user_preferences.length_display_unit,
    )
    logger.debug(
        "_sync_overlay: uid=%s html_len=%d linear=%d",
        instance_uid,
        len(fresh_html),
        len(overlay_snapshot.linear_measurements) if overlay_snapshot else 0,
    )

    if cache_key is not None:
        if fresh_html.strip():
            w._instance_overlay_cache[cache_key] = fresh_html
            # Cap cache size to prevent unbounded growth
            if len(w._instance_overlay_cache) > 500:
                oldest = next(iter(w._instance_overlay_cache))
                del w._instance_overlay_cache[oldest]
            display_text = fresh_html
        else:
            w._instance_overlay_cache.pop(cache_key, None)
            display_text = ""
    else:
        display_text = fresh_html

    w._viewer.set_results_overlay(display_text)
    w._presenter.forward_results_overlay(display_text)

    snapshot = state.measurement_snapshot
    if snapshot is not None:
        indexed = snapshot.indexed
        w._tool_panel.set_patient_metrics(
            snapshot.height_cm,
            snapshot.weight_kg,
            indexed.bsa_basis if indexed is not None else None,
        )
    w._sync_doppler_tool_availability()
