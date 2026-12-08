"""Export privacy choice is independent of the chosen frame range."""

from echo_personal_tool.presentation.frame_range_export_dialog import FrameRangeExportDialog


def test_anonymize_defaults_on_and_can_be_disabled(qtbot):
    dialog = FrameRangeExportDialog(total_frames=4)
    qtbot.addWidget(dialog)
    assert dialog.anonymize()
    assert dialog.frame_range() is None
    dialog._anonymize.setChecked(False)
    dialog._range_radio.setChecked(True)
    dialog._from_spin.setValue(2)
    assert not dialog.anonymize()
    assert dialog.frame_range() == (1, 3)
