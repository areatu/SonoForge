"""Unit tests for the user-preferences application pass (seam 70).

``presentation.window.preferences`` threads one preferences object through
every subsystem of the shell.  ``apply_clinical_theme`` and
``save_user_preferences`` are resolved through the
``presentation.main_window`` module at call time, so the historical patch
points keep working — the tests below patch exactly those paths.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation import main_window
from echo_personal_tool.presentation.window import preferences

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def _qt_app(qapp):
    """QIcon construction at line ~106 aborts without a live QApplication."""
    yield qapp


def _prefs(**over) -> SimpleNamespace:
    base = dict(
        tabs_enabled=True,
        shortcut_overrides_json="{}",
        measurement_persistence_enabled=True,
        start_page_show_patient_data=True,
        last_session_source="folder",
        last_opened_folder="/tmp",
        last_session_date="2026-01-01",
        last_session_clip_count=3,
        ui_font_size=14,
        results_overlay_custom_position=False,
        language="ru",
        theme_mode="dark",
        accent_palette="teal",
        native_window_frame=False,
        magnetic_snap_enabled=True,
        auto_play=False,
        area_tool_mode="planimeter",
        lv_contour_input="septal",
        atrial_contour_input="lateral",
        thumbnail_scale=1.0,
        thumbnail_sort_mode="name",
        playback_speed_multiplier=1.0,
        show_dicom_tag_inspector=False,
        reference_norm_dots=False,
        study_profile="echo",
    )
    base.update(over)
    return SimpleNamespace(**base)


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeWindow:
    def __init__(self) -> None:
        self.log: list = []
        self._presenter = SimpleNamespace(
            intercept_preferences=lambda prefs: prefs,
        )
        self._enforce_profile_preferences = _recorder(self.log, "enforce_profile")
        self._close_extra_tabs_for_single_mode = _recorder(self.log, "close_extra_tabs", True)
        self._apply_layout_preferences = _recorder(self.log, "apply_layout")
        self._title_bar = SimpleNamespace(
            set_tabs_visible=_recorder(self.log, "set_tabs_visible"),
            isHidden=lambda: False,
            reload_icons=_recorder(self.log, "title_reload_icons"),
            update_control_height=_recorder(self.log, "title_update_height"),
        )
        self.isFullScreen = lambda: False
        self._profile_capabilities = SimpleNamespace(tabs=True)
        self._instance_overlay_positions = {"uid-1": (5, 5)}
        self._study_overlay_positions = {"study-1": (7, 7)}
        self._last_overlay_position = (5, 5)
        self._current_overlay_study_uid = "study-1"
        self._tab_coordinator = SimpleNamespace(refresh_strip=_recorder(self.log, "refresh_strip"))
        self._reload_ui_language = _recorder(self.log, "reload_ui_language")
        self._gallery = SimpleNamespace(
            reload_text=_recorder(self.log, "gallery_reload_text"),
            apply_scale=_recorder(self.log, "gallery_apply_scale"),
            set_sort_mode=_recorder(self.log, "gallery_set_sort_mode"),
        )
        self._tool_panel = SimpleNamespace(
            update_font_metrics=_recorder(self.log, "panel_update_font_metrics"),
            set_auto_play=_recorder(self.log, "panel_set_auto_play"),
            set_dicom_inspector_visible=_recorder(self.log, "panel_dicom_visible"),
            rebuild_menu_with_preferences=_recorder(self.log, "panel_rebuild_menu"),
            set_reference_sex_provider=_recorder(self.log, "panel_sex_provider"),
            set_norms_visible=_recorder(self.log, "panel_norms_visible"),
            controls=SimpleNamespace(
                _magnetic_snap_check=SimpleNamespace(
                    blockSignals=lambda flag: None,
                    setChecked=_recorder(self.log, "magnetic_checked"),
                )
            ),
        )
        self._tool_row = None
        self._tool_rail = None
        self.report_coordinator = SimpleNamespace(apply_preferences=_recorder(self.log, "report_apply_prefs"))
        self.setWindowIcon = _recorder(self.log, "set_window_icon")
        self.apply_window_frame_mode = _recorder(self.log, "apply_window_frame_mode")
        self._last_native_frame_applied = None
        self.is_native_window_frame = lambda: True
        self._install_win32_chrome = _recorder(self.log, "install_win32_chrome")
        self._system_bar = SimpleNamespace(
            reload_icons=_recorder(self.log, "system_reload_icons"),
            set_study_profile=_recorder(self.log, "system_study_profile"),
        )
        self.apply_status_bar_tokens = _recorder(self.log, "status_bar_tokens")
        self._refresh_reference_window_theme = _recorder(self.log, "refresh_reference_theme")
        self._viewer = SimpleNamespace(
            refresh_hint_theme=_recorder(self.log, "viewer_hint_theme"),
            set_magnetic_snap_enabled=_recorder(self.log, "viewer_magnetic"),
            set_area_tool_mode=_recorder(self.log, "viewer_area_mode"),
            set_lv_contour_input=_recorder(self.log, "viewer_lv_input"),
            set_atrial_contour_input=_recorder(self.log, "viewer_atrial_input"),
            apply_user_preferences=_recorder(self.log, "viewer_apply_prefs"),
        )
        self._controller = SimpleNamespace(
            set_playback_speed_multiplier=_recorder(self.log, "set_playback_speed"),
            state_manager=SimpleNamespace(snapshot="SNAPSHOT"),
        )
        self._refresh_dicom_inspector = _recorder(self.log, "refresh_dicom_inspector")
        self._apply_tool_button_gates = _recorder(self.log, "tool_button_gates")
        self._row_reference_sex = "SEX-PROVIDER"
        self._apply_tool_panel_frame = _recorder(self.log, "tool_panel_frame")
        self._sync_results_overlay = _recorder(self.log, "sync_results_overlay")
        self._sync_measurement_persistence = _recorder(self.log, "sync_persistence")
        self._refresh_start_page_recents = _recorder(self.log, "refresh_recents")


class _FakeSignalBlocker:
    """Stands in for QSignalBlocker: a real one would crash on a non-QObject."""

    def __init__(self, obj) -> None:
        self.obj = obj

    def __enter__(self):
        return self.obj

    def __exit__(self, *_exc) -> bool:
        return False


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(preferences, "QSignalBlocker", _FakeSignalBlocker)
    monkeypatch.setattr(preferences, "configure_shortcuts", _recorder([], "configure_shortcuts"))
    monkeypatch.setattr(preferences, "ui_font", lambda *, pixel_size: f"font-{pixel_size}")
    monkeypatch.setattr(preferences, "QApplication", SimpleNamespace(instance=lambda: None))
    monkeypatch.setattr(
        "echo_personal_tool.application.localization.set_language",
        _recorder([], "set_language"),
    )
    monkeypatch.setattr(
        "echo_personal_tool.presentation.main_window.apply_clinical_theme",
        _recorder([], "apply_clinical_theme"),
    )
    monkeypatch.setattr(
        "echo_personal_tool.presentation.main_window.save_user_preferences",
        _recorder([], "save_user_preferences"),
    )


def test_the_effective_preferences_object_is_what_gets_stored() -> None:
    w = FakeWindow()
    effective = _prefs(language="en")
    w._presenter.intercept_preferences = lambda _p: effective
    preferences.apply_user_preferences_inner(
        w,
        _prefs(),
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert w._user_preferences is effective


def test_a_refused_single_tab_mode_restores_tabs_and_persists(monkeypatch) -> None:
    w = FakeWindow()
    w._close_extra_tabs_for_single_mode = _recorder(w.log, "close_extra_tabs", False)
    saved: list = []
    monkeypatch.setattr(
        "echo_personal_tool.presentation.main_window.save_user_preferences",
        _recorder(saved, "save_user_preferences"),
    )
    prefs = _prefs(tabs_enabled=False)
    preferences.apply_user_preferences_inner(
        w,
        prefs,
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert prefs.tabs_enabled is True
    assert len(saved) == 1
    assert w._user_preferences.tabs_enabled is True


def test_a_successful_single_tab_switch_does_not_persist(monkeypatch) -> None:
    w = FakeWindow()
    saved: list = []
    monkeypatch.setattr(
        "echo_personal_tool.presentation.main_window.save_user_preferences",
        _recorder(saved, "save_user_preferences"),
    )
    preferences.apply_user_preferences_inner(
        w,
        _prefs(tabs_enabled=False),
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert saved == []


def test_overlay_positions_reset_without_the_custom_position() -> None:
    w = FakeWindow()
    preferences.apply_user_preferences_inner(
        w,
        _prefs(results_overlay_custom_position=False),
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert w._instance_overlay_positions == {}
    assert w._study_overlay_positions == {}
    assert w._last_overlay_position is None
    assert w._current_overlay_study_uid is None


def test_overlay_positions_survive_with_the_custom_position() -> None:
    w = FakeWindow()
    preferences.apply_user_preferences_inner(
        w,
        _prefs(results_overlay_custom_position=True),
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert w._instance_overlay_positions == {"uid-1": (5, 5)}
    assert w._last_overlay_position == (5, 5)


def test_the_language_is_switched_before_the_ui_rebuild(monkeypatch) -> None:
    languages: list = []
    monkeypatch.setattr(
        "echo_personal_tool.application.localization.set_language",
        _recorder(languages, "set_language"),
    )
    w = FakeWindow()
    preferences.apply_user_preferences_inner(
        w,
        _prefs(language="en"),
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert languages == [("set_language", ("en",), {})]
    strip = [entry[0] for entry in w.log]
    assert strip.index("refresh_strip") > 0


def test_the_theme_pass_runs_once_and_is_cached(monkeypatch) -> None:
    themes: list = []
    monkeypatch.setattr(
        "echo_personal_tool.presentation.main_window.apply_clinical_theme",
        _recorder(themes, "apply_clinical_theme"),
    )
    w = FakeWindow()
    prefs = _prefs(ui_font_size=15, theme_mode="light", accent_palette="amber")
    preferences.apply_user_preferences_inner(
        w,
        prefs,
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert len(themes) == 1
    preferences.apply_user_preferences_inner(
        w,
        prefs,
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert len(themes) == 1  # same theme key → skipped
    preferences.apply_user_preferences_inner(
        w,
        _prefs(ui_font_size=17),
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert len(themes) == 2


def test_a_changed_native_frame_flag_reapplies_the_window_mode() -> None:
    w = FakeWindow()
    preferences.apply_user_preferences_inner(
        w,
        _prefs(native_window_frame=True),
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert ("apply_window_frame_mode", (True,), {}) in w.log
    assert w._last_native_frame_applied is True


def test_an_unchanged_native_frame_flag_is_skipped() -> None:
    w = FakeWindow()
    w._last_native_frame_applied = False
    preferences.apply_user_preferences_inner(
        w,
        _prefs(native_window_frame=False),
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert ("apply_window_frame_mode", (False,), {}) not in w.log


def test_a_non_native_frame_installs_the_win32_chrome() -> None:
    w = FakeWindow()
    w.is_native_window_frame = lambda: False
    preferences.apply_user_preferences_inner(
        w,
        _prefs(),
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert ("install_win32_chrome", (), {}) in w.log


def test_the_viewer_setters_follow_the_preferences() -> None:
    w = FakeWindow()
    prefs = _prefs(
        magnetic_snap_enabled=False,
        area_tool_mode="trace",
        lv_contour_input="apex",
        atrial_contour_input="septal",
    )
    preferences.apply_user_preferences_inner(
        w,
        prefs,
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert ("viewer_magnetic", (False,), {}) in w.log
    assert ("viewer_area_mode", ("trace",), {}) in w.log
    assert ("viewer_lv_input", ("apex",), {}) in w.log
    assert ("viewer_atrial_input", ("septal",), {}) in w.log
    assert ("viewer_apply_prefs", (prefs,), {}) in w.log


def test_the_final_pass_syncs_overlays_persistence_and_recents() -> None:
    w = FakeWindow()
    stored = _prefs()
    effective = _prefs()
    w._presenter.intercept_preferences = lambda _p: effective
    preferences.apply_user_preferences_inner(
        w,
        stored,
        save_user_preferences=main_window.save_user_preferences,
        apply_clinical_theme=main_window.apply_clinical_theme,
    )
    assert ("sync_results_overlay", ("SNAPSHOT",), {}) in w.log
    assert ("sync_persistence", (stored, effective), {}) in w.log
    assert ("refresh_recents", (), {}) in w.log
