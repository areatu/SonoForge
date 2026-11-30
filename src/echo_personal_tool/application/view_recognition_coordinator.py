"""View-recognition orchestration for the application layer (#639 step 4).

The controller and the window stay thin: this coordinator owns the
one-shot-per-series guard, the frame sampling from the cache, the worker
lifetime on the thread pool and the decision persistence. It is a
``QObject`` with its own signals, so the UI binds directly to it and
``AppController`` needs no view-recognition code at all — the trigger is
wired once from the entrypoint (issue #474 size ceilings).
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from PySide6.QtCore import QObject, QThreadPool, Signal

from echo_personal_tool.domain.models.metadata import InstanceMetadata
from echo_personal_tool.domain.models.view_recognition import (
    UNKNOWN_VIEW,
    ViewDecision,
    ViewDecisionSource,
)
from echo_personal_tool.domain.services.cardiac_study import is_cardiac_cine
from echo_personal_tool.domain.services.view_recognition_workflow import (
    ViewRecognitionWorkflow,
    ViewSuggestion,
)

if TYPE_CHECKING:
    from echo_personal_tool.application.confirmed_material import ConfirmedMaterial
    from echo_personal_tool.application.frame_cache import FrameCache
    from echo_personal_tool.application.workers.view_recognition_worker import (
        ViewRecognitionWorker,
    )

#: Frames sampled for one recognition run (clip-level context).
FRAMES_PER_RUN = 8


class ViewRecognitionCoordinator(QObject):
    """Run view recognition once per loaded clip; own the worker lifetime.

    ``on_frame_loaded`` is connected to the controller's ``frame_loaded``
    signal by the entrypoint. It samples frames from the cache, starts the
    worker on the pool and forwards the result as :attr:`suggestion_ready`.
    Manual choices flow back through :meth:`choose_view` and are persisted
    by the workflow.

    A clip is identified by its SOP instance UID, not by its series: echo
    studies routinely keep several loops of different views in one series,
    so a series-level key labelled every clip with the first choice.
    """

    suggestion_ready = Signal(object)  # ViewSuggestion
    decision_changed = Signal(object)  # ViewDecision
    status_message = Signal(str)
    recognition_started = Signal()
    recognition_failed = Signal()
    recognition_reset = Signal()

    def __init__(
        self,
        workflow: ViewRecognitionWorkflow,
        thread_pool: QThreadPool,
        resolve_study_uid: Callable[[InstanceMetadata | None], str],
        current_instance: Callable[[], InstanceMetadata | None],
        frame_cache: FrameCache,
        current_frame_pixels: Callable[[], np.ndarray | None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._workflow = workflow
        self._pool = thread_pool
        self._resolve_study_uid = resolve_study_uid
        self._current_instance = current_instance
        self._frame_cache = frame_cache
        self._current_frame_pixels = current_frame_pixels
        self._attempted: set[tuple[str, str, str]] = set()
        self._pending: set[tuple[str, str, str]] = set()
        self._awaiting_frames: set[tuple[str, str, str]] = set()
        self._suggestions: dict[tuple[str, str, str], ViewSuggestion] = {}
        self._active_key: tuple[str, str, str] | None = None

    # ── public API ───────────────────────────────────────────────

    def on_frame_loaded(self, *_pixels: object) -> None:
        """Trigger recognition from the controller's frame_loaded signal."""
        self.maybe_start()

    def maybe_start(self) -> None:
        """Run recognition once per loaded clip, from its first frame."""
        instance = self._current_instance()
        if instance is None or instance.path is None:
            self._reset_active()
            return
        if instance.clip_mode != "2d":
            self._reset_active()
            return  # view recognition applies to 2D cine clips only
        study_uid = self._resolve_study_uid(instance)
        clip_uid = self._clip_uid(instance)
        key = (study_uid, instance.series_uid, clip_uid)
        if key == self._active_key and (key in self._attempted or key in self._suggestions or key in self._pending):
            return
        if key != self._active_key:
            self._active_key = key
            self._awaiting_frames.discard(key)
        # A classifier trained on cardiac views has no "liver" class: without a
        # positive cardiac label it would force every abdominal clip into A4C.
        # Follow the same rule as ED/ES markers — no positive evidence, no guess.
        if not is_cardiac_cine(
            clip_mode=instance.clip_mode,
            body_part=instance.body_part,
            series_description=instance.series_description,
            study_description=instance.study_description,
            # Unknown metadata still gets the model's label (for feedback); only
            # an explicit non-cardiac organ vetoes it. The classifier itself
            # cannot tell "liver" from A4C — its classes are cardiac views only.
            allow_unlabeled=True,
        ):
            self._remember(
                key,
                ViewSuggestion(
                    view=UNKNOWN_VIEW,
                    confidence=0.0,
                    category="unknown",
                    profile_id=None,
                    source=ViewDecisionSource.AUTO,
                ),
            )
            return
        # A manual choice wins. Legacy decisions were keyed by series UID; they
        # are deliberately *not* restored here because that is what labelled
        # every clip of a mixed series with the first clip's choice.
        manual = self._workflow.restore_manual(study_uid, clip_uid)
        if manual is not None:
            self._remember(key, self._workflow.suggestion_from_decision(manual))
            return
        cached = self._suggestions.get(key)
        if cached is not None:
            self.suggestion_ready.emit(cached)
            return
        if key in self._attempted:
            return
        frames = self._sample_frames(instance.path)
        if not frames:
            # Frame pixels are not ready yet (cache still decoding, or first
            # frame not delivered). Keep the key unattempted so the next
            # frame_loaded can retry. Show a clickable pending badge until the
            # first frame arrives; do not mark as attempted.
            if key not in self._awaiting_frames and key == self._active_key:
                self._awaiting_frames.add(key)
                self.recognition_started.emit()
            return
        self._awaiting_frames.discard(key)
        self._attempted.add(key)
        self._pending.add(key)
        if key == self._active_key:
            self.recognition_started.emit()
        worker: ViewRecognitionWorker = self._build_worker(
            workflow=self._workflow, frames=frames, study_uid=study_uid, series_uid=clip_uid
        )
        worker.signals.suggestion_ready.connect(lambda result, k=key: self._on_suggestion(result, k))
        worker.signals.failed.connect(lambda message, k=key: self._on_failed(message, k))
        self._pool.start(worker)

    def choose_view(self, view: str) -> ViewDecision | None:
        """Persist a user-chosen view for the loaded clip."""
        instance = self._current_instance()
        if instance is None:
            return None
        study_uid = self._resolve_study_uid(instance)
        clip_uid = self._clip_uid(instance)
        decision = self._workflow.apply_override(
            view,
            study_uid=study_uid,
            series_uid=clip_uid,
        )
        key = (study_uid, instance.series_uid, clip_uid)
        self._pending.discard(key)
        self._awaiting_frames.discard(key)
        self._suggestions[key] = self._workflow.suggestion_from_decision(decision)
        self.decision_changed.emit(decision)
        return decision

    def confirm_material_view(self, material: ConfirmedMaterial) -> None:
        """Persist a view confirmed elsewhere (contour prompt) as MANUAL.

        On the loaded clip this goes through :meth:`choose_view` so the badge
        updates; for a clip that is no longer on screen the decision is stored
        directly under the same clip key.
        """
        instance = self._current_instance()
        if instance is not None and self._clip_uid(instance) == material.clip_uid:
            self.choose_view(material.view)
            return
        self._workflow.apply_override(material.view, study_uid=material.study_uid, series_uid=material.clip_uid)

    def auto_view_available(self) -> bool:
        """Whether the loaded clip can be added to the Auto-view corpus now."""
        from echo_personal_tool.application import auto_view_sink

        instance = self._current_instance()
        return instance is not None and instance.path is not None and auto_view_sink.auto_view_directory() is not None

    def record_auto_view(self, view: str) -> bool:
        """Write (or, for ``UNKNOWN``, remove) the loaded clip in the Auto-view corpus.

        Returns ``True`` when the corpus was updated; failures never touch the
        view decision that the caller has already persisted.
        """
        from echo_personal_tool.application import auto_view_sink
        from echo_personal_tool.application.confirmed_material import material_from_instance

        instance = self._current_instance()
        if instance is None:
            return False
        material = material_from_instance(instance, self._resolve_study_uid(instance), view)
        try:
            auto_view_sink.record(material)
        except (OSError, ValueError):
            return False
        return True

    def apply_decision(self, decision: ViewDecision) -> None:
        """Persist an externally built decision (UI / tests)."""
        self._workflow.save_decision(decision)
        self.decision_changed.emit(decision)

    # ── worker callbacks ─────────────────────────────────────────

    def _on_suggestion(self, suggestion: object, key: tuple[str, str, str]) -> None:
        self._pending.discard(key)
        if isinstance(suggestion, ViewSuggestion):
            self._remember(key, suggestion)

    def _on_failed(self, message: str, key: tuple[str, str, str]) -> None:
        self._pending.discard(key)
        self._attempted.discard(key)
        if key != self._active_key:
            return
        self.recognition_failed.emit()
        self.status_message.emit(message)

    def _remember(self, key: tuple[str, str, str], suggestion: ViewSuggestion) -> None:
        existing = self._suggestions.get(key)
        if (
            existing is not None
            and existing.source is ViewDecisionSource.MANUAL
            and suggestion.source is not ViewDecisionSource.MANUAL
        ):
            return
        self._pending.discard(key)
        self._suggestions[key] = suggestion
        if key == self._active_key:
            self.suggestion_ready.emit(suggestion)

    def _reset_active(self) -> None:
        if self._active_key is not None:
            self._active_key = None
            self.recognition_reset.emit()

    @staticmethod
    def _clip_uid(instance: InstanceMetadata) -> str:
        """Stable per-clip identity: SOP instance UID, path, then series."""
        if instance.sop_instance_uid:
            return instance.sop_instance_uid
        if instance.path is not None:
            return str(instance.path)
        return instance.series_uid

    # ── frame sampling ────────────────────────────────────────────

    def _sample_frames(self, path: Path) -> list[np.ndarray]:
        """Up to :data:`FRAMES_PER_RUN` frames of ``path`` from the cache.

        Uses the stacked cine only when the cache belongs to this clip;
        otherwise the frame just loaded is the only safe sample (the cache
        may still hold the previous clip while the new one is decoding).
        """
        if self._frame_cache.is_ready(path):
            stacked = self._frame_cache.frames
            if stacked is not None and stacked.ndim >= 3 and stacked.shape[0] > 0:
                total = int(stacked.shape[0])
                if total <= FRAMES_PER_RUN:
                    return [stacked[i] for i in range(total)]
                step = total / FRAMES_PER_RUN
                return [stacked[min(total - 1, int(i * step))] for i in range(FRAMES_PER_RUN)]
        cached = self._current_frame_pixels()
        return [cached] if cached is not None else []

    def _build_worker(
        self,
        workflow: ViewRecognitionWorkflow,
        frames: list[np.ndarray],
        *,
        study_uid: str,
        series_uid: str,
    ) -> ViewRecognitionWorker:
        from echo_personal_tool.application.workers.view_recognition_worker import (
            ViewRecognitionWorker,
        )

        return ViewRecognitionWorker(workflow, frames, study_uid=study_uid, series_uid=series_uid)
