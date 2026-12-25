"""QH-3 bridge removal: the results overlay pin state is read from its owner.

Before this slice ``ViewerWidget.is_results_overlay_pinned`` forwarded to the
controller, and the controller read the label's private ``_pinned``. The
characterisation below pins the behaviour that must survive the migration:

* the controller reports exactly what the label's public ``pinned`` seam says,
  and a plain QLabel (no pin state) is never pinned;
* the viewer exposes its owner and no longer forwards the pin query;
* the main window stores a study-level overlay position only while pinned.

``TestResultsOverlayPositionOwner`` below is slice 3 of the same issue: before
it, ``ViewerWidget`` kept a second copy of the position/cleared/suppressed
state (``_results_overlay_custom_position``, ``_results_overlay_cleared``,
``_results_overlay_position_just_restored``, ``_results_overlay_suppressed``)
*and* a second implementation of the label geometry math, next to the ones
already living on ``ResultsOverlayController`` since the QH-3 pilot slice —
the controller was constructed but only ever used for ``apply_style``. The
"erase, not just hide" bugfix had only been applied to the widget's copy.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtWidgets import QLabel, QWidget

from echo_personal_tool.presentation.main_window import MainWindow
from echo_personal_tool.presentation.viewer.overlay_controller import ResultsOverlayController
from echo_personal_tool.presentation.viewer_widget import ResultsOverlayLabel, ViewerWidget


@pytest.mark.gui
class TestResultsOverlayPinOwner:
    def test_controller_reports_the_label_public_pin_state(self, qtbot) -> None:
        host = QWidget()
        qtbot.addWidget(host)
        label = ResultsOverlayLabel(host)
        controller = ResultsOverlayController(label, lambda: None)

        assert controller.is_pinned() is False
        label.pinned = True
        assert controller.is_pinned() is True
        label.pinned = False
        assert controller.is_pinned() is False

    def test_plain_label_without_pin_state_is_not_pinned(self, qtbot) -> None:
        host = QWidget()
        qtbot.addWidget(host)
        controller = ResultsOverlayController(QLabel(host), lambda: None)

        assert controller.is_pinned() is False

    def test_viewer_exposes_the_owner_and_no_forwarding_bridge(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)

        assert not hasattr(ViewerWidget, "is_results_overlay_pinned")
        owner = w.results_overlay_controller
        assert isinstance(owner, ResultsOverlayController)
        assert owner.is_pinned() is False
        w.contract.results_overlay_label.pinned = True
        assert owner.is_pinned() is True

    def test_main_window_keeps_study_position_only_while_pinned(self) -> None:
        """Characterises MainWindow._on_results_overlay_position_changed without a window."""
        state = {"pinned": False}
        viewer = SimpleNamespace(results_overlay_controller=SimpleNamespace(is_pinned=lambda: state["pinned"]))
        controller = SimpleNamespace(
            state_manager=SimpleNamespace(snapshot=SimpleNamespace(instance=None)),
            resolve_study_uid=lambda instance: "study-1",
        )
        fake_window = SimpleNamespace(
            _viewer=viewer,
            _controller=controller,
            _last_overlay_position=None,
            _instance_overlay_positions={},
            _study_overlay_positions={},
        )

        MainWindow._on_results_overlay_position_changed(fake_window, 0.25, 0.5)
        assert fake_window._last_overlay_position == (0.25, 0.5)
        assert fake_window._study_overlay_positions == {}

        state["pinned"] = True
        MainWindow._on_results_overlay_position_changed(fake_window, 0.75, 0.125)
        assert fake_window._study_overlay_positions == {"study-1": (0.75, 0.125)}


# Every attribute that duplicated controller state before slice 3.
_DUPLICATED_STATE = (
    "_results_overlay_custom_position",
    "_results_overlay_cleared",
    "_results_overlay_position_just_restored",
    "_results_overlay_suppressed",
)


@pytest.mark.gui
class TestResultsOverlayPositionOwner:
    def test_the_viewer_holds_no_second_copy_of_the_overlay_state(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)

        for name in _DUPLICATED_STATE:
            assert not hasattr(w, name), f"{name} would be a second source of truth"

        owner = w.results_overlay_controller
        assert owner is w.results_overlay_controller, "the owner must be stable, not rebuilt per access"

    def test_custom_position_round_trips_through_the_owner(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)

        w.set_results_overlay_position(0.3, 0.7)

        assert w.results_overlay_controller.custom_position() is True
        assert w.results_overlay_custom_position() is True
        assert w.results_overlay_position() == (0.3, 0.7)
        assert w.results_overlay_controller.position() == (0.3, 0.7)

    def test_reset_to_default_clears_the_owners_flag(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)
        w.results_overlay_controller.mark_custom_position()

        w.reset_results_overlay_to_default()

        assert w.results_overlay_controller.custom_position() is False

    def test_clear_erases_the_label_not_only_hides_it(self, qtbot) -> None:
        """Regression for the fix the widget had and the controller forgot:

        a clear/reset must erase the stored text, or a later append resurrects
        the stale value instead of starting from a blank box (item 3 analysis,
        2026-11-06 plan).
        """
        w = ViewerWidget()
        qtbot.addWidget(w)
        w.set_results_overlay("<b>HR: 60</b>")

        w.contract.on_results_overlay_clear()

        assert w.contract.results_overlay_label.text() == ""
        assert w.contract.results_overlay_label.isHidden()

    def test_cleared_flag_blocks_new_text_until_an_explicit_reset(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)
        w.results_overlay_controller.mark_cleared()

        w.set_results_overlay("new value")
        assert w.results_overlay_text() == "", "cleared-until-next-non-empty is the owner's call"

        w.results_overlay_controller.reset_cleared()
        w.set_results_overlay("new value")
        assert w.results_overlay_text() == "new value"

    def test_suppressed_hides_and_blocks_new_text(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)
        w.set_results_overlay("before")

        w.set_results_overlay_suppressed(True)
        assert w.contract.results_overlay_label.isHidden()
        assert w.results_overlay_suppressed() is True

        w.set_results_overlay("during suppression")
        assert w.contract.results_overlay_label.isHidden()

        w.set_results_overlay_suppressed(False)
        w.set_results_overlay("after")
        assert w.results_overlay_text() == "after"

    def test_main_window_reset_hook_reaches_the_owner_without_a_private_write(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)
        w.results_overlay_controller.mark_cleared()

        w.reset_results_overlay_cleared()

        assert w.results_overlay_controller.is_cleared() is False


@pytest.mark.gui
class TestResultsOverlayHideOwner:
    """«Скрыть» — hide the box, keep every measurement (2026-12-25, item 4)."""

    def test_hide_takes_the_box_off_the_image_and_keeps_the_text(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)
        w.set_results_overlay("<b>HR: 60</b>")

        w.contract.results_overlay_label.hide_requested.emit()

        assert w.contract.results_overlay_label.isHidden()
        assert w.results_overlay_text() == "<b>HR: 60</b>", "hiding is not erasing"
        assert w.results_overlay_controller.is_hidden() is True

    def test_hide_does_not_clear_calipers_or_emit_a_measurement_change(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)
        emitted: list = []
        w.linear_measurements_changed.connect(lambda payload: emitted.append(payload))
        w.set_results_overlay("<b>LVEDD: 48 mm</b>")

        w.contract.results_overlay_label.hide_requested.emit()

        assert emitted == [], "«Скрыть» must not look like «Очистить»"
        assert w.results_overlay_controller.is_cleared() is False

    def test_a_hidden_box_stays_hidden_when_the_text_is_updated(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)
        w.set_results_overlay("before")

        w.results_overlay_controller.hide()
        w.set_results_overlay("after")

        assert w.contract.results_overlay_label.isHidden()
        assert w.results_overlay_text() == "after", "the results are kept up to date off screen"

    def test_reset_hidden_brings_the_box_back(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)
        w.set_results_overlay("values")

        w.results_overlay_controller.hide()
        w.results_overlay_controller.reset_hidden()
        w.set_results_overlay("values")

        assert w.contract.results_overlay_label.isHidden() is False
        assert w.results_overlay_controller.is_hidden() is False

    def test_the_clip_or_frame_change_lifts_the_hide(self, qtbot) -> None:
        """Hidden on this image, visible again on the next one (item 3 + 4)."""
        from pathlib import Path

        from echo_personal_tool.domain.models import InstanceMetadata
        from echo_personal_tool.domain.models.viewer_state import ViewerState

        w = ViewerWidget()
        qtbot.addWidget(w)
        instance = InstanceMetadata(
            sop_instance_uid="sop-1",
            series_uid="series-1",
            modality="US",
            number_of_frames=25,
            pixel_spacing=(0.8, 0.8),
            frame_time_ms=40.0,
            series_description="A4C",
            path=Path("/x.dcm"),
        )

        def state(frame: int) -> ViewerState:
            return ViewerState(
                instance=instance,
                current_frame_index=frame,
                total_frames=25,
                frame_time_ms=40.0,
                is_playing=False,
            )

        w.set_state(state(0))
        w.set_results_overlay("MR Vmax: 4.2 m/s")
        w.contract.results_overlay_label.hide_requested.emit()
        assert w.results_overlay_controller.is_hidden() is True

        w.set_state(state(0))  # the same image: the decision stands
        assert w.results_overlay_controller.is_hidden() is True

        w.set_state(state(1))  # another frame: the box comes back
        assert w.results_overlay_controller.is_hidden() is False

    def test_clear_still_erases_and_hiding_does_not(self, qtbot) -> None:
        w = ViewerWidget()
        qtbot.addWidget(w)
        w.set_results_overlay("values")
        w.results_overlay_controller.hide()
        assert w.results_overlay_text() == "values"

        w.contract.results_overlay_label.clear_requested.emit()
        assert w.results_overlay_text() == ""


@pytest.mark.gui
def test_the_results_box_menu_offers_hide_first(qtbot, monkeypatch) -> None:
    """«Скрыть» is the first action of the box's own context menu."""
    import PySide6.QtWidgets as QtWidgets
    from PySide6.QtCore import QPoint

    from echo_personal_tool.application.localization import set_language, tr

    w = ViewerWidget()
    qtbot.addWidget(w)
    w.set_results_overlay("values")
    label = w.contract.results_overlay_label

    class _FakeMenu:
        """Shiboken resolves ``QMenu.exec`` in C++, so the menu itself is faked."""

        captions: list[str] = []

        def __init__(self, *args) -> None:
            self.chosen = None

        def addAction(self, caption: str):
            type(self).captions.append(caption)
            return caption

        def exec(self, *args):
            return self.chosen

    monkeypatch.setattr(QtWidgets, "QMenu", _FakeMenu)
    label.contextMenuEvent(SimpleNamespace(globalPos=lambda: QPoint(0, 0), accept=lambda: None))

    assert _FakeMenu.captions[0] == tr("viewer.overlay_hide")
    assert tr("viewer.overlay_clear") in _FakeMenu.captions
    set_language("ru")
    try:
        assert tr("viewer.overlay_hide") == "Скрыть"
    finally:
        set_language("en")
