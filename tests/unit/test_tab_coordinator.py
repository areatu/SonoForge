"""TabCoordinator: the tab load sequence without a real window (N-08, Э9).

The window-level behaviour is covered by ``test_main_window_tabs.py``; this
module drives the extracted coordinator against a fake host, so the sequence
(acquire → park → load → finish/abort) is testable without MainWindow.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from types import SimpleNamespace

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QMessageBox

from echo_personal_tool.application.download_history import DownloadHistory
from echo_personal_tool.application.tab_clinical_memory import TabClinicalMemory
from echo_personal_tool.application.tab_session import (
    MAX_OPEN_TABS,
    TAB_ORIGIN_EMPTY,
    TAB_ORIGIN_FOLDER,
    TAB_ORIGIN_SERVER,
    TabSessionManager,
)
from echo_personal_tool.domain.models.metadata import (
    InstanceMetadata,
    SeriesMetadata,
    StudyMetadata,
)
from echo_personal_tool.presentation.tab_coordinator import TabCoordinator

pytestmark = pytest.mark.gui


class _FakeViewer(QObject):
    """QObject so ``QSignalBlocker`` in ``after_loaded`` has something to block."""

    def __init__(self) -> None:
        super().__init__()
        self.cleared = 0
        self.overlay = (0.0, 0.0)

    def clear(self) -> None:
        self.cleared += 1

    def results_overlay_position(self) -> tuple[float, float]:
        return self.overlay

    def set_results_overlay_position(self, x: float, y: float) -> None:
        self.overlay = (float(x), float(y))


class _FakeGallery:
    def __init__(self) -> None:
        self.selected: list[str] = []

    def select_instance(self, instance) -> None:  # noqa: ANN001 - InstanceMetadata
        self.selected.append(instance.sop_instance_uid)


class _FakeStrip:
    def __init__(self) -> None:
        self.rendered: list[tuple[list[tuple[str, str]], str | None]] = []

    def set_tabs(self, tabs, active_tab_id) -> None:  # noqa: ANN001 - Qt signal payload
        self.rendered.append((list(tabs), active_tab_id))


class _FakeStack:
    """Mirrors the two pages of the real stack: content (0) and placeholder (1)."""

    def __init__(self) -> None:
        self.index = 0
        self.content = object()
        self.placeholder = object()

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 - Qt naming
        self.index = index

    def currentWidget(self):  # noqa: ANN201 - one of the two page markers
        return self.content if self.index == 0 else self.placeholder


class _FakeEmptyPage:
    def __init__(self) -> None:
        self.messages: list[tuple[str, str]] = []

    def show_message(self, title: str, body: str) -> None:
        self.messages.append((title, body))


class _FakeSlider:
    def __init__(self, value: int = 0) -> None:
        self._value = value

    def value(self) -> int:
        return self._value

    def setValue(self, value: int) -> None:  # noqa: N802 - Qt naming
        self._value = value


class _FakeToggle:
    """``window_slider``/``level_slider``/``dr_slider`` wrappers of the tool panel."""

    def __init__(self, value: int = 0) -> None:
        self._slider = _FakeSlider(value)

    def slider(self) -> _FakeSlider:
        return self._slider


class _FakeControls:
    def __init__(self) -> None:
        self.window_slider = _FakeToggle(100)
        self.level_slider = _FakeToggle(50)
        self.dr_slider = _FakeToggle(40)


class _FakeToolPanel:
    def __init__(self) -> None:
        self.controls = _FakeControls()


class _FakeOverlay:
    def __init__(self) -> None:
        self.started = 0
        self.stopped = 0

    def start(self, message: str) -> None:
        self.started += 1

    def stop(self) -> None:
        self.stopped += 1


class FakeWindow:
    """The ``TabWindow`` surface the coordinator declares, plus call recorders."""

    def __init__(self, *, tabs_enabled: bool = True, flush: bool = True) -> None:
        self._user_preferences = SimpleNamespace(tabs_enabled=tabs_enabled)
        self._store: dict[str, object] = {}
        self._controller = SimpleNamespace(
            state_manager=SimpleNamespace(
                snapshot=SimpleNamespace(current_frame_index=0, instance=None),
            ),
            measurement_persistence=SimpleNamespace(store=self._store),
            load_pre_scanned_studies=self.load_studies,
            snapshot_tab_clinical_memory=self.snapshot_memory,
        )
        self._viewer = _FakeViewer()
        self._tool_panel = _FakeToolPanel()
        self._gallery = _FakeGallery()
        self._tab_strip = _FakeStrip()
        self._main_stack = _FakeStack()
        self._content_widget = self._main_stack.content
        self._empty_tab_page = _FakeEmptyPage()
        self._study_loading_overlay = _FakeOverlay()
        self._download_history = DownloadHistory()
        self.flush_ok = flush
        self.statuses: list[str] = []
        self.flushes = 0
        self.purges: list[str] = []
        self.purge_processed = 0
        self.special_layout = False
        self.left_layouts = 0
        self.doppler_resets = 0
        self.loaded: list[list[StudyMetadata]] = []
        self.loaded_memory: list[TabClinicalMemory | None] = []
        self.load_result: bool | Exception = True
        self.load_results: list[bool | Exception] = []
        self.memory: TabClinicalMemory | None = None
        self.selected: list[str] = []
        self.has_loaded_study = True
        self.start_page_visible = 0
        self.recents_refreshed = 0
        self.clip_counts: list[int] = []

    # host hooks -----------------------------------------------------
    def _show_status(self, message: str) -> None:
        self.statuses.append(message)

    def _tab_flush_or_block(self) -> bool:
        self.flushes += 1
        return self.flush_ok

    def _queue_cache_purge(self, session_id: str) -> None:
        if session_id:
            self.purges.append(session_id)

    def _process_pending_cache_purges(self) -> None:
        self.purge_processed += 1

    def _special_layout_active(self) -> bool:
        return self.special_layout

    def _leave_special_layouts(self) -> None:
        self.left_layouts += 1
        self.special_layout = False

    def _reset_doppler_mode_override(self) -> None:
        self.doppler_resets += 1

    @contextmanager
    def _batch_study_surface_updates(self):
        yield

    def _on_instance_selected(self, selected: InstanceMetadata) -> None:
        self.selected.append(selected.sop_instance_uid)

    def _set_start_page_visible(self, visible: bool) -> None:
        self.start_page_visible = 1 if visible else 0
        self._has_loaded_study = not visible

    def _refresh_start_page_recents(self) -> None:
        self.recents_refreshed += 1

    def _update_last_session_clip_count(self, clip_count: int) -> None:
        self.clip_counts.append(int(clip_count))

    # recorder for the controller ------------------------------------
    def load_studies(self, studies, *, clinical_memory=None) -> bool:  # noqa: ANN001 - controller signature
        self.loaded.append(list(studies))
        self.loaded_memory.append(clinical_memory)
        outcome = self.load_results.pop(0) if self.load_results else self.load_result
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def snapshot_memory(self) -> TabClinicalMemory | None:
        return self.memory


def _instance(uid: str) -> InstanceMetadata:
    return InstanceMetadata(
        sop_instance_uid=uid,
        series_uid=f"{uid}.series",
        modality="US",
        number_of_frames=4,
        pixel_spacing=(0.5, 0.5),
        frame_time_ms=33.3,
        series_description="A4C",
        path=None,
    )


def _studies(prefix: str) -> list[StudyMetadata]:
    series = SeriesMetadata(
        series_uid=f"{prefix}.series",
        study_uid=f"{prefix}.study",
        modality="US",
        description="A4C",
        instances=(_instance(f"{prefix}.0"),),
    )
    return [StudyMetadata(study_uid=f"{prefix}.study", study_datetime=datetime(2026, 10, 1, 9), series=(series,))]


def _finish(coordinator: TabCoordinator, studies: list[StudyMetadata]) -> str | None:
    """What the window does when the controller publishes a study set."""
    tab_id = coordinator.finish_load(studies)
    coordinator.after_loaded(tab_id, studies)
    return tab_id


def _coordinator(**kwargs) -> tuple[TabCoordinator, FakeWindow]:
    window = FakeWindow(**kwargs)
    coordinator = TabCoordinator(window)
    coordinator.open_empty_tab()
    return coordinator, window


def test_the_first_load_fills_the_starting_empty_tab() -> None:
    coordinator, window = _coordinator()
    empty_id = coordinator.tabs.active_tab_id

    assert coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "") is True

    assert len(coordinator.tabs) == 1
    assert coordinator.tabs.active_tab_id == empty_id
    assert coordinator.tabs.active.origin == TAB_ORIGIN_FOLDER
    assert coordinator.loading_tab_id == empty_id
    assert window._main_stack.index == 1, "the placeholder stays until studies arrive"


def test_a_second_folder_parks_the_first_tab_and_opens_another() -> None:
    coordinator, _ = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))

    assert coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "") is True

    assert len(coordinator.tabs) == 2
    assert coordinator.tabs.get(first).studies, "the parked tab keeps its studies"
    assert coordinator.tabs.active.root == "/data/B"


def test_a_load_is_refused_while_another_is_in_flight() -> None:
    coordinator, window = _coordinator()
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")

    assert coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "") is False

    assert len(coordinator.tabs) == 1
    assert window.statuses, "the refusal is explained in the status bar"


def test_a_load_is_refused_when_measurements_cannot_be_flushed() -> None:
    coordinator, window = _coordinator(flush=False)

    assert coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "") is False

    assert window.flushes == 1
    assert coordinator.tabs.active.origin == TAB_ORIGIN_EMPTY
    assert coordinator.loading_tab_id is None


def test_with_tabs_disabled_the_source_is_replaced_and_the_old_cache_purged() -> None:
    coordinator, window = _coordinator(tabs_enabled=False)
    coordinator.acquire_for_load(TAB_ORIGIN_SERVER, "", "z3-old")
    _finish(coordinator, _studies("old"))

    assert coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/new", "") is True

    assert len(coordinator.tabs) == 1
    assert coordinator.tabs.active.root == "/data/new"
    assert window.purges == ["z3-old"], "the replaced session leaves the cache"


def test_finish_load_attaches_the_studies_to_the_loading_tab() -> None:
    coordinator, _ = _coordinator()
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")

    tab_id = coordinator.finish_load(_studies("a"))

    assert tab_id == coordinator.tabs.active_tab_id
    assert coordinator.tabs.get(tab_id).studies == _studies("a")
    assert coordinator.loading_tab_id is None


def test_abort_returns_to_the_tab_the_viewer_came_from() -> None:
    coordinator, _ = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    assert coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "") is True
    _finish(coordinator, _studies("b"))
    second = coordinator.tabs.active_tab_id

    assert coordinator.switch_to(first) is True
    coordinator.abort_load()

    assert coordinator.tabs.active_tab_id == second, "the refused switch rolls back"
    assert coordinator.loading_tab_id is None


def test_switching_back_reloads_the_parked_studies_and_restores_the_clip() -> None:
    coordinator, window = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    # the viewer shows a clip of A: parking the tab stores it for the return
    window._controller.state_manager.snapshot = SimpleNamespace(
        current_frame_index=2,
        instance=SimpleNamespace(sop_instance_uid="a.0"),
    )
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    _finish(coordinator, _studies("b"))
    window.loaded.clear()

    assert coordinator.switch_to(first) is True
    assert window.loaded[-1] == _studies("a"), "no rescan: the tab's own studies are pushed back"

    assert coordinator.after_loaded(first, _studies("a")) is True
    assert window.selected == ["a.0"], "the clip the tab was showing comes back"


def test_parking_a_tab_keeps_its_clinical_memory_and_the_return_adopts_it() -> None:
    coordinator, window = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    parked = TabClinicalMemory(manual_inputs={"a.study": {"bsa": 1.9}})
    window.memory = parked

    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    _finish(coordinator, _studies("b"))
    window.memory = None
    assert coordinator.switch_to(first) is True
    _finish(coordinator, _studies("a"))

    assert coordinator.tabs.get(first).clinical_memory is parked
    assert window.loaded_memory[-1] is parked, "the returning tab hands its values back"


def test_closing_the_active_tab_hands_the_neighbour_its_parked_memory() -> None:
    coordinator, window = _coordinator()
    neighbour = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    _finish(coordinator, _studies("b"))
    parked = TabClinicalMemory(manual_inputs={"b.study": {"bsa": 1.8}})
    window.memory = parked
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    window.memory = None
    closing = coordinator.tabs.active_tab_id
    assert closing != neighbour

    coordinator.on_close_requested(closing)
    _finish(coordinator, _studies("b"))

    assert coordinator.tabs.active_tab_id == neighbour
    assert coordinator.tabs.get(neighbour).clinical_memory is parked
    assert window.loaded_memory[-1] is parked, "a close is a return, not a new source"


def test_a_refused_switch_keeps_the_previous_tab_without_reloading_it() -> None:
    coordinator, window = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    parked = TabClinicalMemory(manual_inputs={"a.study": {"bsa": 1.9}})
    window.memory = parked
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    _finish(coordinator, _studies("b"))
    previous = coordinator.tabs.active_tab_id
    window.memory = None
    window.loaded.clear()
    window.loaded_memory.clear()
    window.load_result = False

    assert coordinator.switch_to(first) is False

    assert coordinator.tabs.active_tab_id == previous, "the refusal rolls back to the visible tab"
    assert len(window.loaded) == 1, "a refusal never reloads the old tab on top of intact state"
    assert coordinator.loading_tab_id is None
    assert coordinator.tabs.get(first).clinical_memory is parked, "the target keeps its own snapshot"


def test_a_failed_switch_reloads_the_previous_tab_with_its_memory() -> None:
    coordinator, window = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    window.memory = TabClinicalMemory(manual_inputs={"a.study": {"bsa": 1.9}})
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    _finish(coordinator, _studies("b"))
    previous = coordinator.tabs.active_tab_id
    parked_b = TabClinicalMemory(manual_inputs={"b.study": {"hr": 68}})
    window.memory = parked_b
    window.loaded.clear()
    window.loaded_memory.clear()
    window.load_results = [RuntimeError("decoder died")]

    with pytest.raises(RuntimeError):
        coordinator.switch_to(first)

    assert coordinator.tabs.active_tab_id == previous, "the viewer goes back to the tab it came from"
    assert window.loaded[-1] == _studies("b"), "the old tab is reloaded, not just re-marked active"
    assert window.loaded_memory[-1] is parked_b, "its parked values are handed back"
    _finish(coordinator, _studies("b"))
    assert coordinator.tabs.get(previous).clinical_memory is parked_b
    assert coordinator.loading_tab_id is None


def test_a_failed_recovery_does_not_loop_or_leave_the_loading_mark() -> None:
    coordinator, window = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    _finish(coordinator, _studies("b"))
    previous = coordinator.tabs.active_tab_id
    window.load_results = [RuntimeError("decoder died"), RuntimeError("decoder died")]

    with pytest.raises(RuntimeError):
        coordinator.switch_to(first)

    assert coordinator.tabs.active_tab_id == previous
    assert coordinator.loading_tab_id is None, "the failed recovery must not keep the busy mark"
    window.load_results = []
    window.load_result = True
    assert coordinator.switch_to(first) is True, "a later switch is not blocked by the failed recovery"


def test_a_new_source_in_the_same_tab_drops_the_parked_memory() -> None:
    coordinator, _ = _coordinator()
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    tab = coordinator.tabs.active
    tab.clinical_memory = TabClinicalMemory(manual_inputs={"a.study": {"bsa": 1.9}})

    coordinator.loading_tab_id = tab.tab_id
    coordinator.previous_tab_id = None  # a new source, not a tab switch
    coordinator.finish_load(_studies("b"))

    assert not tab.clinical_memory


def test_parking_without_a_snapshot_drops_the_previous_memory() -> None:
    coordinator, window = _coordinator()
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    tab = coordinator.tabs.active
    tab.clinical_memory = TabClinicalMemory(manual_inputs={"a.study": {"bsa": 1.9}})

    window.memory = None
    coordinator.park_active()

    assert not tab.clinical_memory, "a no-memory park cannot resurrect an old snapshot"


def test_switch_is_refused_while_loading() -> None:
    coordinator, _ = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    second = coordinator.tabs.active_tab_id

    # Switching to a non-loading tab is allowed while another tab loads.
    assert coordinator.switch_to(first) is True
    assert coordinator.tabs.active_tab_id == first

    # Switching TO the loading tab is still refused.
    assert coordinator.switch_to(second) is False
    assert coordinator.tabs.active_tab_id == first


def test_a_background_download_lands_in_its_own_tab() -> None:
    coordinator, window = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    second = coordinator.tabs.active_tab_id
    assert coordinator.switch_to(first) is True
    assert coordinator.loading_tab_id == second, "the download keeps its tab while another one is shown"
    window.loaded.clear()

    coordinator.finish_background_load(_studies("b"))

    assert coordinator.loading_tab_id is None
    assert coordinator.tabs.get(second).studies == _studies("b")
    assert coordinator.tabs.active_tab_id == first, "the visible tab does not move"
    assert window.loaded == [], "a background download never pushes into the view"
    assert coordinator.switch_to(second) is True, "the finished download is switchable"


def test_a_failed_background_download_releases_the_loading_mark() -> None:
    coordinator, _ = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    second = coordinator.tabs.active_tab_id
    assert coordinator.switch_to(first) is True

    coordinator.fail_background_load()

    assert coordinator.loading_tab_id is None
    assert coordinator.tabs.active_tab_id == first
    assert coordinator.switch_to(second) is True


def test_the_limit_asks_before_closing_the_oldest_inactive_tab(monkeypatch) -> None:
    coordinator, _ = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/0", "")
    _finish(coordinator, _studies("s0"))
    for index in range(1, MAX_OPEN_TABS):
        coordinator.tabs.open_tab(origin=TAB_ORIGIN_FOLDER, root=f"/data/{index}", studies=_studies(f"s{index}"))
    assert coordinator.tabs.is_full

    asked: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "question",
        staticmethod(lambda *args, **kwargs: asked.append(args[2]) or QMessageBox.StandardButton.No),
    )
    assert coordinator.ensure_capacity() is False
    assert asked, "the limit must be a question, not a silent close"
    assert len(coordinator.tabs) == MAX_OPEN_TABS

    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    assert coordinator.ensure_capacity() is True
    assert first not in coordinator.tabs, "the oldest inactive tab goes first"
    assert len(coordinator.tabs) == MAX_OPEN_TABS - 1


def test_a_batch_opens_one_tab_per_study_and_records_the_history() -> None:
    coordinator, window = _coordinator()

    assert coordinator.open_batch(_studies("a") + _studies("b"), "sess-1") is True

    tabs = coordinator.tabs.tabs
    assert [tab.cache_session_id for tab in tabs] == ["sess-1", "sess-1"]
    assert window.loaded[-1] == _studies("a"), "only the first study loads now"
    assert [record.study_uid for record in window._download_history.records()] == ["b.study", "a.study"]


def test_a_batch_with_tabs_disabled_loads_wholesale() -> None:
    coordinator, window = _coordinator(tabs_enabled=False)
    batch = _studies("a") + _studies("b")

    assert coordinator.open_batch(batch, "sess-1") is True

    assert len(coordinator.tabs) == 1
    assert window.loaded[-1] == batch


def test_caption_numbers_the_tabs_and_names_the_series() -> None:
    coordinator, _ = _coordinator()
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")

    _finish(coordinator, _studies("a"))

    caption = coordinator.caption(coordinator.tabs.active)
    assert caption.startswith("1 ·")
    assert "A4C" in caption


def test_main_stack_shows_the_welcome_page_for_an_empty_tab() -> None:
    # Э5 (spec 2026-10-07 §7): the empty tab carries the welcome page, not the
    # plain placeholder — that one is reserved for a fresh load into a busy tab.
    coordinator, window = _coordinator()

    coordinator.update_main_stack()

    assert window._main_stack.index == 0
    assert window.start_page_visible == 1
    assert window._has_loaded_study is False
    assert window._empty_tab_page.messages == []


def test_main_stack_shows_the_loading_placeholder_for_a_fresh_load() -> None:
    coordinator, window = _coordinator()
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")

    coordinator.update_main_stack()

    assert window._main_stack.index == 1
    assert window._empty_tab_page.messages, "a fresh load explains what is happening"


def test_main_stack_keeps_the_previous_image_during_a_switch() -> None:
    coordinator, window = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    _finish(coordinator, _studies("b"))
    assert window._main_stack.index == 0

    assert coordinator.switch_to(first) is True

    assert window._study_loading_overlay.started == 1
    assert window._main_stack.index == 0, "the old image stays until the tab's studies arrive"
    _finish(coordinator, _studies("a"))
    assert window._study_loading_overlay.stopped >= 1


def test_after_loaded_clears_the_retained_image_for_a_never_visited_tab() -> None:
    coordinator, window = _coordinator()
    first = coordinator.tabs.active_tab_id
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "")
    _finish(coordinator, _studies("b"))

    assert coordinator.switch_to(first) is True
    _finish(coordinator, _studies("a"))

    assert window._viewer.cleared == 1, "no old pixels are presented as the tab's content"


def test_leaving_a_special_layout_happens_only_when_one_is_active() -> None:
    coordinator, window = _coordinator()
    window.special_layout = True

    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")

    assert window.left_layouts == 1
    _finish(coordinator, _studies("a"))
    assert coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/B", "") is True
    assert window.left_layouts == 1, "nothing to leave the second time"


def test_live_measurements_come_from_the_persistence_store() -> None:
    coordinator, window = _coordinator()
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    _finish(coordinator, _studies("a"))
    tab = coordinator.tabs.active

    window._store["a.study"] = SimpleNamespace(has_measurements=False)
    assert coordinator.has_live_measurements(tab) is False
    window._store["a.study"] = SimpleNamespace(has_measurements=True)
    assert coordinator.has_live_measurements(tab) is True


def test_manager_can_be_injected() -> None:
    manager = TabSessionManager(max_tabs=2)
    coordinator = TabCoordinator(FakeWindow(), manager=manager)

    coordinator.open_empty_tab()

    assert coordinator.tabs is manager
    assert len(manager) == 1


def test_patient_surname_in_tab_tracks_frame_privacy_toggle() -> None:
    from dataclasses import replace

    coordinator, window = _coordinator()
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    studies = _studies("a")
    series = studies[0].series[0]
    studies = [
        replace(
            studies[0],
            series=(
                replace(series, description="", instances=(replace(series.instances[0], patient_surname="Иванов"),)),
            ),
        )
    ]
    _finish(coordinator, studies)
    tab = coordinator.tabs.active
    assert "Иванов" not in coordinator.caption(tab)
    window._user_preferences.anonymize_frames = False
    coordinator.refresh_strip()
    assert "Иванов" in coordinator.caption(tab)
    assert "Без описания" not in coordinator.caption(tab)
    assert "Иванов" in window._tab_strip.rendered[-1][0][0][1]
    window._user_preferences.anonymize_frames = True
    coordinator.refresh_strip()
    assert "Иванов" not in coordinator.caption(tab)
    assert "Иванов" not in window._tab_strip.rendered[-1][0][0][1]


def test_mixed_patient_tab_never_displays_a_surname() -> None:
    from dataclasses import replace

    coordinator, window = _coordinator()
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    study = _studies("a")[0]
    series = study.series[0]
    series = replace(
        series,
        description="",
        instances=(
            replace(series.instances[0], patient_surname="Иванов"),
            replace(series.instances[0], sop_instance_uid="other", patient_surname="Петров"),
        ),
    )
    _finish(coordinator, [replace(study, series=(series,))])
    window._user_preferences.anonymize_frames = False
    assert "Иванов" not in coordinator.caption(coordinator.tabs.active)
    assert "Петров" not in coordinator.caption(coordinator.tabs.active)


def test_background_signals_connect_directly_and_do_not_retain_the_coordinator() -> None:
    import gc
    import weakref

    from PySide6.QtCore import Signal

    class Sender(QObject):
        finished = Signal(object)
        failed = Signal(str)

    sender = Sender()
    coordinator, _ = _coordinator()
    coordinator.acquire_for_load(TAB_ORIGIN_FOLDER, "/data/A", "")
    tab_id = coordinator.tabs.active_tab_id
    sender.finished.connect(coordinator.finish_background_load)
    sender.failed.connect(coordinator.fail_background_load)
    studies = _studies("background")
    sender.finished.emit(tuple(studies))
    assert coordinator.tabs.get(tab_id).studies == studies
    assert isinstance(coordinator.tabs.get(tab_id).studies, list)
    coordinator.loading_tab_id = tab_id
    coordinator.restoring_parked_tab = True
    sender.failed.emit("a static failure code")
    assert coordinator.loading_tab_id is None
    assert coordinator.restoring_parked_tab is False
    reference = weakref.ref(coordinator)
    del coordinator
    gc.collect()
    assert reference() is None, "a long-lived controller signal must not retain a closed window's coordinator"
