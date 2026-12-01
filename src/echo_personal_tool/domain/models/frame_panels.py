"""Ultrasound frame panel layout (B-mode, M-mode, Doppler) for composite images."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from echo_personal_tool.domain.models.doppler_roi import DopplerSpectrogramRoi
from echo_personal_tool.domain.services.ultrasound_region_physics import (
    PHYSICAL_UNIT_CM,
    PHYSICAL_UNIT_CM_PER_SEC,
    PHYSICAL_UNIT_MM,
    PHYSICAL_UNIT_SEC,
    horizontal_ms_per_pixel,
    vertical_mm_per_pixel,
)

#: Known vendor mis-tag: velocity increment stored with units code 7 (also cm/s).
_VELOCITY_UNIT_MISTAG = 7


class PanelKind(str, Enum):
    B_MODE = "b_mode"
    M_MODE = "m_mode"
    DOPPLER = "doppler"


@dataclass(frozen=True)
class UltrasoundPanel:
    """One rectangular panel inside a composite ultrasound frame."""

    kind: PanelKind
    bounds: DopplerSpectrogramRoi
    physical_delta_x: float | None = None
    physical_delta_y: float | None = None
    physical_units_x: int | None = None
    physical_units_y: int | None = None

    @property
    def horizontal_ms_per_pixel(self) -> float | None:
        if self.physical_delta_x is None or self.physical_units_x is None:
            return None
        return horizontal_ms_per_pixel(abs(self.physical_delta_x), self.physical_units_x)

    @property
    def horizontal_mm_per_pixel(self) -> float | None:
        """B-mode horizontal scale (mm/px); None on time/velocity axes."""
        if self.physical_delta_x is None or self.physical_units_x is None:
            return None
        dicom_cm_bmode = (
            self.kind == PanelKind.B_MODE
            and self.physical_units_x == PHYSICAL_UNIT_SEC
            and self.physical_units_y == PHYSICAL_UNIT_SEC
        )
        if self.physical_units_x not in (PHYSICAL_UNIT_CM, PHYSICAL_UNIT_MM) and not dicom_cm_bmode:
            return None
        return vertical_mm_per_pixel(abs(self.physical_delta_x), self.physical_units_x)

    @property
    def vertical_mm_per_pixel(self) -> float | None:
        if self.physical_delta_y is None or self.physical_units_y is None:
            return None
        return vertical_mm_per_pixel(abs(self.physical_delta_y), self.physical_units_y)

    @property
    def vertical_cm_s_per_pixel(self) -> float | None:
        """Spectral Doppler velocity scale (cm/s per px); None on spatial axes."""
        if self.physical_delta_y is None or self.physical_units_y is None:
            return None
        if self.physical_units_y not in (PHYSICAL_UNIT_CM_PER_SEC, _VELOCITY_UNIT_MISTAG):
            return None
        return abs(self.physical_delta_y)

    def contains(self, x: float, y: float) -> bool:
        return self.bounds.contains(x, y)


@dataclass(frozen=True)
class FramePanelLayout:
    panels: tuple[UltrasoundPanel, ...]

    def panel_at(self, x: float, y: float) -> UltrasoundPanel | None:
        for panel in self.panels:
            if panel.contains(x, y):
                return panel
        return None

    def first_of_kind(self, kind: PanelKind) -> UltrasoundPanel | None:
        for panel in self.panels:
            if panel.kind is kind:
                return panel
        return None

    @property
    def b_mode(self) -> UltrasoundPanel | None:
        return self.first_of_kind(PanelKind.B_MODE)

    @property
    def m_mode(self) -> UltrasoundPanel | None:
        return self.first_of_kind(PanelKind.M_MODE)

    @property
    def doppler(self) -> UltrasoundPanel | None:
        return self.first_of_kind(PanelKind.DOPPLER)

    def with_doppler_zone(self, bounds: DopplerSpectrogramRoi) -> FramePanelLayout:
        """A copy where *bounds* is the Doppler panel.

        A spectral zone the user calibrated beats the vendor tags: Samsung writes
        the B-mode region into many Doppler stills, and the tag must not turn the
        calibrated spectrum back into B-mode geometry.  The zone goes first, so
        :meth:`panel_at` prefers it over a B-mode panel that covers the frame.
        """
        zone = UltrasoundPanel(kind=PanelKind.DOPPLER, bounds=bounds)
        others = tuple(panel for panel in self.panels if panel.kind is not PanelKind.DOPPLER)
        return FramePanelLayout((zone, *others))

    def b_mode_panel_at(self, x: float, y: float) -> UltrasoundPanel | None:
        """B-mode panel under the point — ``None`` where a Doppler zone covers it.

        Composite frames keep a B-mode panel beside the spectrum, so the B-mode
        geometry is still used next to the Doppler zone, never inside it.
        """
        for panel in self.panels:
            if panel.kind is PanelKind.DOPPLER and panel.contains(x, y):
                return None
            if panel.kind is PanelKind.B_MODE and panel.contains(x, y):
                return panel
        return None


@dataclass(frozen=True)
class MmodeCalibrationState:
    """Per-instance M-mode strip calibration (vertical depth scale)."""

    roi: DopplerSpectrogramRoi
    vertical_mm_per_pixel: float | None = None
    horizontal_ms_per_pixel: float | None = None
    from_dicom_tags: bool = False
    depth_from_dicom_tags: bool = False
    time_from_dicom_tags: bool = False

    def is_complete(self) -> bool:
        return self.has_depth_scale() and self.has_time_scale()

    def is_partial(self) -> bool:
        return self.has_depth_scale() != self.has_time_scale()

    def has_depth_scale(self) -> bool:
        return self.vertical_mm_per_pixel is not None and self.vertical_mm_per_pixel > 0.0

    def has_time_scale(self) -> bool:
        return self.horizontal_ms_per_pixel is not None and self.horizontal_ms_per_pixel > 0.0

    def has_depth_from_dicom(self) -> bool:
        return self.depth_from_dicom_tags and self.has_depth_scale()

    def has_time_from_dicom(self) -> bool:
        return self.time_from_dicom_tags and self.has_time_scale()

    def is_dicom_trusted(self) -> bool:
        return self.from_dicom_tags and self.is_complete()
