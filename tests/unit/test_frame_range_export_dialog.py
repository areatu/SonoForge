"""The export dialog's two file-level switches: anonymize and burn-in.

Burn-in is a *choice*, and the default must be off: a burned-in layer cannot be
taken back out of the file.  The switch is only offered when the caller has a
layer to draw, so a clip without measurements never promises one.
"""

from __future__ import annotations

import pytest

from echo_personal_tool.presentation.frame_range_export_dialog import (
    FrameExportChoice,
    FrameRangeExportDialog,
    parse_frame_export_answer,
)

pytestmark = pytest.mark.gui


def test_burn_in_is_off_by_default(qtbot) -> None:
    dialog = FrameRangeExportDialog(total_frames=10)
    qtbot.addWidget(dialog)
    assert dialog.burn_in() is False
    # ...while de-identification keeps its long-standing on-by-default choice.
    assert dialog.anonymize() is True


def test_the_burn_in_switch_can_be_offered_alone_without_a_layer(qtbot) -> None:
    dialog = FrameRangeExportDialog(total_frames=10, offer_burn_in=False)
    qtbot.addWidget(dialog)
    assert dialog._burn_in is None
    assert dialog.burn_in() is False


def test_burning_in_is_reported_when_chosen(qtbot) -> None:
    dialog = FrameRangeExportDialog(total_frames=10)
    qtbot.addWidget(dialog)
    dialog._burn_in.setChecked(True)
    assert dialog.burn_in() is True


def test_the_choice_carries_the_range_the_privacy_and_the_burn_in() -> None:
    choice = FrameExportChoice((3, 8), anonymize=False, burn_in=True)
    assert (choice.frame_range, choice.anonymize, choice.burn_in) == ((3, 8), False, True)


# ── the shared answer parser ──────────────────────────────────────


def test_a_declined_dialog_stops_the_export() -> None:
    assert parse_frame_export_answer(False) is None


def test_a_choice_comes_back_unchanged() -> None:
    choice = FrameExportChoice((1, 2), True, True)
    assert parse_frame_export_answer(choice) is choice


def test_the_legacy_two_tuple_still_reads_and_never_burns() -> None:
    choice = parse_frame_export_answer(((0, 4), False))
    assert choice is not None
    assert (choice.frame_range, choice.anonymize, choice.burn_in) == ((0, 4), False, False)


def test_the_three_tuple_reads_the_burn_in_flag() -> None:
    choice = parse_frame_export_answer(((0, 4), True, True))
    assert choice is not None
    assert choice.burn_in is True


def test_a_bare_range_keeps_its_defaults() -> None:
    choice = parse_frame_export_answer((0, 4))
    assert choice is not None
    assert (choice.frame_range, choice.anonymize, choice.burn_in) == ((0, 4), True, False)


def test_the_whole_file_answer_reads_as_no_range() -> None:
    choice = parse_frame_export_answer(None)
    assert choice is not None
    assert choice.frame_range is None
    assert choice.anonymize is True
