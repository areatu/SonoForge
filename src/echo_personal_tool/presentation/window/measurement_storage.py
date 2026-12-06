"""Persistence status, cached saved-record listings and unsaved prompts."""

from __future__ import annotations

from typing import Any, cast

from PySide6.QtWidgets import QMessageBox as MessageBox

from echo_personal_tool.application.localization import tr


def on_persistence_status(self: Any, code: str) -> None:
    states = {"ready", "dirty", "loading", "saving", "saved", "restored", "partial", "disabled", "saved_drafts"}
    if code in states:
        text = tr("persistence." + code)
    else:
        # Keep the status bar readable in Russian: translate well-known codes,
        # fall back to the raw code for anything unmapped.
        code_key = "persistence.code." + code
        code_text = tr(code_key)
        text = tr("persistence.error", code=code if code_text == code_key else code_text)
    if hasattr(self, "_persistence_label"):
        self._persistence_label.setText(text)
        self._persistence_label.setToolTip(tr("persistence.privacy"))
    # A failed write only reports itself; it never locks the viewer, the
    # gallery or the tools — the save/don't-save prompt owns the decision
    # when the user leaves the study (office-style flow).
    if code not in {"dirty", "saving", "saved"}:
        for widget in (self._viewer, self._gallery, self._tool_panel):
            widget.setEnabled(code != "loading")
    if code in {"saved", "saved_drafts", "restored", "partial", "disabled"}:
        # The stored records changed: the next render reads them again.
        self._invalidate_saved_records()
        if getattr(self, "_start_page", None) is not None and self._start_page.isVisible():
            self._refresh_start_page_recents()
    if code not in states:
        self._show_status(text)


def request_saved_records(self: Any, *, force: bool = False) -> object | None:
    """Return the cached stored-record listing and refresh it once per change.

    The window never walks the measurements directory on the GUI thread and
    never treats "could not read" as "nothing stored": the summaries come
    from the persistence worker through
    :meth:`MeasurementPersistence.list_saved_records` (QH-1a, S-07). The
    returned listing is the last known state — ``None`` while the first read
    is still in flight — and the start page is re-rendered when it lands.
    """
    enabled = bool(getattr(self._user_preferences, "measurement_persistence_enabled", False))
    persistence = getattr(self._controller, "measurement_persistence", None)
    if not enabled or persistence is None:
        # Presenter/off-policy must not list records at all (S-10).
        self._saved_records_listing = None
        self._saved_records_pending = False
        return None
    listing = getattr(self, "_saved_records_listing", None)
    pending = bool(getattr(self, "_saved_records_pending", False))
    stale = force or listing is None or getattr(listing, "failed", False)
    if stale and not pending:
        self._saved_records_pending = True
        persistence.list_saved_records(self._on_saved_records_listed)
    return listing


def settle_unsaved_measurements(self: Any, *, QMessageBox: type[MessageBox]) -> bool:
    """Office-style prompt when leaving a study with unsaved measurements.

    Returns True when the caller may proceed: the pending measurements
    were saved, or the user chose «Don't save».  Cancel (or a failed
    save) returns False and the current study stays put.  Replaces the
    old hard block that trapped the user when a write kept failing.
    """
    persistence = self._controller.measurement_persistence
    if persistence.flush():
        return True
    box = QMessageBox(self)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(tr("persistence.unsaved_title"))
    box.setText(tr("persistence.unsaved_text"))
    save_button = box.addButton(tr("button.save"), QMessageBox.ButtonRole.AcceptRole)
    discard_button = box.addButton(tr("button.discard"), QMessageBox.ButtonRole.DestructiveRole)
    box.addButton(tr("button.cancel"), QMessageBox.ButtonRole.RejectRole)
    box.exec()
    clicked = box.clickedButton()
    if clicked is save_button:
        if persistence.flush():
            return True
        self._show_status(tr("persistence.unsaved_save_failed"))
        return False
    if clicked is discard_button:
        return cast("bool", persistence.discard_unsaved())
    return False
