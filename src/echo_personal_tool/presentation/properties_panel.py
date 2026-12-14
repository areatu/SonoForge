"""Properties panel for selected element (measurement, contour, instance)."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QLabel,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.measurement_catalog import format_measurement
from echo_personal_tool.domain.models.calibration import CalibrationContext
from echo_personal_tool.domain.models.properties_snapshot import (
    PropertiesSnapshot,
    RegionSummary,
)
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.presentation.calibration_status import (
    assumption_text,
    confidence_text,
    details,
    reason_text,
    scale_line,
    scope_text,
    source_name,
    source_text,
    tone,
)
from echo_personal_tool.presentation.dark_theme import get_theme_tokens
from echo_personal_tool.presentation.display_formats import (
    format_bmi,
    format_fps,
    format_frame_time_ms,
    format_frequency_mhz,
    format_mm_per_px,
    format_ms_per_px,
    format_patient_height_cm,
    format_patient_weight_kg,
    format_pixel_extent,
    format_pixel_spacing_mm,
    format_region_delta,
)


class PropertiesPanel(QWidget):
    """Context-sensitive panel showing properties of the selected element."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self._content = QWidget()
        self._form = QFormLayout(self._content)
        self._form.setSpacing(4)
        self._form.setContentsMargins(0, 0, 0, 0)
        scroll.setWidget(self._content)
        layout.addWidget(scroll)

        # Instance group
        self._instance_group = QGroupBox(tr("properties.group.instance"))
        self._instance_form = QFormLayout(self._instance_group)
        self._instance_form.setSpacing(2)
        self._form.addRow(self._instance_group)

        # Timing group
        self._timing_group = QGroupBox(tr("properties.group.timing"))
        self._timing_form = QFormLayout(self._timing_group)
        self._timing_form.setSpacing(2)
        self._form.addRow(self._timing_group)

        # Spatial group
        self._spatial_group = QGroupBox(tr("properties.group.spatial"))
        self._spatial_form = QFormLayout(self._spatial_group)
        self._spatial_form.setSpacing(2)
        self._form.addRow(self._spatial_group)

        # Ultrasound regions group
        self._regions_group = QGroupBox(tr("properties.group.regions"))
        self._regions_form = QFormLayout(self._regions_group)
        self._regions_form.setSpacing(2)
        self._form.addRow(self._regions_group)

        # Calibration status group
        self._calibration_group = QGroupBox(tr("properties.group.calibration"))
        self._calibration_form = QFormLayout(self._calibration_group)
        self._calibration_form.setSpacing(2)
        self._form.addRow(self._calibration_group)

        # Patient group
        self._patient_group = QGroupBox(tr("properties.group.patient"))
        self._patient_form = QFormLayout(self._patient_group)
        self._patient_form.setSpacing(2)
        self._form.addRow(self._patient_group)

        # Measurement group
        self._measurement_group = QGroupBox(tr("properties.group.measurement"))
        self._measurement_form = QFormLayout(self._measurement_group)
        self._measurement_form.setSpacing(2)
        self._form.addRow(self._measurement_group)

        # Contour group
        self._contour_group = QGroupBox(tr("properties.group.contour"))
        self._contour_form = QFormLayout(self._contour_group)
        self._contour_form.setSpacing(2)
        self._form.addRow(self._contour_group)

        # Playback emits a state snapshot per frame.  Header/calibration and
        # measurement summaries rarely change between those frames; rebuilding
        # their QLabel forms at 30 Hz competes with cine rendering on the GUI
        # thread.  Keep the last immutable inputs and only touch widgets on a
        # real change.
        self._last_snapshot: PropertiesSnapshot | None = None
        self._last_calibration_key: tuple[object, ...] | None = None
        self._last_instance_key: tuple[object, ...] | None = None
        self._last_measurement_key: tuple[object, ...] | None = None
        self._last_contour_key: tuple[object, ...] | None = None

        # Hide all groups initially
        self._instance_group.hide()
        self._timing_group.hide()
        self._spatial_group.hide()
        self._regions_group.hide()
        self._calibration_group.hide()
        self._patient_group.hide()
        self._measurement_group.hide()
        self._contour_group.hide()

    def update_from_snapshot(
        self,
        snapshot: PropertiesSnapshot,
        *,
        state: ViewerState | None = None,
    ) -> None:
        """Update all groups from a snapshot and, when given, live viewer state.

        Calibration can change without any DICOM header field changing (manual
        override, frame switch, region ambiguity), so the deduplication key
        includes the resolved context and its reason (issue 555, 6.2).
        """
        calibration = state.effective_calibration if state is not None else snapshot.calibration
        reason = state.calibration_reason if state is not None else snapshot.calibration_reason
        contexts = (
            tuple(state.instance.calibrations)
            if state is not None and state.instance is not None
            else tuple(snapshot.calibrations)
        )
        key = (snapshot, calibration, reason, contexts)
        if key == self._last_calibration_key:
            return
        self._last_calibration_key = key
        self._last_snapshot = snapshot
        self._last_instance_key = None
        self._clear_form(self._instance_form)
        self._clear_form(self._timing_form)
        self._clear_form(self._spatial_form)
        self._clear_form(self._regions_form)
        self._clear_form(self._calibration_form)
        self._clear_form(self._patient_form)

        self._render_instance_rows(snapshot)
        self._render_timing_rows(snapshot)
        self._render_spatial_rows(snapshot)
        self._render_region_rows(snapshot)
        self._render_calibration_rows(snapshot, calibration, reason, contexts)
        self._render_patient_rows(snapshot)

    def _render_instance_rows(self, snapshot: PropertiesSnapshot) -> None:
        """Identity and study block: only the header fields that are present."""
        self._instance_form.addRow(tr("properties.modality"), QLabel(snapshot.modality))
        if snapshot.series_description:
            self._instance_form.addRow(tr("properties.series"), QLabel(snapshot.series_description))
        if snapshot.number_of_frames > 1:
            self._instance_form.addRow(tr("properties.frames"), QLabel(str(snapshot.number_of_frames)))
        if snapshot.manufacturer:
            self._instance_form.addRow(tr("properties.manufacturer"), QLabel(snapshot.manufacturer))
        if snapshot.manufacturer_model:
            self._instance_form.addRow(tr("properties.model"), QLabel(snapshot.manufacturer_model))
        if snapshot.software_versions:
            self._instance_form.addRow(tr("properties.software"), QLabel(snapshot.software_versions))
        if snapshot.image_type:
            self._instance_form.addRow(tr("properties.image_type"), QLabel("\\".join(snapshot.image_type)))
        self._instance_group.show()

    def _render_timing_rows(self, snapshot: PropertiesSnapshot) -> None:
        """Frame time, cine rate and heart rate; the group hides when none exist."""
        if snapshot.frame_time_ms is not None:
            self._timing_form.addRow(
                tr("properties.frame_time"),
                QLabel(f"{format_frame_time_ms(snapshot.frame_time_ms)} ms"),
            )
        if snapshot.cine_rate_fps is not None:
            self._timing_form.addRow(
                tr("properties.cine_rate"),
                QLabel(f"{format_fps(snapshot.cine_rate_fps)} fps"),
            )
        if snapshot.heart_rate_bpm is not None:
            self._timing_form.addRow(
                tr("properties.heart_rate"),
                QLabel(f"{format_measurement('hr', snapshot.heart_rate_bpm, 'bpm')} bpm"),
            )
        ftv = tr("properties.yes") if snapshot.frame_time_vector_present else tr("properties.no")
        self._timing_form.addRow(tr("properties.frame_time_vector"), QLabel(ftv))
        if (
            snapshot.frame_time_ms is not None
            or snapshot.cine_rate_fps is not None
            or snapshot.heart_rate_bpm is not None
        ):
            self._timing_group.show()
        else:
            self._timing_group.hide()

    def _render_spatial_rows(self, snapshot: PropertiesSnapshot) -> None:
        """Physical scale and its provenance; nothing to say means a hidden group."""
        if snapshot.pixel_spacing_mm is not None:
            row, col = snapshot.pixel_spacing_mm
            self._spatial_form.addRow(
                tr("properties.spacing"),
                QLabel(f"{format_pixel_spacing_mm(row)}×{format_pixel_spacing_mm(col)} mm"),
            )
        if snapshot.pixel_spacing_source:
            self._spatial_form.addRow(tr("properties.source"), QLabel(source_name(snapshot.pixel_spacing_source)))
        if snapshot.transducer_frequency_mhz is not None:
            self._spatial_form.addRow(
                tr("properties.transducer_freq"),
                QLabel(f"{format_frequency_mhz(snapshot.transducer_frequency_mhz)} MHz"),
            )
        if snapshot.pixel_spacing_mm is not None or snapshot.transducer_frequency_mhz is not None:
            self._spatial_group.show()
        else:
            self._spatial_group.hide()

    def _render_region_rows(self, snapshot: PropertiesSnapshot) -> None:
        if snapshot.regions:
            for region in snapshot.regions:
                self._add_region_row(region)
            self._regions_group.show()
        else:
            self._regions_group.hide()

    def _render_calibration_rows(
        self,
        snapshot: PropertiesSnapshot,
        calibration: CalibrationContext | None,
        reason: str,
        contexts: tuple,
    ) -> None:
        """The three physical axes stay separate, and the group is always shown.

        The spatial scale first, with its evidence and scope; M-mode and Doppler
        follow because they are separate physical axes (issue 555, 6.2).
        """
        self._add_spatial_calibration_rows(calibration, reason, contexts)
        self._add_mmode_calibration_row(snapshot)
        self._add_doppler_calibration_row(snapshot)
        self._calibration_group.show()

    def _render_patient_rows(self, snapshot: PropertiesSnapshot) -> None:
        """Height, weight and the BMI they jointly allow - zeros are not measurements."""
        if snapshot.patient_height_m is not None and snapshot.patient_height_m > 0:
            self._patient_form.addRow(
                tr("properties.height"),
                QLabel(f"{format_patient_height_cm(snapshot.patient_height_m * 100)} cm"),
            )
        if snapshot.patient_weight_kg is not None and snapshot.patient_weight_kg > 0:
            self._patient_form.addRow(
                tr("properties.weight"),
                QLabel(f"{format_patient_weight_kg(snapshot.patient_weight_kg)} kg"),
            )
        if (
            snapshot.patient_height_m is not None
            and snapshot.patient_height_m > 0
            and snapshot.patient_weight_kg is not None
            and snapshot.patient_weight_kg > 0
        ):
            bmi = snapshot.patient_weight_kg / (snapshot.patient_height_m**2)
            self._patient_form.addRow(tr("properties.bmi"), QLabel(format_bmi(bmi)))
        if snapshot.bsa_m2 is not None:
            self._patient_form.addRow(
                tr("properties.bsa"),
                QLabel(f"{format_measurement('patient.bsa', snapshot.bsa_m2, 'm²')} m²"),
            )
        if (
            snapshot.patient_height_m is not None
            and snapshot.patient_height_m > 0
            or snapshot.patient_weight_kg is not None
            and snapshot.patient_weight_kg > 0
        ):
            self._patient_group.show()
        else:
            self._patient_group.hide()

    def _add_region_row(self, region: RegionSummary) -> None:
        """Add a region summary row to the regions group."""
        x_min, x_max, y_min, y_max = region.bounds
        label = f"[{region.index}] {region.spatial_format}"
        if region.data_type:
            label += f" ({region.data_type})"
        self._regions_form.addRow(label, QLabel(f"X[{x_min}..{x_max}] Y[{y_min}..{y_max}]"))

        parts: list[str] = []
        if region.delta_x is not None:
            parts.append(f"Δx={format_region_delta(region.delta_x)}")
        else:
            parts.append("Δx=—")
        if region.units_x is not None:
            parts.append(f"unitsX={region.units_x}")
        if region.delta_y is not None:
            parts.append(f"Δy={format_region_delta(region.delta_y)}")
        else:
            parts.append("Δy=—")
        if region.units_y is not None:
            parts.append(f"unitsY={region.units_y}")
        self._regions_form.addRow("    ", QLabel("  ".join(parts)))

        if region.ref_y0 is not None:
            self._regions_form.addRow("    ", QLabel(f"RefY0: {region.ref_y0}"))

    def _tone_label(self, text: str, tone_name: str) -> QLabel:
        """A calibration label carrying its semantic colour, never a bare green."""
        tokens = get_theme_tokens()
        colour = {
            "ok": tokens["state.ok"],
            "warn": tokens["state.warn"],
            "error": tokens["state.err"],
        }.get(tone_name, tokens["text.2"])
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet(f"color: {colour}; font-weight: 600;")
        return label

    def _add_spatial_calibration_rows(
        self,
        calibration: CalibrationContext | None,
        reason: str,
        contexts: tuple[CalibrationContext, ...] = (),
    ) -> None:
        """Source, confidence, scope, assumption and all scoped scales (issue 555).

        The effective context answers «what will a measurement use now»; when
        one clip carries frame- or panel-scoped scales that answer depends on
        the measurement geometry, so the panel must also list what is actually
        recorded instead of only saying «region required».
        """
        if calibration is None:
            text = tr("properties.calibration.reason") + " " + reason_text(reason)
            self._calibration_form.addRow(tr("properties.calibration.spatial"), self._tone_label(text, "error"))
            self._calibration_form.addRow("", QLabel(tr("properties.calibration.note")))
            self._add_scale_rows(contexts, show_single=True)
            return
        source = self._tone_label(
            f"{source_text(calibration)} · {confidence_text(calibration.confidence)}", tone(calibration)
        )
        source.setToolTip(details(calibration))
        self._calibration_form.addRow(tr("properties.calibration.spatial"), source)
        self._calibration_form.addRow(tr("properties.calibration.scope"), QLabel(scope_text(calibration)))
        if calibration.assumption:
            self._calibration_form.addRow(
                tr("properties.calibration.assumption"),
                self._tone_label(assumption_text(calibration.assumption), "warn"),
            )
        elif calibration.assumed_isotropic:
            self._calibration_form.addRow(
                tr("properties.calibration.assumption"),
                self._tone_label(tr("calibration.assumption.isotropic"), "warn"),
            )
        if calibration.revision:
            self._calibration_form.addRow(tr("properties.calibration.revision"), QLabel(str(calibration.revision)))
        if calibration.needs_assumption_note or not calibration.is_calibrated:
            self._calibration_form.addRow("", QLabel(tr("properties.calibration.note")))
        self._add_scale_rows(contexts)

    def _add_scale_rows(
        self,
        contexts: tuple[CalibrationContext, ...],
        *,
        show_single: bool = False,
        limit: int = 6,
    ) -> None:
        """List every distinct recorded scale; a scoped clip is not one scale."""
        unique: list[CalibrationContext] = []
        seen: set[tuple[object, ...]] = set()
        for context in contexts:
            signature = context.signature()
            if signature in seen:
                continue
            seen.add(signature)
            unique.append(context)
        if not unique or (len(unique) == 1 and not show_single):
            return
        self._calibration_form.addRow(tr("properties.calibration.scales"), QLabel(str(len(unique))))
        for context in unique[:limit]:
            label = self._tone_label(scale_line(context), tone(context))
            label.setToolTip(details(context))
            self._calibration_form.addRow("", label)
        if len(unique) > limit:
            self._calibration_form.addRow(
                "", QLabel(tr("properties.calibration.scales_more", count=len(unique) - limit))
            )

    def _add_mmode_calibration_row(self, snapshot: PropertiesSnapshot) -> None:
        """Add M-mode calibration status row."""
        if snapshot.mmode_calibrated:
            parts = []
            if snapshot.mmode_vertical_mm_per_pixel is not None:
                parts.append(f"{format_mm_per_px(snapshot.mmode_vertical_mm_per_pixel)} mm/px")
            if snapshot.mmode_horizontal_ms_per_pixel is not None:
                parts.append(f"{format_ms_per_px(snapshot.mmode_horizontal_ms_per_pixel)} ms/px")

            source = ""
            if snapshot.mmode_has_depth_from_dicom and snapshot.mmode_has_time_from_dicom:
                source = " (DICOM)"
            elif snapshot.mmode_has_time_from_dicom:
                source = " (FrameTime)" if not snapshot.mmode_has_depth_from_dicom else ""

            status = ", ".join(parts) + source if parts else tr("properties.calibration.mmode_complete")
        elif snapshot.mmode_has_time_scale:
            status = tr("properties.calibration.mmode_partial")
        else:
            status = tr("properties.calibration.missing")
        label = QLabel(status)
        label.setObjectName("mmode_calibration")
        self._calibration_form.addRow(tr("properties.calibration.mmode"), label)

    def _add_doppler_calibration_row(self, snapshot: PropertiesSnapshot) -> None:
        """Add Doppler calibration status row."""
        if not snapshot.doppler_calibrated and not snapshot.doppler_partial:
            self._calibration_form.addRow(
                tr("properties.calibration.doppler"), QLabel(tr("properties.calibration.doppler_na"))
            )
            return
        if snapshot.doppler_calibrated:
            status = tr("properties.calibration.doppler_complete")
            if snapshot.doppler_has_time_from_dicom and snapshot.doppler_has_velocity_from_dicom:
                status += " (DICOM)"
        elif snapshot.doppler_partial:
            parts = []
            if not snapshot.doppler_has_time_from_dicom:
                parts.append(tr("properties.calibration.doppler_partial_no_time"))
            if not snapshot.doppler_has_velocity_from_dicom:
                parts.append(tr("properties.calibration.doppler_partial_no_velocity"))
            status = "Partial — " + ", ".join(parts) if parts else "Partial"
        else:
            status = tr("properties.calibration.missing")
        self._calibration_form.addRow(tr("properties.calibration.doppler"), QLabel(status))

    # Legacy API for backward compatibility
    def update_instance_info(
        self,
        *,
        modality: str = "",
        series_desc: str = "",
        frame_rate: float | None = None,
        pixel_spacing: str = "",
        number_of_frames: int = 0,
        patient_height_m: float | None = None,
        patient_weight_kg: float | None = None,
        media_format: str = "",
        frame_time_ms: float | None = None,
    ) -> None:
        """Update the instance information section (legacy API)."""
        key = (
            modality,
            series_desc,
            frame_rate,
            pixel_spacing,
            number_of_frames,
            patient_height_m,
            patient_weight_kg,
            media_format,
            frame_time_ms,
        )
        if key == self._last_instance_key:
            return
        self._last_instance_key = key
        self._last_snapshot = None
        self._last_calibration_key = None
        self._clear_form(self._instance_form)
        self._clear_form(self._timing_form)
        self._clear_form(self._spatial_form)
        self._clear_form(self._regions_form)
        self._clear_form(self._calibration_form)
        self._clear_form(self._patient_form)

        if not modality and not series_desc:
            self._instance_group.hide()
            self._timing_group.hide()
            self._spatial_group.hide()
            self._regions_group.hide()
            self._calibration_group.hide()
            self._patient_group.hide()
            return

        if modality:
            self._instance_form.addRow(tr("properties.modality"), QLabel(modality))
        if media_format and media_format != "dicom":
            self._instance_form.addRow(tr("properties.format"), QLabel(media_format.upper()))
        if series_desc:
            self._instance_form.addRow(tr("properties.series"), QLabel(series_desc))
        if frame_rate and frame_rate > 0:
            self._instance_form.addRow(tr("properties.cine_rate"), QLabel(f"{format_fps(frame_rate)} fps"))
        if frame_time_ms and frame_time_ms > 0:
            self._instance_form.addRow(
                tr("properties.frame_time"),
                QLabel(f"{format_frame_time_ms(frame_time_ms)} ms"),
            )
        if number_of_frames > 1:
            self._instance_form.addRow(tr("properties.frames"), QLabel(str(number_of_frames)))
        if pixel_spacing:
            self._instance_form.addRow(tr("properties.spacing"), QLabel(pixel_spacing))
        self._instance_group.show()

        # Hide new groups for legacy API
        self._timing_group.hide()
        self._spatial_group.hide()
        self._regions_group.hide()
        self._calibration_group.hide()

        # Patient
        if patient_height_m is not None and patient_height_m > 0:
            self._patient_form.addRow(
                tr("properties.height"),
                QLabel(f"{format_patient_height_cm(patient_height_m * 100)} cm"),
            )
        if patient_weight_kg is not None and patient_weight_kg > 0:
            self._patient_form.addRow(
                tr("properties.weight"),
                QLabel(f"{format_patient_weight_kg(patient_weight_kg)} kg"),
            )
        if patient_height_m and patient_weight_kg and patient_height_m > 0 and patient_weight_kg > 0:
            bmi = patient_weight_kg / (patient_height_m**2)
            self._patient_form.addRow(tr("properties.bmi"), QLabel(format_bmi(bmi)))
        if (patient_height_m is not None and patient_height_m > 0) or (
            patient_weight_kg is not None and patient_weight_kg > 0
        ):
            self._patient_group.show()
        else:
            self._patient_group.hide()

    def update_measurement_info(
        self,
        *,
        label: str = "",
        value_mm: float | None = None,
        start: tuple[float, float] | None = None,
        end: tuple[float, float] | None = None,
    ) -> None:
        """Update the measurement information section."""
        key = (label, value_mm, start, end)
        if key == self._last_measurement_key:
            return
        self._last_measurement_key = key
        self._clear_form(self._measurement_form)
        if not label:
            self._measurement_group.hide()
            return
        self._measurement_form.addRow(tr("properties.measurement.label"), QLabel(label))
        if value_mm is not None:
            self._measurement_form.addRow(
                tr("properties.measurement.value"),
                QLabel(f"{format_measurement('caliper.length_submm', value_mm, 'mm')} mm"),
            )
        if start and end:
            dx = end[0] - start[0]
            dy = end[1] - start[1]
            pixel_len = (dx**2 + dy**2) ** 0.5
            self._measurement_form.addRow(
                tr("properties.measurement.pixel_length"), QLabel(f"{format_pixel_extent(pixel_len)} px")
            )
        self._measurement_group.show()

    def update_contour_info(
        self,
        *,
        chamber: str = "",
        phase: str = "",
        point_count: int = 0,
        area_px: float | None = None,
    ) -> None:
        """Update the contour information section."""
        key = (chamber, phase, point_count, area_px)
        if key == self._last_contour_key:
            return
        self._last_contour_key = key
        self._clear_form(self._contour_form)
        if not chamber and not phase:
            self._contour_group.hide()
            return
        if chamber:
            self._contour_form.addRow(tr("properties.contour.chamber"), QLabel(chamber))
        if phase:
            self._contour_form.addRow(tr("properties.contour.phase"), QLabel(phase))
        if point_count:
            self._contour_form.addRow(tr("properties.contour.points"), QLabel(str(point_count)))
        if area_px is not None:
            self._contour_form.addRow(tr("properties.contour.area"), QLabel(f"{format_pixel_extent(area_px)} px²"))
        self._contour_group.show()

    def clear_all(self) -> None:
        """Hide all sections."""
        self._last_snapshot = None
        self._last_calibration_key = None
        self._last_instance_key = None
        self._last_measurement_key = None
        self._last_contour_key = None
        self._instance_group.hide()
        self._timing_group.hide()
        self._spatial_group.hide()
        self._regions_group.hide()
        self._calibration_group.hide()
        self._patient_group.hide()
        self._measurement_group.hide()
        self._contour_group.hide()

    def _clear_form(self, form: QFormLayout) -> None:
        """Remove all rows from a form layout."""
        while form.rowCount() > 0:
            form.removeRow(0)
