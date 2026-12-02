"""Handling completed study-list queries (extracted from OrthancStudyDialog).

Resets per-query caches and selection state, rebuilds rows, re-applies
client filters, triggers progressive enrichment and preselection, sets
the status message and schedules visible-row prefetch.
"""

from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import QTimer

from echo_personal_tool.application.localization import tr

log = logging.getLogger(__name__)


def on_studies_loaded(w: Any, studies: list[Any], error: str | None = None) -> None:
    if not w._is_alive():
        return
    log.info("[DLG] _on_studies_loaded: count=%d failed=%s", len(studies), bool(error))
    w._studies = list(studies or [])
    w._studies_by_uid = {study.study_uid: study for study in w._studies}
    w._series_cache.clear()
    w._series_errors.clear()
    w._series_loaded.clear()
    w._study_stats.clear()
    w._study_thumbnails.clear()
    w._selection.clear()
    w._study_states.clear()
    w._prefetch_queue = [s.study_uid for s in w._studies if s.study_uid]
    w._prefetching.clear()
    w._current_study_uid = ""
    w._history_patient = ""
    w._render_patient_history("", [])
    w._build_study_rows(w._studies)
    # Re-apply the period: rows are rebuilt on every query, and an exact
    # day (or a lookback window) must not silently show studies the user
    # just filtered out.
    w._apply_client_filters()
    w._start_enrichment()
    w._apply_preselected_study()
    if error and not studies:
        # Server unreachable / auth failure / DIMSE refused — surface the
        # reason instead of showing an empty "Ready" list.
        w._set_status(tr("orthanc.find_error", message=error[:200]))
    elif error:
        w._set_status(tr("orthanc.find_error", message=error[:200]))
    elif not studies:
        w._set_status(tr("orthanc.ready"))
    else:
        w._set_status(tr("orthanc.studies_found", count=len(w._studies)))
    w._update_load_button()
    w._update_empty_states()
    w._update_selection_summary()
    QTimer.singleShot(0, w._prefetch_visible_studies)
