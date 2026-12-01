"""The heart-rate estimation request (extracted from MainWindow).

Blocked inside multiview and without a loaded cine, the handler
collects LV contour areas for the area-time method (via
``polygon_area_mm2`` at the instance's pixel spacing), builds a
:class:`HeartRateWorker` from the clip facts and queues it with
finished/failed signals connected back onto the window.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, QThreadPool


def on_heart_rate_requested(w: Any) -> None:

    if w._multiview_tool_blocked("heart_rate"):
        return
    snapshot = w._controller.state_manager.snapshot
    if snapshot.instance is None:
        w._show_status("Load a cine first")
        return

    from echo_personal_tool.application.workers.heart_rate_worker import HeartRateWorker

    # Collect contour areas for area-time method
    contour_areas: list[float] | None = None
    contour_frame_indices: list[int] | None = None
    contours = w._viewer.contours()
    if contours:
        from echo_personal_tool.domain.services.contour_geometry import (
            polygon_area_mm2,
        )

        pixel_spacing = snapshot.instance.pixel_spacing or (1.0, 1.0)
        areas: list[float] = []
        indices: list[int] = []
        for c in contours:
            if c.chamber == "LV" and len(c.points) >= 3:
                area = polygon_area_mm2(c.points, pixel_spacing)
                areas.append(area)
                indices.append(c.frame_index)
        if len(areas) >= 4:
            contour_areas = areas
            contour_frame_indices = indices

    worker = HeartRateWorker(
        source_path=snapshot.instance.path,
        media_format=snapshot.instance.media_format,
        frame_time_ms=snapshot.instance.frame_time_ms,
        contour_areas=contour_areas,
        contour_frame_indices=contour_frame_indices,
    )
    worker.signals.finished.connect(w._on_heart_rate_result, Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(w._on_heart_rate_failed, Qt.ConnectionType.QueuedConnection)
    w._show_status("Estimating heart rate…")
    QThreadPool.globalInstance().start(worker)
