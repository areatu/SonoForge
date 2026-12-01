"""Phase-timeline (re)start on an active cine instance change (extracted from MainWindow).

The sync key — instance UID, decoded frame count, cardiac eligibility,
forced-D/S flag and the file's own timebase — restarts the detection only
when it changes: cached timelines are replayed (with the forced-toggle
hint), otherwise a ``CinePhaseWorker`` generation is queued and kept alive
until its signals arrive.  The phase slots are initialised lazily here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QThreadPool

from echo_personal_tool.domain.models.viewer_state import ViewerState


def sync_phase_timeline(w: Any, state: ViewerState, instance_uid: str | None) -> None:
    """(Re)start phase detection when the active cine instance changes.

    Phase state is initialised lazily here: ``MainWindow.__init__`` is
    grandfathered by the function-length ratchet and must not grow.
    """
    if not hasattr(w, "_phase_timeline_generation"):
        w._phase_timeline_uid = None
        w._phase_timeline_key = None
        w._phase_timeline_generation = 0
        w._phase_timelines = {}
        w._phase_workers = {}
    if not hasattr(w, "_phase_markers_forced_uids"):
        w._phase_markers_forced_uids = set()
    # ``total_frames`` is often 0 on the first state emission and filled in
    # after decoding, so the key includes it: the worker must start then.
    from echo_personal_tool.domain.services.cardiac_study import is_cardiac_cine

    instance = state.instance
    forced = bool(instance_uid and instance_uid in w._phase_markers_forced_uids)
    eligible = instance is not None and is_cardiac_cine(
        clip_mode=instance.clip_mode,
        body_part=instance.body_part,
        series_description=instance.series_description,
        study_description=instance.study_description,
        allow_unlabeled=forced,
    )
    # The FILE's timebase, not the playback one: an FPS override of the
    # transport is a viewing retiming, and the RR math of the detector
    # (and its 35–200 bpm gates) must not move with it.
    file_frame_time_ms = instance.frame_time_ms if instance is not None else None
    key = (instance_uid, int(state.total_frames), eligible, forced, file_frame_time_ms)
    if key == w._phase_timeline_key:
        return
    w._phase_timeline_key = key
    w._phase_timeline_uid = instance_uid
    w._phase_timeline_generation += 1
    # Old workers are kept alive until their queued signals arrive; the
    # generation check discards their results, not their Python objects.
    w._viewer.set_phase_timeline(None)
    if not eligible or instance is None or instance.path is None or state.total_frames < 4:
        return
    cache_key = (instance_uid, state.total_frames, file_frame_time_ms)
    cached = w._phase_timelines.get(cache_key)
    if cached is not None:
        w._viewer.set_phase_timeline(cached)
        # A forced D/S toggle on an already-analysed clip lands here; the
        # «found / not found» hint must still speak (the worker is not
        # re-run — its inputs, unlike eligibility, do not change).
        w._show_phase_markers_hint(instance_uid, cached)
        return

    from echo_personal_tool.application.workers.cine_phase_worker import CinePhaseWorker

    generation = w._phase_timeline_generation
    worker = CinePhaseWorker(
        source_path=Path(instance.path),
        media_format=instance.media_format,
        frame_time_ms=file_frame_time_ms,
        n_frames=state.total_frames,
        instance_uid=instance_uid or "",
        generation=generation,
    )
    worker.signals.finished.connect(w._on_phase_timeline_ready, Qt.ConnectionType.QueuedConnection)
    worker.signals.failed.connect(w._on_phase_timeline_failed, Qt.ConnectionType.QueuedConnection)
    # Keep the QRunnable alive until its queued signals arrive.
    w._phase_workers[generation] = worker
    QThreadPool.globalInstance().start(worker)
