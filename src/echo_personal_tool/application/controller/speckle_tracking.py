"""Playback / decode seams extracted from AppController (seam 150).

Each function takes the controller as ``self: Any`` and mutates it in place; the
thin ``AppController`` methods are delegates that forward with the original
signatures. Worker classes are passed by the caller so existing
``monkeypatch.setattr('...app_controller.*Worker', ...)`` tests keep working.
"""

from __future__ import annotations

import logging
from functools import partial
from typing import Any

import numpy as np
from PySide6.QtCore import Qt

from echo_personal_tool.application.analysis_jobs import (
    AnalysisBasis,
    analysis_basis,
    tracking_failure,
)
from echo_personal_tool.application.composition import analysis_jobs_of
from echo_personal_tool.domain.models import ContourLineage
from echo_personal_tool.domain.models.speckle import SpeckleConfig
from echo_personal_tool.infrastructure.i18n import tr

logger = logging.getLogger(__name__)


# ── seam 150: run_speckle_tracking ───────────────────────────────
def run_speckle_tracking(
    self: Any,
    contour: object | None = None,
    *,
    config: SpeckleConfig | None = None,
    config_preset: str = "standard",
    manual_ed: int | None = None,
    manual_es: int | None = None,
    view: str = "A4C",
) -> None:
    """Launch speckle tracking on current CINE frames."""
    from echo_personal_tool.application.workers.speckle_worker import (
        SpeckleTrackingWorker,
    )
    from echo_personal_tool.domain.services.myocardial_zone import (
        create_myocardial_zone,
    )

    instance = self._current_instance or self._state_manager.snapshot.instance
    # Use cached frames when the whole cine is already resident; otherwise
    # the worker decodes the full clip from source on its own thread (the
    # cache only holds a sliding window for large cines under the memory
    # budget, so requiring the full cine up-front failed with a reload
    # prompt even for a valid multi-frame clip).
    try:
        frames = self._frame_cache.require_full_cine()
    except RuntimeError:
        frames = None

    if contour is None:
        self.status_message.emit(tr("app.speckle_draw_contour"))
        return

    from echo_personal_tool.domain.models.contour import Contour

    if not isinstance(contour, Contour) or len(contour.points) < 3:
        self.status_message.emit(tr("app.speckle_contour_not_found"))
        return

    pixel_spacing = self._state_manager.snapshot.effective_pixel_spacing or (1.0, 1.0)
    endo_points = np.array(contour.points, dtype=np.float64)

    epicardial = next(
        (
            item
            for item in self._state_manager.snapshot.contours
            if item.chamber == "LV_EPI"
            and item.view == contour.view
            and item.phase == contour.phase
            and item.frame_index == contour.frame_index
        ),
        None,
    )

    active_config = config or SpeckleConfig.preset_standard()
    zone = create_myocardial_zone(
        endo_points,
        pixel_spacing,
        active_config.wall_thickness_mm,
        epi_points=(np.array(epicardial.points, dtype=np.float64) if epicardial else None),
    )

    frame_time_ms = self._state_manager.snapshot.frame_time_ms or 33.3
    simpson_area_curve: tuple[tuple[int, float], ...] = ()
    if instance is not None:
        simpson_area_curve = self._measurement_session.get_simpson_area_curve(
            self._resolve_study_uid(instance),
            instance.sop_instance_uid,
            contour.view,
        )

    source_path = None
    if frames is None:
        if instance is not None and instance.path is not None and instance.media_format in ("dicom", "mp4"):
            # Decode the full clip inside the worker thread.
            source_path = instance.path
            self.status_message.emit(tr("app.speckle_loading_full_cine"))
        else:
            self.status_message.emit(tr("app.speckle_reload_cine"))
            return

    # Real ECG source (DICOM waveform) — always passed so the worker reads
    # the ECG on its own thread even when the cine came from the frame
    # cache; a clip without ECG simply yields None and the strip is hidden.
    ecg_source_path = None
    if instance is not None and instance.path is not None and instance.media_format == "dicom":
        ecg_source_path = instance.path

    self.status_message.emit(tr("app.speckle_compute"))
    worker = SpeckleTrackingWorker(
        frames=frames,
        zone=zone,
        pixel_spacing=pixel_spacing,
        frame_time_ms=frame_time_ms,
        config=active_config,
        config_preset=config_preset,
        manual_ed=manual_ed,
        manual_es=manual_es,
        view=view,
        simpson_area_curve=simpson_area_curve,
        source_path=source_path,
        media_format=instance.media_format if instance is not None else "dicom",
        ecg_source_path=ecg_source_path,
        la_contours=self._state_manager.snapshot.contours,
        rv_contours=self._state_manager.snapshot.contours,
    )
    # As with ScanWorker, the result is delivered by a queued lambda.  Keep
    # both the QRunnable and its signals QObject alive until the callback is
    # consumed; otherwise a fast worker may silently lose the GLS result.
    worker.setAutoDelete(False)
    self._retain_worker(worker)

    def current_basis() -> AnalysisBasis:
        return analysis_basis(
            self._state_manager.snapshot,
            self._current_instance,
            document_id=self._resolve_study_uid(),
            generation=self._study_load_generation,
        )

    source_uid = contour.sop_instance_uid or (instance.sop_instance_uid if instance else "")
    source = ContourLineage(contour.measurement_id, contour.revision, source_uid, contour.frame_index)
    analysis_jobs_of(self).connect(
        worker.signals,
        current_basis,
        partial(self._on_speckle_tracking_finished, source=source),
        partial(tracking_failure, self.status_message.emit),
        Qt.ConnectionType.QueuedConnection,
    )
    worker.signals.finished.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    worker.signals.error.connect(partial(self._release_worker, worker), Qt.ConnectionType.QueuedConnection)
    self._thread_pool.start(worker)
