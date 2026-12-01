"""View-recognition UI glue for the system bar (issue 639, step 4).

``ViewRecognitionUi`` owns the badge, the override dialog and the
controller/coordinator connections, so ``MainWindow`` stays thin. It binds
to the coordinator's signals directly; the recognition trigger itself is
wired once from the entrypoint.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject
from PySide6.QtWidgets import QDialog, QWidget

from echo_personal_tool.application.view_recognition_coordinator import (
    ViewRecognitionCoordinator,
)
from echo_personal_tool.domain.models.view_recognition import (
    UNKNOWN_VIEW,
    ViewDecision,
    ViewDecisionSource,
    view_category,
)
from echo_personal_tool.domain.services.view_recognition_workflow import (
    ViewSuggestion,
)
from echo_personal_tool.presentation.view_badge_widget import ViewBadgeWidget
from echo_personal_tool.presentation.view_override_dialog import ViewOverrideDialog


class ViewRecognitionUi(QObject):
    """Badge + override dialog for the loaded clip's view suggestion."""

    def __init__(
        self,
        coordinator: ViewRecognitionCoordinator,
        host: QWidget,
        show_status: Callable[[str], None],
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._coordinator = coordinator
        self._show_status = show_status
        self._badge = ViewBadgeWidget(host)
        self._badge.override_requested.connect(self._open_override)
        host.add_view_badge(self._badge)  # type: ignore[attr-defined]  # host contract
        coordinator.suggestion_ready.connect(self._on_suggestion)
        coordinator.decision_changed.connect(self._on_decision_changed)
        coordinator.recognition_started.connect(self._on_recognition_started)
        coordinator.recognition_failed.connect(self._on_recognition_failed)
        coordinator.recognition_reset.connect(self._on_recognition_reset)

    def _on_recognition_started(self) -> None:
        self._badge.set_pending()

    def _on_recognition_failed(self) -> None:
        self._badge.reset()

    def _on_recognition_reset(self) -> None:
        self._badge.reset()

    def _on_suggestion(self, suggestion: object) -> None:
        """Show the recognition badge; the user decides whether to override."""
        if not isinstance(suggestion, ViewSuggestion):
            return
        self._badge.set_suggestion(suggestion)
        if suggestion.profile_id:
            self._show_status(
                self._tr("view_recognition.detected_profile", view=suggestion.view, profile=suggestion.profile_id)
            )

    def _on_decision_changed(self, decision: object) -> None:
        if not isinstance(decision, ViewDecision):
            return
        self._badge.set_suggestion(
            ViewSuggestion(
                view=decision.view,
                confidence=decision.confidence,
                category=view_category(decision.view),
                profile_id=decision.profile_id,
                source=decision.source,
            )
        )

    def _open_override(self, suggestion: object = None) -> None:  # noqa: ANN001
        """Open the override dialog for the current suggestion."""
        if not isinstance(suggestion, ViewSuggestion):
            suggestion = ViewSuggestion(
                view=UNKNOWN_VIEW,
                confidence=0.0,
                category="unknown",
                profile_id=None,
                source=ViewDecisionSource.AUTO,
            )
        from echo_personal_tool.application.user_preferences import (
            auto_view_from_manual,
            set_auto_view_from_manual,
        )

        available = self._coordinator.auto_view_available()
        dialog = ViewOverrideDialog(
            suggestion,
            self._badge,
            auto_view_available=available,
            auto_view_checked=auto_view_from_manual(),
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if available:
            set_auto_view_from_manual(dialog.auto_view_checked())
        chosen = dialog.chosen_view()
        if not chosen:
            return
        self._coordinator.choose_view(chosen)
        if dialog.add_to_auto_view():
            saved = self._coordinator.record_auto_view(chosen)
            if not saved:
                self._show_status(self._tr("view_recognition.auto_view_failed", view=chosen))
            elif chosen == UNKNOWN_VIEW:
                self._show_status(self._tr("view_recognition.auto_view_removed"))
            else:
                self._show_status(self._tr("ml.auto_view_saved", view=chosen))

    @staticmethod
    def _tr(key: str, **kwargs: object) -> str:
        from echo_personal_tool.application.localization import tr

        return tr(key, **kwargs)
