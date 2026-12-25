"""Unit tests for linear measurement model."""

from __future__ import annotations

import pytest

from echo_personal_tool.domain.models.linear_measurement import (
    AREA_LABELS,
    PERCENT_LABELS,
    LinearMeasurement,
    format_length_mm,
    format_velocity_cm_s,
    inline_caliper_text,
    pixel_to_mm_length,
)
from echo_personal_tool.infrastructure.i18n import set_language


class TestFormatLengthMm:
    def test_mm_unit(self) -> None:
        assert format_length_mm(9.5, "mm") == "10 mm"

    def test_cm_unit(self) -> None:
        assert format_length_mm(25.0, "cm") == "2.5 cm"


class TestInlineCaliperText:
    def test_with_mm(self) -> None:
        set_language("en")
        m = LinearMeasurement(label="IVSd", pixel_length=10, millimeter_length=9.5)
        result = inline_caliper_text(m)
        assert "IVSd" in result
        assert "10 mm" in result

    def test_px_only(self) -> None:
        m = LinearMeasurement(label="IVSd", pixel_length=10, millimeter_length=None)
        result = inline_caliper_text(m)
        assert "px" in result

    def test_cm_unit(self) -> None:
        m = LinearMeasurement(label="LA", pixel_length=20, millimeter_length=25.0)
        result = inline_caliper_text(m, length_unit="cm")
        assert "2.5" in result


class TestLinearMeasurementDisplayText:
    def test_with_i18n_label(self) -> None:
        m = LinearMeasurement(label="IVSd", pixel_length=10, millimeter_length=9.5)
        text = m.display_text()
        assert isinstance(text, str)
        assert len(text) > 0

    def test_without_i18n_label(self) -> None:
        m = LinearMeasurement(label="CustomLabel", pixel_length=10, millimeter_length=9.5)
        text = m.display_text()
        assert "CustomLabel" in text

    def test_px_only(self) -> None:
        m = LinearMeasurement(label="IVSd", pixel_length=10, millimeter_length=None)
        text = m.display_text()
        assert "px" in text

    def test_cm_unit(self) -> None:
        m = LinearMeasurement(label="IVSd", pixel_length=10, millimeter_length=25.0)
        text = m.display_text(length_unit="cm")
        assert "2.5" in text

    @pytest.mark.parametrize("label", ["%D", "%S"])
    def test_percent_labels_use_percent_unit(self, label: str) -> None:
        m = LinearMeasurement(label=label, pixel_length=0, millimeter_length=45.0)
        text = m.display_text()
        assert "45.0%" in text
        assert "mm" not in text
        assert "стеноз" not in text


class TestPixelToMmLength:
    def test_horizontal_line(self) -> None:
        # 10 pixels horizontal, spacing 0.5 mm/px → 5 mm
        result = pixel_to_mm_length(10.0, 0.0, (0.5, 0.5))
        assert result == pytest.approx(5.0)

    def test_vertical_line(self) -> None:
        result = pixel_to_mm_length(10.0, 90.0, (0.5, 0.5))
        assert result == pytest.approx(5.0)

    def test_diagonal_line(self) -> None:
        # 45 degree, equal spacing
        result = pixel_to_mm_length(10.0, 45.0, (1.0, 1.0))
        assert result == pytest.approx(10.0)

    def test_non_square_spacing(self) -> None:
        # 10 pixels at 0 degrees → column spacing only
        result = pixel_to_mm_length(10.0, 0.0, (0.5, 1.0))
        assert result == pytest.approx(10.0)


class TestPercentLabels:
    """A percentage stored in ``millimeter_length`` must never render as a length."""

    @pytest.mark.parametrize("label", sorted(PERCENT_LABELS))
    def test_percent_labels_render_as_percent(self, label: str) -> None:
        m = LinearMeasurement(label=label, pixel_length=0.0, millimeter_length=80.0)
        text = m.display_text()
        assert "80.0%" in text
        assert "mm" not in text
        assert "cm" not in text

    @pytest.mark.parametrize("label", sorted(PERCENT_LABELS))
    def test_percent_ignores_length_unit(self, label: str) -> None:
        m = LinearMeasurement(label=label, pixel_length=0.0, millimeter_length=80.0)
        assert m.display_text(length_unit="cm") == m.display_text(length_unit="mm")

    def test_length_label_still_renders_mm(self) -> None:
        m = LinearMeasurement(label="LVEDD", pixel_length=0.0, millimeter_length=55.0)
        assert "55 mm" in m.display_text()


class TestRegurgitationComparisonLabels:
    """The AR jet / LVOT comparison stores directed ratios and areas."""

    @pytest.mark.parametrize(("label", "expected"), [("AR Jet %D", "42.0%"), ("AR Jet %S", "42.0%")])
    def test_ar_ratios_are_percent_labels(self, label: str, expected: str) -> None:
        m = LinearMeasurement(label=label, pixel_length=0.0, millimeter_length=42.0)
        assert expected in m.display_text()

    @pytest.mark.parametrize("label", sorted(AREA_LABELS))
    def test_area_labels_render_square_centimetres(self, label: str) -> None:
        m = LinearMeasurement(label=label, pixel_length=0.0, millimeter_length=4.2)
        text = m.display_text()
        assert "4.2" in text
        assert "cm²" in text
        assert "cm²" in inline_caliper_text(m)

    def test_lvot_width_measured_with_the_jet_comparison_is_a_length(self) -> None:
        m = LinearMeasurement(label="LVOTd", pixel_length=0.0, millimeter_length=20.0)
        text = m.display_text()
        assert "20 mm" in text
        assert "%" not in text


class TestDopplerCaliperMeasurement:
    """Doppler-zone caliper: Δt (ms) + velocity amplitude (cm/s or m/s)."""

    def test_display_text_time_and_velocity(self) -> None:
        m = LinearMeasurement(
            label="Dist1",
            pixel_length=22.4,
            millimeter_length=None,
            time_ms=105.0,
            velocity_cm_s=87.3,
            doppler=True,
        )
        text = m.display_text()
        assert "105.0 ms" in text
        assert "87.3 cm/s" in text
        assert "PGmax 3.0 mmHg" in text
        # No B-mode millimeter length ("mmHg" of the gradient does not count).
        assert " mm" not in text.replace("mmHg", "")
        # Doppler Δt must not render the M-mode HR line.
        assert "ЧСС" not in text and "HR" not in text

    def test_display_text_switches_to_m_per_s(self) -> None:
        m = LinearMeasurement(
            label="Dist2",
            pixel_length=0.0,
            millimeter_length=None,
            time_ms=90.0,
            velocity_cm_s=350.0,
            doppler=True,
        )
        assert "3.50 m/s" in m.display_text()
        assert "PGmax 49.0 mmHg" in m.display_text()

    def test_display_text_time_only(self) -> None:
        m = LinearMeasurement(
            label="Dist1",
            pixel_length=0.0,
            millimeter_length=None,
            time_ms=150.0,
            doppler=True,
        )
        text = m.display_text()
        assert "150.0 ms" in text
        assert "ЧСС" not in text and "HR" not in text

    def test_display_text_velocity_only(self) -> None:
        m = LinearMeasurement(
            label="Dist1",
            pixel_length=0.0,
            millimeter_length=None,
            velocity_cm_s=-45.0,
            doppler=True,
        )
        # E2 sign normalization: magnitudes everywhere, like the protocol.
        assert "45.0 cm/s" in m.display_text()
        assert "-45.0" not in m.display_text()
        assert "PGmax 0.8 mmHg" in m.display_text()

    def test_display_text_velocity_follows_captured_mode(self) -> None:
        m = LinearMeasurement(
            label="Dist1",
            pixel_length=0.0,
            millimeter_length=None,
            time_ms=90.0,
            velocity_cm_s=95.0,
            doppler=True,
            doppler_mode="CW",
        )
        assert "0.95 m/s" in m.display_text()
        assert "PGmax 3.6 mmHg" in m.display_text()

    def test_display_text_time_only_has_no_pg(self) -> None:
        m = LinearMeasurement(
            label="Dist1",
            pixel_length=0.0,
            millimeter_length=None,
            time_ms=150.0,
            doppler=True,
        )
        assert "PGmax" not in m.display_text()

    def test_inline_text(self) -> None:
        m = LinearMeasurement(
            label="Dist1",
            pixel_length=0.0,
            millimeter_length=None,
            time_ms=105.0,
            velocity_cm_s=87.3,
            doppler=True,
        )
        text = inline_caliper_text(m)
        assert text == "Dist1 105.0 ms 87.3 cm/s PGmax 3.0 mmHg"

    def test_format_velocity_units(self) -> None:
        assert format_velocity_cm_s(99.9) == "99.9 cm/s"
        assert format_velocity_cm_s(100.0) == "1.00 m/s"
        assert format_velocity_cm_s(-250.0) == "-2.50 m/s"

    def test_mmode_time_caliper_still_shows_hr(self) -> None:
        """Non-Doppler time calipers keep the legacy HR display."""
        m = LinearMeasurement(label="Time", pixel_length=100.0, millimeter_length=None, time_ms=800.0)
        text = m.display_text()
        assert "800.0 ms" in text
        assert ("ЧСС" in text) or ("HR" in text)

    def test_inline_text_mmode_time_shows_ms_not_px(self) -> None:
        """Regression: the label over the M-mode Time/HR segment showed pixels."""
        m = LinearMeasurement(label="Time", pixel_length=100.0, millimeter_length=None, time_ms=800.0)
        text = inline_caliper_text(m)
        assert "px" not in text
        assert "800.0 ms" in text


@pytest.mark.parametrize(("unit", "expected"), [("mm", "1.2 mm"), ("cm", "0.12 cm")])
def test_vessel_caliper_precision_does_not_round_the_stored_value(unit, expected) -> None:
    measurement = LinearMeasurement("Dist1", 12.3456, 1.23456, submillimeter=True)
    assert format_length_mm(1.23456, unit, submillimeter=True) == expected
    assert measurement.display_text(length_unit=unit) == f"Dist1: {expected}"
    assert inline_caliper_text(measurement, length_unit=unit) == f"Dist1 {expected}"
    assert measurement.millimeter_length == 1.23456


def test_vessel_precision_is_not_applied_to_percentage_or_doppler_units() -> None:
    percent = LinearMeasurement("%D", 0, 24.567, submillimeter=True)
    assert percent.display_text().endswith("24.6%")
    spectral = LinearMeasurement("Dist1", 10, None, doppler=True, time_ms=12.345, submillimeter=True)
    assert spectral.display_text().endswith("12.3 ms")
    uncalibrated = LinearMeasurement("Dist2", 12.345, None, submillimeter=True)
    assert uncalibrated.display_text() == "Dist2: 12.3 px"
