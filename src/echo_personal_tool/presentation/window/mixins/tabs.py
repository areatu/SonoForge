"""Feature methods for WindowTabs (extracted)."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, cast

from echo_personal_tool.application.download_history import DownloadHistory
from echo_personal_tool.application.server_io import OrthancCache
from echo_personal_tool.application.tab_session import TAB_ORIGIN_EMPTY, TabSessionManager
from echo_personal_tool.domain.models import StudyMetadata


class WindowTabsMixin:
    """Grouped facade methods; state remains owned by the widget."""

    @property
    def _tabs(self: Any) -> TabSessionManager:
        return cast(TabSessionManager, self._tab_coordinator.tabs)

    @property
    def _tab_loading_id(self: Any) -> str | None:
        return cast(str | None, self._tab_coordinator.loading_tab_id)

    @_tab_loading_id.setter
    def _tab_loading_id(self: Any, value: str | None) -> None:
        self._tab_coordinator.loading_tab_id = value

    @property
    def _restore_target(self: Any) -> tuple[str, str, int] | None:
        return cast(tuple[str, str, int] | None, self._tab_coordinator.restore_target)

    @_restore_target.setter
    def _restore_target(self: Any, value: tuple[str, str, int] | None) -> None:
        self._tab_coordinator.restore_target = value

    @property
    def _pending_tab_view(self: Any) -> tuple[str, str, int, dict] | None:
        """View state of a tab being restored (Э9 §3/§5), owned by the coordinator."""
        return cast(tuple[str, str, int, dict] | None, self._tab_coordinator.pending_view)

    @_pending_tab_view.setter
    def _pending_tab_view(self: Any, value: tuple[str, str, int, dict] | None) -> None:
        self._tab_coordinator.pending_view = value

    @property
    def _folder_study_history(self: Any) -> DownloadHistory:
        """Folder studies of this run, for «Недавние исследования» (Э5 §7.3)."""
        return cast(DownloadHistory, self._tab_coordinator.folder_history)

    @property
    def _folder_study_roots(self: Any) -> dict[str, str]:
        return cast(dict[str, str], self._tab_coordinator.folder_roots)

    def _tab_flush_or_block(self: Any) -> bool:
        """Measurements settle (save / don't save) before leaving the study.

        Window policy (persistence + prompt), so it stays here and is
        handed to the coordinator as a hook; tests replace it to simulate a
        refused flush.
        """
        return cast(bool, self._settle_unsaved_measurements())

    def _tabs_feature_enabled(self: Any) -> bool:
        """Whether both the product profile and user preference allow tabs."""
        return cast(bool, self._profile_capabilities.tabs and self._user_preferences.tabs_enabled)

    def _acquire_tab_for_load(self: Any, origin: str, root: str, cache_session_id: str) -> bool:
        return cast(bool, self._tab_coordinator.acquire_for_load(origin, root, cache_session_id))

    def _open_server_batch(self: Any, studies: list[StudyMetadata], session_id: str) -> bool:
        return cast(bool, self._tab_coordinator.open_batch(studies, session_id))

    def _park_active_tab(self: Any) -> None:
        self._tab_coordinator.park_active()

    def _special_layout_active(self: Any) -> bool:
        """True while Multiview or M-mode shows clips of the study being left."""
        return cast(bool, self._multiview_mode or self._mmode_active)

    def _leave_special_layouts(self: Any) -> None:
        """Multiview and M-mode show the previous study's clips; they end with the tab."""
        if self._multiview_mode:
            self._on_multiview_button()
        if self._mmode_active:
            self._toggle_mmode()

    @contextmanager
    def _batch_study_surface_updates(self: Any) -> Iterator[None]:
        """Coalesce synchronous surface changes, never freeze the whole window.

        Restore the previous flags (also on exceptions/nested calls); updates
        are enabled again before control returns to the async event loop.
        """
        widgets = (self._viewer_stack, self._gallery)
        enabled = [widget.updatesEnabled() for widget in widgets]
        try:
            for widget, was_enabled in zip(widgets, enabled):
                if was_enabled:
                    widget.setUpdatesEnabled(False)
            yield
        finally:
            for widget, was_enabled in zip(widgets, enabled):
                if was_enabled:
                    widget.setUpdatesEnabled(True)

    def _switch_to_tab(self: Any, tab_id: str) -> bool:
        return cast(bool, self._tab_coordinator.switch_to(tab_id))

    def _close_extra_tabs_for_single_mode(self: Any) -> bool:
        return cast(bool, self._tab_coordinator.close_extra_tabs_for_single_mode())

    def _on_tab_selected(self: Any, tab_id: str) -> None:
        self._tab_coordinator.on_selected(tab_id)

    def _on_tab_close_requested(self: Any, tab_id: str) -> None:
        self._tab_coordinator.on_close_requested(tab_id)

    def _open_empty_tab_shortcut(self: Any) -> None:
        """Create and activate a blank tab when the tab workspace is enabled."""
        if not self._user_preferences.tabs_enabled:
            return
        if (
            self._tab_coordinator.busy()
            or not self._tab_flush_or_block()
            or not self._tab_coordinator.ensure_capacity()
        ):
            return
        tab = self._tabs.open_tab(origin=TAB_ORIGIN_EMPTY, activate=False)
        if not self._switch_to_tab(tab.tab_id):
            # A persistence refusal must not leave a hidden empty tab behind.
            self._tabs.close_tab(tab.tab_id)

    def _cycle_tab(self: Any, step: int) -> None:
        self._tab_coordinator.cycle(step)

    def _close_active_tab_shortcut(self: Any) -> None:
        self._tab_coordinator.close_active()

    @property
    def _orthanc_cache(self: Any) -> OrthancCache:
        return cast(OrthancCache, self._download_coordinator.cache)

    @property
    def _download_history(self: Any) -> DownloadHistory:
        return cast(DownloadHistory, self._download_coordinator.history)

    def _queue_cache_purge(self: Any, session_id: str) -> None:
        self._download_coordinator.queue_purge(session_id)

    def _process_pending_cache_purges(self: Any) -> None:
        self._download_coordinator.process_pending_purges()

    def _tab_caption(self: Any, tab: Any) -> str:  # noqa: ANN001 - TabSession
        return cast(str, self._tab_coordinator.caption(tab))

    def _update_main_stack(self: Any) -> None:
        self._tab_coordinator.update_main_stack()

    def _finish_tab_load(self: Any, studies: list) -> str | None:
        return cast(str | None, self._tab_coordinator.finish_load(studies))

    def _abort_tab_load(self: Any) -> None:
        self._tab_coordinator.abort_load()

    def _after_tab_loaded(self: Any, loaded_tab_id: str | None, studies: list) -> bool:
        return cast(bool, self._tab_coordinator.after_loaded(loaded_tab_id, studies))
