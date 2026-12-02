"""Unit tests for the measurement autosave sync (seam 90).

``presentation.window.persistence_sync`` applies the autosave toggle
immediately: enabling adopts open studies' records, disabling settles
unsaved edits through a save/discard/cancel dialog and a blocked write
keeps autosave on and reverts the stored preference.  An unchanged
toggle is a no-op.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from echo_personal_tool.presentation.window import persistence_sync

pytestmark = pytest.mark.gui


def _recorder(log: list, name: str, result=None):
    def call(*args, **kwargs):
        log.append((name, args, kwargs))
        return result

    return call


class FakeBox:
    Icon = SimpleNamespace(Question="QUESTION")
    ButtonRole = SimpleNamespace(AcceptRole="ACCEPT", DestructiveRole="DESTRUCTIVE", RejectRole="REJECT")
    clicked = None
    click_index = None
    instances: list = []

    def __init__(self, parent) -> None:
        self.buttons: list = []
        FakeBox.instances.append(self)

    def setIcon(self, icon) -> None:
        self.icon = icon

    def setWindowTitle(self, title) -> None:
        self.title = title

    def setText(self, text) -> None:
        self.text = text

    def addButton(self, text, role):
        button = SimpleNamespace(text=text, role=role)
        self.buttons.append(button)
        return button

    def exec(self) -> None:
        if FakeBox.click_index is not None:
            FakeBox.clicked = self.buttons[FakeBox.click_index]

    def clickedButton(self):
        return FakeBox.clicked


class FakeWindow:
    def __init__(self, *, persistence_enabled=False, has_pending=False, discard_ok=False, flush_ok=False) -> None:
        self.log: list = []
        self._controller = SimpleNamespace(
            measurement_persistence=SimpleNamespace(
                enabled=persistence_enabled,
                has_pending_edits=has_pending,
                discard_pending=_recorder(self.log, "discard_pending", discard_ok),
                flush=_recorder(self.log, "flush", flush_ok),
            ),
            set_measurement_persistence_enabled=_recorder(self.log, "set_enabled"),
        )
        self._invalidate_saved_records = _recorder(self.log, "_invalidate_saved_records")
        self._revert_measurement_persistence_preference = _recorder(self.log, "_revert_preference")
        self._show_status = _recorder(self.log, "_show_status")


@pytest.fixture(autouse=True)
def _patch(monkeypatch):
    monkeypatch.setattr(persistence_sync, "tr", lambda key: f"TR[{key}]")
    monkeypatch.setattr(persistence_sync, "QMessageBox", FakeBox)
    return None


def test_an_unchanged_toggle_is_a_no_op(_patch) -> None:
    w = FakeWindow(persistence_enabled=True)
    effective = SimpleNamespace(measurement_persistence_enabled=True)
    persistence_sync.sync_measurement_persistence(w, "STORED", effective)
    assert w.log == []


def test_enabling_adopts_the_open_studies(_patch) -> None:
    w = FakeWindow(persistence_enabled=False)
    effective = SimpleNamespace(measurement_persistence_enabled=True)
    persistence_sync.sync_measurement_persistence(w, "STORED", effective)
    assert ("_invalidate_saved_records", (), {}) in w.log
    assert ("set_enabled", (True,), {}) in w.log
    assert ("discard_pending", (), {}) not in w.log


def test_disabling_a_clean_session_flips_the_switch(_patch) -> None:
    w = FakeWindow(persistence_enabled=True, has_pending=False)
    effective = SimpleNamespace(measurement_persistence_enabled=False)
    persistence_sync.sync_measurement_persistence(w, "STORED", effective)
    assert ("set_enabled", (False,), {}) in w.log
    assert ("discard_pending", (), {}) not in w.log


def test_a_dirty_session_asks_save_discard_or_cancel(_patch) -> None:
    w = FakeWindow(persistence_enabled=True, has_pending=True)
    effective = SimpleNamespace(measurement_persistence_enabled=False)
    FakeBox.click_index = 1  # discard
    try:
        persistence_sync.sync_measurement_persistence(w, "STORED", effective)
    finally:
        FakeBox.click_index = None
        FakeBox.clicked = None
    assert ("discard_pending", (), {}) in w.log
    assert ("set_enabled", (False,), {}) not in w.log


def test_discard_confirmed_keeps_autosave_off(_patch) -> None:
    w = FakeWindow(persistence_enabled=True, has_pending=True, discard_ok=True)
    effective = SimpleNamespace(measurement_persistence_enabled=False)
    FakeBox.click_index = 1  # discard
    try:
        persistence_sync.sync_measurement_persistence(w, "STORED", effective)
    finally:
        FakeBox.click_index = None
        FakeBox.clicked = None
    assert ("set_enabled", (False,), {}) not in w.log
    assert ("_revert_preference", (), {}) not in w.log


def test_save_confirmed_flips_the_switch_off(_patch) -> None:
    w = FakeWindow(persistence_enabled=True, has_pending=True, flush_ok=True)
    effective = SimpleNamespace(measurement_persistence_enabled=False)
    FakeBox.click_index = 0  # save
    try:
        persistence_sync.sync_measurement_persistence(w, "STORED", effective)
    finally:
        FakeBox.click_index = None
        FakeBox.clicked = None
    assert ("flush", (), {}) in w.log
    assert ("set_enabled", (False,), {}) in w.log
    assert ("_revert_preference", (), {}) not in w.log


def test_cancel_reverts_the_stored_preference(_patch) -> None:
    w = FakeWindow(persistence_enabled=True, has_pending=True)
    effective = SimpleNamespace(measurement_persistence_enabled=False)
    persistence_sync.sync_measurement_persistence(w, "STORED", effective)
    assert ("_revert_preference", ("STORED", effective), {}) in w.log
    assert ("_show_status", (), {}) not in w.log


def test_a_blocked_write_reports_and_reverts(_patch) -> None:
    w = FakeWindow(persistence_enabled=True, has_pending=True, discard_ok=False, flush_ok=False)
    effective = SimpleNamespace(measurement_persistence_enabled=False)
    FakeBox.click_index = 1  # discard (a write that will not confirm)
    try:
        persistence_sync.sync_measurement_persistence(w, "STORED", effective)
    finally:
        FakeBox.click_index = None
        FakeBox.clicked = None
    assert ("_show_status", ("TR[persistence.disable_blocked]",), {}) in w.log
    assert ("_revert_preference", ("STORED", effective), {}) in w.log


def test_the_dialog_reports_the_dirty_state(_patch) -> None:
    w = FakeWindow(persistence_enabled=True, has_pending=True)
    effective = SimpleNamespace(measurement_persistence_enabled=False)
    persistence_sync.sync_measurement_persistence(w, "STORED", effective)
    box = FakeBox.instances[-1]
    assert box.title == "TR[persistence.disable_title]"
    assert box.text == "TR[persistence.disable_dirty_text]"
    assert [b.text for b in box.buttons] == [
        "TR[persistence.disable_save]",
        "TR[persistence.disable_discard]",
        "TR[button.cancel]",
    ]
    assert [b.role for b in box.buttons] == [
        FakeBox.ButtonRole.AcceptRole,
        FakeBox.ButtonRole.DestructiveRole,
        FakeBox.ButtonRole.RejectRole,
    ]
    assert ("_revert_preference", ("STORED", effective), {}) in w.log
