"""Value sections of report_builder: caliper kinds, organ volumes, Doppler repeats, units.

Each section of the builder appends the rows of one measurement family; these
tests pin the branch behaviour of the sections through the public
:func:`build_report_groups` so the section layout itself stays free to change.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.domain.models.measurements import (
    DopplerFlowResult,
    DopplerResults,
    IndexedMeasurements,
    LvefResult,
    LvViewMetrics,
    MeasurementSnapshot,
    TeichholzResult,
)
from echo_personal_tool.domain.services.doppler_repeats import RepeatStatistics
from echo_personal_tool.domain.services.report_builder import (
    GROUP_AORTIC_VALVE,
    GROUP_KIDNEY,
    GROUP_LEFT_VENTRICLE,
    GROUP_MITRAL_VALVE,
    GROUP_OTHER,
    GROUP_PLANIMETRY,
    GROUP_THYROID,
    GROUP_VESSELS,
    ReportValue,
    build_report_groups,
)
from echo_personal_tool.infrastructure.i18n import set_language


@pytest.fixture(autouse=True)
def _english() -> Iterator[None]:
    set_language("en")
    yield
    set_language("ru")


def _rows(snapshot: MeasurementSnapshot, *, length_display_unit: str = "mm") -> list[ReportValue]:
    groups = build_report_groups(snapshot, length_display_unit=length_display_unit)
    return [value for group in groups for value in group.values]


def _by_parameter(rows: list[ReportValue]) -> dict[str, ReportValue]:
    return {row.parameter_id: row for row in rows}


def _calibrated(*measurements: LinearMeasurement, indexed: IndexedMeasurements | None = None) -> MeasurementSnapshot:
    return MeasurementSnapshot(spacing_calibrated=True, linear_measurements=measurements, indexed=indexed)


class TestCaliperKinds:
    """A named caliper is a percent, an area, a Doppler reading or a plain length — in that order."""

    def test_percent_caliper_prints_a_percent_row(self) -> None:
        (row,) = _rows(_calibrated(LinearMeasurement("%D", 10.0, 42.0)))

        assert (row.value, row.unit, row.group) == ("42.0", "%", GROUP_VESSELS)

    def test_area_caliper_prints_square_centimetres(self) -> None:
        (row,) = _rows(_calibrated(LinearMeasurement("S1", 10.0, 3.2)))

        assert (row.value, row.unit) == ("3.20", "cm²")

    def test_area_label_without_a_value_is_not_an_area(self) -> None:
        rows = _rows(MeasurementSnapshot(linear_measurements=(LinearMeasurement("S1", 10.0, None),)))

        assert [(row.value, row.unit) for row in rows] == [("10", "px")]

    def test_doppler_caliper_prints_time_velocity_and_gradient(self) -> None:
        caliper = LinearMeasurement(
            "TR", 10.0, None, doppler=True, time_ms=120.0, velocity_cm_s=-280.0, doppler_mode="CW"
        )
        rows = _rows(_calibrated(caliper))

        assert [row.label for row in rows] == ["TR Δt", "TR ΔV", "TR PGmax"]
        assert [(row.value, row.unit) for row in rows] == [("120.0", "ms"), ("2.80", "m/s"), ("31.4", "mmHg")]
        assert [row.parameter_id.rsplit(".", 1)[1] for row in rows] == ["dt", "dv", "pg"]
        assert {row.group for row in rows} == {GROUP_OTHER}

    def test_doppler_caliper_without_velocity_prints_only_the_interval(self) -> None:
        rows = _rows(_calibrated(LinearMeasurement("DT", 10.0, None, doppler=True, time_ms=180.0)))

        assert [row.label.rsplit(" ", 1)[1] for row in rows] == ["Δt"]

    def test_length_follows_the_chosen_display_unit(self) -> None:
        snapshot = _calibrated(LinearMeasurement("LVEDD", 100.0, 48.0))

        (in_mm,) = _rows(snapshot)
        (in_cm,) = _rows(snapshot, length_display_unit="cm")

        assert (in_mm.value, in_mm.unit) == ("48", "mm")
        assert (in_cm.value, in_cm.unit) == ("4.8", "cm")

    def test_uncalibrated_length_prints_pixels(self) -> None:
        snapshot = MeasurementSnapshot(linear_measurements=(LinearMeasurement("LVEDD", 100.0, 48.0),))

        (row,) = _rows(snapshot, length_display_unit="cm")

        assert (row.value, row.unit) == ("100", "px")

    def test_unnamed_distance_caliper_stays_off_the_report(self) -> None:
        assert _rows(_calibrated(LinearMeasurement("Dist1", 10.0, 12.0))) == []

    def test_dilated_aorta_gets_an_indexed_twin(self) -> None:
        snapshot = _calibrated(LinearMeasurement("AV", 100.0, 45.0), indexed=IndexedMeasurements(bsa_m2=1.5))
        rows = [row for row in _rows(snapshot) if row.group == GROUP_AORTIC_VALVE]

        assert [row.parameter_id for row in rows] == ["linear.av.d", "linear.av.d.i"]
        assert (rows[1].value, rows[1].unit) == ("30.00", "mm/m²")


class TestOrganVolumes:
    """Volumes from three calibrated dimensions."""

    def test_bladder_falls_back_to_the_old_height_label(self) -> None:
        snapshot = _calibrated(
            LinearMeasurement("BL-L", 1.0, 80.0),
            LinearMeasurement("BL-W", 1.0, 60.0),
            LinearMeasurement("BL-H", 1.0, 50.0),
        )
        volume = _by_parameter(_rows(snapshot))["bladder.volume"]

        assert (volume.value, volume.unit, volume.group) == ("125.5", "mL", GROUP_KIDNEY)

    def test_incomplete_bladder_has_no_volume(self) -> None:
        snapshot = _calibrated(LinearMeasurement("BL-L", 1.0, 80.0), LinearMeasurement("BL-W", 1.0, 60.0))

        assert "bladder.volume" not in _by_parameter(_rows(snapshot))

    def test_thyroid_total_needs_both_lobes(self) -> None:
        right = [LinearMeasurement(label, 1.0, 20.0) for label in ("TH-R-H", "TH-R-W", "TH-R-TH")]
        left = [LinearMeasurement(label, 1.0, 20.0) for label in ("TH-L-H", "TH-L-W", "TH-L-TH")]

        one_lobe = _by_parameter(_rows(_calibrated(*right)))
        both_lobes = _by_parameter(_rows(_calibrated(*right, *left)))

        assert "thyroid.r_volume" in one_lobe
        assert "thyroid.volume" not in one_lobe
        lobe = float(both_lobes["thyroid.r_volume"].value)
        assert float(both_lobes["thyroid.volume"].value) == pytest.approx(2 * lobe, abs=0.11)
        assert both_lobes["thyroid.volume"].group == GROUP_THYROID

    def test_out_of_sequence_caliper_breaks_the_organ_triplet(self) -> None:
        snapshot = _calibrated(
            LinearMeasurement("ORGAN-VOL-1", 1.0, 30.0),
            LinearMeasurement("ORGAN-VOL-3", 1.0, 30.0),
            LinearMeasurement("ORGAN-VOL-1", 1.0, 30.0),
            LinearMeasurement("ORGAN-VOL-2", 1.0, 20.0),
            LinearMeasurement("ORGAN-VOL-3", 1.0, 10.0),
        )
        volumes = [row for row in _rows(snapshot) if row.parameter_id == "organ.volume"]

        assert [(row.value, row.group) for row in volumes] == [("3.1", GROUP_PLANIMETRY)]

    def test_new_first_dimension_restarts_the_triplet(self) -> None:
        snapshot = _calibrated(
            LinearMeasurement("ORGAN-VOL-1", 1.0, 99.0),
            LinearMeasurement("ORGAN-VOL-1", 1.0, 30.0),
            LinearMeasurement("ORGAN-VOL-2", 1.0, 20.0),
            LinearMeasurement("ORGAN-VOL-3", 1.0, 10.0),
        )
        volumes = [row.value for row in _rows(snapshot) if row.parameter_id == "organ.volume"]

        assert volumes == ["3.1"]


class TestDopplerRepeats:
    """Flow-site rows carry the repeat statistics of the reading behind them."""

    def _doppler(self) -> DopplerResults:
        av = DopplerFlowResult(
            site="AV",
            vmax_cm_s=250.0,
            mode="CW",
            vmax_repeats=3,
            vmax_stats=RepeatStatistics(accepted=(240.0, 250.0, 260.0), selected=(240.0, 250.0, 260.0)),
        )
        mv = DopplerFlowResult(
            site="MV",
            vmax_cm_s=90.0,
            mode="PW",
            vmax_repeats=1,
            vmax_stats=RepeatStatistics(accepted=(90.0,), selected=(90.0,)),
        )
        return DopplerResults(flow_results=(av, mv), heart_rate_bpm=70.0)

    def test_cw_velocity_reads_in_metres_per_second_with_scaled_sd(self) -> None:
        rows = _by_parameter(_rows(MeasurementSnapshot(spacing_calibrated=True, doppler=self._doppler())))
        av = rows["av.vmax"]

        assert (av.value, av.unit, av.group) == ("2.5", "m/s", GROUP_AORTIC_VALVE)
        assert (av.sample_count, av.repeat_sd, av.repeat_cv) == (3, "0.10", "4.0")

    def test_single_reading_prints_no_statistics(self) -> None:
        rows = _by_parameter(_rows(MeasurementSnapshot(spacing_calibrated=True, doppler=self._doppler())))
        mv = rows["mv.vmax"]

        assert (mv.value, mv.unit, mv.group) == ("90", "cm/s", GROUP_MITRAL_VALVE)
        assert (mv.sample_count, mv.repeat_sd, mv.repeat_cv) == (None, "", "")

    def test_heart_rate_row_is_in_the_other_group(self) -> None:
        rows = _by_parameter(_rows(MeasurementSnapshot(spacing_calibrated=True, doppler=self._doppler())))

        assert (rows["hr"].value, rows["hr"].group) == ("70", GROUP_OTHER)


class TestLeftVentricleSections:
    """Simpson rows come before Teichholz rows, and volumes follow the calibration."""

    def test_simpson_rows_precede_teichholz_rows(self) -> None:
        lvef = LvefResult(
            a4c=LvViewMetrics(edv_ml=120.0, esv_ml=50.0, length_ed_mm=80.0),
            edv_bi_ml=120.0,
            esv_bi_ml=50.0,
            lvef_percent=58.0,
            sv_ml=70.0,
            method="simpson_biplan",
        )
        teichholz = TeichholzResult(edv_ml=110.0, esv_ml=45.0, lvef_percent=59.0, sv_ml=65.0)
        snapshot = MeasurementSnapshot(spacing_calibrated=True, lvef=lvef, teichholz=teichholz)
        (group,) = [group for group in build_report_groups(snapshot) if group.key == GROUP_LEFT_VENTRICLE]
        ids = [value.parameter_id for value in group.values]

        assert ids.index("lv.ef_bp") < ids.index("lv.edv_teich")
        assert ids[0] == "lv.length_a4c"
        assert "lv.sv_teich" in ids

    def test_uncalibrated_simpson_volume_prints_cubic_pixels(self) -> None:
        lvef = LvefResult(a4c=LvViewMetrics(edv_ml=120.0, esv_ml=50.0), lvef_percent=58.0)
        rows = _rows(MeasurementSnapshot(spacing_calibrated=False, lvef=lvef))
        units = {row.unit for row in rows if row.parameter_id.startswith("lv.") and row.unit not in ("%", "")}

        assert units <= {"px³", "px"}
        assert "px³" in units
