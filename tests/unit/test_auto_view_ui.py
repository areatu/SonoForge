"""Manual view choice → Auto-view: coordinator, override dialog, desk tab."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import pytest

from echo_personal_tool.application import auto_view_sink
from echo_personal_tool.application.confirmed_material import ConfirmedMaterial
from echo_personal_tool.application.frame_cache import FrameCache
from echo_personal_tool.application.view_recognition_coordinator import ViewRecognitionCoordinator
from echo_personal_tool.domain.models.metadata import InstanceMetadata
from echo_personal_tool.domain.models.view_recognition import (
    RecognizedView,
    ViewDecision,
    ViewDecisionSource,
)
from echo_personal_tool.domain.services.view_recognition_workflow import ViewRecognitionWorkflow, ViewSuggestion
from echo_personal_tool.infrastructure.view_recognition_dataset import load_manifest
from echo_personal_tool.presentation.ml_auto_view_tab import AutoViewTab, summary_text
from echo_personal_tool.presentation.view_override_dialog import ViewOverrideDialog

pytestmark = pytest.mark.gui


class _Recognizer:
    def recognize(self, frames: Sequence[np.ndarray]) -> RecognizedView:
        return RecognizedView("A4C", 0.9)


class _Store:
    def __init__(self) -> None:
        self.saved: dict[tuple[str, str], ViewDecision] = {}

    def load(self, study_uid: str, series_uid: str) -> ViewDecision | None:
        return self.saved.get((study_uid, series_uid))

    def save(self, decision: ViewDecision) -> None:
        self.saved[(decision.study_uid, decision.series_uid)] = decision


def _instance(tmp_path: Path, sop: str = "1.2.3.4") -> InstanceMetadata:
    return InstanceMetadata(
        sop_instance_uid=sop,
        series_uid="1.2.3",
        modality="US",
        number_of_frames=8,
        pixel_spacing=None,
        frame_time_ms=20.0,
        series_description="",
        path=tmp_path / f"{sop}.dcm",
    )


@pytest.fixture
def coordinator(qapp, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(auto_view_sink.AUTO_VIEW_ENV, str(tmp_path / "av"))
    store = _Store()
    current = {"instance": _instance(tmp_path)}
    result = ViewRecognitionCoordinator(
        ViewRecognitionWorkflow(_Recognizer(), store),
        object(),  # type: ignore[arg-type]  # pool unused by these paths
        lambda instance: "study-1",
        lambda: current["instance"],
        FrameCache(max_cache_bytes=1024 * 1024),
        lambda: None,
    )
    return result, store, current


def test_record_auto_view_writes_the_loaded_clip(coordinator, tmp_path: Path) -> None:
    coord, _, _ = coordinator
    assert coord.auto_view_available()
    assert coord.record_auto_view("PLAX")
    sample = load_manifest(tmp_path / "av" / "manifest.json").samples[0]
    assert (sample.sample_id, sample.view) == ("1.2.3.4", "PLAX")
    assert coord.record_auto_view("UNKNOWN")
    assert load_manifest(tmp_path / "av" / "manifest.json").samples == ()


def test_auto_view_unavailable_without_folder(coordinator, monkeypatch: pytest.MonkeyPatch) -> None:
    coord, _, _ = coordinator
    monkeypatch.setattr(auto_view_sink, "auto_view_directory", lambda: None)
    assert not coord.auto_view_available()


def test_confirm_material_view_on_screen_updates_badge(coordinator, tmp_path: Path) -> None:
    coord, store, _ = coordinator
    emitted: list[object] = []
    coord.decision_changed.connect(emitted.append)
    material = ConfirmedMaterial("study-1", "1.2.3", "1.2.3.4", tmp_path / "x.dcm", "dicom", 0, "A2C", False)
    coord.confirm_material_view(material)
    assert store.saved[("study-1", "1.2.3.4")].source is ViewDecisionSource.MANUAL
    assert len(emitted) == 1


def test_confirm_material_view_off_screen_is_stored_without_signal(coordinator, tmp_path: Path) -> None:
    coord, store, current = coordinator
    current["instance"] = _instance(tmp_path, sop="9.9")
    emitted: list[object] = []
    coord.decision_changed.connect(emitted.append)
    material = ConfirmedMaterial("study-1", "1.2.3", "1.2.3.4", tmp_path / "x.dcm", "dicom", 0, "A2C", False)
    coord.confirm_material_view(material)
    assert store.saved[("study-1", "1.2.3.4")].view == "A2C"
    assert emitted == []


def _suggestion() -> ViewSuggestion:
    return ViewSuggestion("A4C", 0.9, "apical", None, ViewDecisionSource.AUTO)


def test_override_dialog_auto_view_checkbox_states(qtbot) -> None:
    dialog = ViewOverrideDialog(_suggestion(), auto_view_available=True, auto_view_checked=True)
    qtbot.addWidget(dialog)
    assert dialog.add_to_auto_view()
    disabled = ViewOverrideDialog(_suggestion(), auto_view_available=False, auto_view_checked=True)
    qtbot.addWidget(disabled)
    assert not disabled.add_to_auto_view()


def test_auto_view_tab_shows_inventory_and_summary(qtbot, tmp_path: Path) -> None:
    av = tmp_path / "av"
    auto_view_sink.record(ConfirmedMaterial("s1", "1.2", "1.1", tmp_path / "a.dcm", "dicom", 0, "A4C", True), av)
    auto_view_sink.set_roots(av, {"echo": tmp_path})
    messages: list[str] = []
    jobs: list[object] = []
    tab = AutoViewTab(lambda: av, jobs.append, messages.append)
    qtbot.addWidget(tab)
    inventory = auto_view_sink.inventory(av)
    inventory["message"] = "done"
    tab.show_inventory(inventory)
    assert tab.table.rowCount() == 1 and tab.table.item(0, 1).text() == "A4C"
    assert tab.current_roots() == {"echo": tmp_path}
    assert messages == ["done"]
    assert "A4C: 1" in summary_text(inventory)
    tab.refresh()
    assert len(jobs) == 1
