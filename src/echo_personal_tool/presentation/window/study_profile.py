"""Study-profile changes and their tool-panel consequences."""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr


def on_study_profile_changed(self: Any, profile_id: str) -> None:
    """The header picked another study type: retune the panel and the report.

    The profile is a preference (the physician works the same way tomorrow),
    a filter over the stored layout (so nothing measured or arranged is
    lost), and the source of the report format when the tab has no explicit
    choice of its own.  A running protocol owns the tool set, so the switch
    is refused while one is active.
    """
    from dataclasses import replace as _replace

    from echo_personal_tool.application.user_preferences import save_user_preferences
    from echo_personal_tool.domain.study_profiles import study_profile

    chosen = study_profile(profile_id)
    if self._protocol_is_running():
        self._show_status(tr("system_bar.study_profile_locked"))
        self._system_bar.set_study_profile(self._study_profile_id())
        return
    self._user_preferences = _replace(self._user_preferences, study_profile=chosen.id)
    save_user_preferences(self._user_preferences)
    self._system_bar.set_study_profile(chosen.id)
    self._tool_panel.rebuild_menu_with_preferences(self._user_preferences)
    self._tool_panel.set_protocols(self._available_protocols())
    self._show_status(tr("system_bar.study_profile_changed", name=tr(chosen.title_key)))
    self.report_coordinator.set_allowed_profiles(chosen.report_profile_ids)
