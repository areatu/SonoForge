"""Handbook window lifecycle and patient-specific reference values."""

from __future__ import annotations

import logging
from typing import Any

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.application.localization import tr

logger = logging.getLogger(__name__)


def _normalize_patient_sex(raw: object) -> str:
    """«female» / «male» / \"\" out of the free-text sex of the header.

    An unknown wording stays empty: the norm without a sex must say that it is
    the male one (UI-5 PR-1) and never guess the patient.
    """
    text = str(raw or "").strip().lower()
    if text.startswith(("f", "ж")):
        return "female"
    if text.startswith(("m", "м")):
        return "male"
    return ""


def _age_of(raw: object) -> int | None:
    """Age of the report header as an int (it is a free-text field there)."""
    if isinstance(raw, int):
        return raw
    digits = "".join(ch for ch in str(raw or "") if ch.isdigit())
    return int(digits) if digits else None


def open_reference_dialog(self: Any, param_id: str | None = None, *, open_document: bool = False) -> None:
    """«Справочник»: the S1 window (UI-5 PR-2), or the document viewer.

    ``open_document`` is reserved for adding a user-selected document from
    the start page or the S1 «Sources» action; that viewer still lives in
    :mod:`presentation.ase_reference_dialog`. The bundled User Guide uses
    :meth:`_open_user_guide` and never opens a file picker. Everything that
    asks for a *parameter* — the results overlay, the card S2, the command
    palette — opens the handbook window on that row instead.
    """
    # Lazy import: the reference dialog pulls in QtWebEngine/PyMuPDF,
    # which are excluded from the Presenter (lite) build.
    if not self._profile_capabilities.reference_ui:
        self._show_status(tr("app.reference_unavailable"))
        return
    if open_document:
        try:
            from echo_personal_tool.presentation.ase_reference_dialog import (
                show_ase_reference_dialog,
            )
        except ImportError:
            self._show_status(tr("app.reference_unavailable"))
            return
        show_ase_reference_dialog(self, param_id=param_id, open_document=True)
        return
    open_reference_window(self, param_id)


def open_reference_window(self: Any, param_id: str | None = None) -> None:
    """Open (or raise) the handbook window on ``param_id`` (spec §4.7).

    The window is bound to the open study: the sex and the age of the
    patient choose the norm column, and the values of the study projection
    fill the «Пациента» column.  Nothing is recomputed here — the window
    reads the same projection and the same card model as the report.
    """
    if not self._profile_capabilities.reference_ui:
        self._show_status(tr("app.reference_unavailable"))
        return
    try:
        from echo_personal_tool.presentation.reference_window import show_reference_window
    except ImportError:
        self._show_status(tr("app.reference_unavailable"))
        return
    sex, age, values = reference_patient_binding(self)
    window = show_reference_window(self, param_id=param_id, sex=sex, age=age, values=values)
    if window is not self._reference_window:
        # Connect once per window: the cached window outlives every opening.
        self._reference_window = window
        window.constructor_requested.connect(self._open_reference_constructor)
        window.sources_requested.connect(lambda: self._open_reference_dialog(open_document=True))


def reference_patient_binding(self: Any) -> tuple[str, int | None, dict[str, float]]:
    """Sex, age and the values of the study for the handbook window."""
    from echo_personal_tool.domain.models.measurements import MeasurementSnapshot
    from echo_personal_tool.domain.services.reference_topics import reference_values
    from echo_personal_tool.domain.services.study_projection import build_study_projection

    snapshot = None
    patient = None
    try:
        snapshot = self._controller.compute_study_snapshot()
        # One aggregate for both answers: the report header and the values.
        patient = self.report_coordinator.patient_info(snapshot)
    except Exception as exc:  # an unreadable header must not block the handbook  # noqa: BLE001
        log_boundary_failure(logger, "patient.demographics", exc, code="io", level=logging.WARNING)
    sex = ""
    age: int | None = None
    if patient is not None:
        sex = _normalize_patient_sex(patient.sex)
        age = _age_of(patient.age)
    if snapshot is not None:
        projection = build_study_projection(snapshot or MeasurementSnapshot())
    else:  # the snapshot failed above — still open the handbook, just without values
        projection = build_study_projection(MeasurementSnapshot())
    values = reference_values({key: value.value for key, value in projection.values.items() if value.value is not None})
    return sex, age, values
