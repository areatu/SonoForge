"""Focus-mode surface visibility and patient demographics."""

from __future__ import annotations

import logging
from typing import Any, cast

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.domain.models import InstanceMetadata, PatientDemographics

logger = logging.getLogger(__name__)


def apply_focus_surfaces(self: Any) -> None:
    """Side effects that do not need a rebuild: the strip, plates and overlay."""
    active = self._focus_layout_active
    if not active and self._focus_header is None and self._focus_layer is None:
        # The mode was never entered in this window: nothing to hide and
        # nothing to re-sync, so a plain load pays only for this check.
        return
    header = self._focus_header
    if header is not None:
        header.setVisible(active)
        if active:
            header.set_info(self._focus_header_info())
    if active:
        layer = self._ensure_focus_layer()
        layer.set_visible(True)
        layer.reload_text()
        layer.set_cine_state(**self._focus_cine_state())
        self._sync_focus_measurements()
    elif self._focus_layer is not None:
        self._focus_layer.set_visible(False)
    # The viewer keeps the built-in cine strip for the normal view; inside
    # focus the floating plate is the transport, so the strip steps aside.
    self._viewer.set_transport_visible(not active)
    # The card shows the same values as the on-image box; two copies of the
    # same numbers over one snapshot are noise, so the box steps aside too.
    self._viewer.set_results_overlay_suppressed(active)
    if not active:
        # Re-sync (not just un-suppress): a measurement made inside focus has
        # to appear on the image as soon as the box comes back.
        self._sync_results_overlay(self._controller.state_manager.snapshot)


def focus_demographics(self: Any, instance: InstanceMetadata) -> PatientDemographics | None:
    """Demographics of ``instance``, read from the header once per file.

    The report path re-opens the container on every call; the strip is
    refreshed on every played frame, so the result is cached per instance.
    A non-DICOM clip and an unreadable header both degrade to ``None`` and
    the strip simply leaves the field out.
    """
    key = instance.sop_instance_uid
    if key in self._focus_demographics_cache:
        return cast("PatientDemographics | None", self._focus_demographics_cache[key])
    demographics = None
    if instance.path is not None and instance.media_format == "dicom":
        try:
            from echo_personal_tool.application.dicom_io import (
                read_patient_demographics,
            )

            demographics = read_patient_demographics(instance.path)
        except Exception as exc:  # a broken header is not fatal  # noqa: BLE001
            log_boundary_failure(logger, "patient.demographics", exc, code="io", level=logging.WARNING)
            demographics = None
    if len(self._focus_demographics_cache) > 64:
        self._focus_demographics_cache.clear()
    self._focus_demographics_cache[key] = demographics
    return demographics
