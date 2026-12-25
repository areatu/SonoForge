"""Applying loaded studies to the main window (extracted from MainWindow).

A genuine controller load replaces the comparison workspace: prepared
anatomy is cleared, the tab load is finished, the CT/MR stack viewer or
the clip gallery is populated, overlay caches reset, the multiview
layout rebuilds when panes are missing, and the first instance
autoloads into the ultrasound focus layout.
"""

from __future__ import annotations

import logging
from time import perf_counter
from typing import Any

logger = logging.getLogger(__name__)


def on_loaded_studies(w: Any, studies: object) -> None:

    if w._prepared_anatomy.annotation is not None:
        w._clear_prepared_anatomy()
    # A genuine controller load replaces the comparison workspace. A plain
    # tab switch in comparison only changes the gallery and never comes here.
    w._tab_coordinator.comparison_origin_tab_id = None
    w._multiview.reset_session()
    study_list = list(studies)
    # Tab-managed loads (acquire/switch/batch) own their selection via
    # _restore_target; only a direct load may autoload the first clip.
    tab_managed_load = w._tab_loading_id is not None
    loaded_tab_id = w._finish_tab_load(study_list)
    n_inst = sum(len(s.instances) for st in study_list for s in st.series)
    logger.info("[MW] _on_studies_loaded: %d studies, %d instances", len(study_list), n_inst)
    w._has_loaded_study = n_inst > 0
    # Route a classic CT/MR multi-file study to the single multi-page stack
    # viewer instead of the clip gallery (#557).
    w._ctmr.apply(study_list)
    w._set_start_page_visible(not w._has_loaded_study)
    w._refresh_tool_buttons()
    w._instance_overlay_cache.clear()
    w._instance_overlay_positions.clear()
    w._study_overlay_positions.clear()
    w._current_overlay_study_uid = None
    w._overlay_sync_instance_uid = None
    w._last_overlay_state = None
    # A new study starts with a visible results box (2026-12-25, item 4).
    w._viewer.results_overlay_controller.reset_hidden()
    w._viewer.set_results_overlay("")
    populate_started_at = perf_counter()
    if not w._ctmr.is_active:
        w._gallery.populate(study_list)
    populate_elapsed_ms = (perf_counter() - populate_started_at) * 1000.0
    logger.info(
        "tree_populate_done studies=%d duration_ms=%.2f",
        len(study_list),
        populate_elapsed_ms,
    )
    if not w._ctmr.is_active:
        w._gallery.request_visible_previews()
    if w._multiview_mode:
        panes_attached = w._pane_left is not None and w._content_splitter.indexOf(w._pane_left) >= 0
        if not w._has_loaded_study or not panes_attached:
            # Empty loads reveal the welcome page; the next study restores
            # existing panes before main-viewer state starts syncing again.
            w._rebuild_layout()
    restored = w._after_tab_loaded(loaded_tab_id, study_list)
    if w._ctmr.is_active:
        # The stack viewer owns the surface; there are no clips to autoload
        # and no reason to enter the ultrasound focus layout.
        return
    if w._has_loaded_study and not restored and not tab_managed_load:
        w._autoload_first_instance(study_list)
    # (§4.8): the automatic entry runs after the first clip is on
    # screen, so the strip and the card have file facts to show at once.
    if w._has_loaded_study:
        w._maybe_enter_focus(study_list)
