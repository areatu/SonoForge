"""Syncing the measurement autosave preference (extracted from MainWindow).

Applying the autosave toggle immediately: enabling adopts the records
of already open studies (invalidating the saved-record caches first),
disabling settles unsaved edits through a save/discard/cancel dialog —
a blocked write keeps autosave on and reverts the stored preference so
the next launch agrees with it.
"""

from __future__ import annotations

from typing import Any

from PySide6.QtWidgets import QMessageBox

from echo_personal_tool.application.localization import tr
from echo_personal_tool.application.user_preferences import UserPreferences


def sync_measurement_persistence(w: Any, stored: UserPreferences, effective: UserPreferences) -> None:
    """Apply the autosave toggle immediately (no restart).

    Enabling starts saving in this session (records of already open studies
    are adopted first, with a RAM-vs-disk resolution when they have one).
    Disabling settles unsaved edits first: save / discard / cancel.
    ``stored`` is the object the dialog persisted; ``effective`` is the
    presenter-intercepted copy the window runs with.
    """
    persistence = w._controller.measurement_persistence
    enabled = effective.measurement_persistence_enabled
    if persistence.enabled == enabled:
        return
    w._invalidate_saved_records()
    if enabled:
        w._controller.set_measurement_persistence_enabled(True)
        return
    if not persistence.has_pending_edits:
        w._controller.set_measurement_persistence_enabled(False)
        return
    box = QMessageBox(w)
    box.setIcon(QMessageBox.Icon.Question)
    box.setWindowTitle(tr("persistence.disable_title"))
    box.setText(tr("persistence.disable_dirty_text"))
    save_button = box.addButton(tr("persistence.disable_save"), QMessageBox.ButtonRole.AcceptRole)
    discard_button = box.addButton(tr("persistence.disable_discard"), QMessageBox.ButtonRole.DestructiveRole)
    cancel_button = box.addButton(tr("button.cancel"), QMessageBox.ButtonRole.RejectRole)
    box.exec()
    clicked = box.clickedButton()
    if clicked is discard_button:
        if persistence.discard_pending():
            return
    elif clicked is save_button:
        if persistence.flush():
            w._controller.set_measurement_persistence_enabled(False)
            return
    # Cancel, or a write/discard that could not be confirmed: keep autosave
    # on and put the stored preference back so the next launch agrees with it.
    if clicked is not None and clicked is not cancel_button:
        w._show_status(tr("persistence.disable_blocked"))
    w._revert_measurement_persistence_preference(stored, effective)
