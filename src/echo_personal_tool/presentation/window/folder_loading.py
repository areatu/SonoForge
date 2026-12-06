"""Folder load orchestration and last-session preferences."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.application.tab_session import TAB_ORIGIN_FOLDER, TAB_ORIGIN_SERVER
from echo_personal_tool.application.user_preferences import SESSION_SOURCE_FOLDER

logger = logging.getLogger(__name__)


def open_folder_path(
    self: Any, directory: Path, *, origin: str = TAB_ORIGIN_FOLDER, cache_session_id: str = ""
) -> None:
    from echo_personal_tool.application.saved_records import (
        default_logs_dir,
        migrate_legacy_scan_errors,
    )

    # The folder opens in a tab of its own (D-29); a server-backed session
    # keeps its PACS cache id and has no local root.
    root = "" if origin == TAB_ORIGIN_SERVER else str(directory)
    if not self._acquire_tab_for_load(origin, root, cache_session_id):
        return
    try:
        migrate_legacy_scan_errors(directory)
    except OSError as exc:
        log_boundary_failure(logger, "scanner.legacy_log_migration", exc, code="io", level=logging.WARNING)
    self._reset_doppler_mode_override()
    self._controller.open_folder(directory, error_log_path=default_logs_dir() / "scan_errors.log")


def remember_session_source(
    self: Any,
    source: str,
    folder: str | None = None,
    *,
    clip_count: int | None = None,
    save_user_preferences: Callable[..., Any],
) -> None:
    """Record what "Last session" has to reopen next time (Q-05/D-27).

    ``folder`` keeps ``last_opened_folder`` in sync for the disk case; the
    server case records only the source, because the PACS cache is cleared
    on exit and there is no path worth remembering.  The date and clip
    count feed the «Продолжить» label (Э5 §7.1); ``clip_count=None`` keeps
    the previously recorded count (the load may not be finished yet).
    Presenter builds only remember the picker path in RAM — last-session
    paths are never persisted or resumed from the portable drive.
    """
    from datetime import date as _date

    if folder is not None:
        self._last_folder_for_picker = folder
    if not self._profile_capabilities.continue_last_session:
        return
    self._user_preferences.last_session_source = source
    self._user_preferences.last_session_date = _date.today().isoformat()
    if clip_count is not None:
        self._user_preferences.last_session_clip_count = int(clip_count)
    if folder is not None:
        self._user_preferences.last_opened_folder = folder
    save_user_preferences(self._user_preferences)
    if hasattr(self, "_start_page"):
        self._start_page.set_continue_target(
            source,
            self._user_preferences.last_opened_folder,
            date=self._user_preferences.last_session_date,
            clip_count=self._user_preferences.last_session_clip_count,
        )


def open_folder(self: Any) -> None:
    from echo_personal_tool.application.localization import tr
    from echo_personal_tool.presentation.styled_dialogs import styled_select_directory

    # Э3: external dialog/store instances may have written since startup.
    self._recent_store.reload()
    self._start_page.refresh_recent_places()
    start = (
        self._recent_store.last_folder()
        or self._last_folder_for_picker
        or (self._user_preferences.last_opened_folder if self._profile_capabilities.continue_last_session else "")
    )
    directory = styled_select_directory(self, tr("dialog.select_folder"), start)
    if not directory:
        return
    folder = Path(directory)
    # Record immediately for the next picker; `open_folder_path` also covers
    # non-dialog entry points such as the Continue action.
    self._recent_store.record(folder)
    self._start_page.refresh_recent_places()
    self._remember_session_source(SESSION_SOURCE_FOLDER, str(folder))
    self.open_folder_path(folder)
