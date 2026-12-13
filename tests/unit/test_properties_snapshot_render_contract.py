"""What the properties panel is told, in what form, for a given snapshot.

``update_from_snapshot`` builds six form groups out of one snapshot and needs a
widget; Qt cannot be imported here. The function body is therefore compiled on
its own and run against a recording double of the panel: each ``addRow``, each
``show``/``hide`` and each calibration row helper is captured in order.

These expectations were recorded from the implementation before it was split
into stages, so they describe the behaviour that must not change.
"""

from __future__ import annotations

import ast
from pathlib import Path

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.measurement_catalog import format_measurement
from echo_personal_tool.domain.models.properties_snapshot import PropertiesSnapshot, RegionSummary
from echo_personal_tool.domain.models.viewer_state import ViewerState
from echo_personal_tool.presentation.calibration_status import source_name
from echo_personal_tool.presentation.display_formats import (
    format_bmi,
    format_fps,
    format_frame_time_ms,
    format_frequency_mhz,
    format_patient_height_cm,
    format_patient_weight_kg,
    format_pixel_spacing_mm,
)

SOURCE = Path("src/echo_personal_tool/presentation/properties_panel.py")
STAGES = (
    "update_from_snapshot",
    "_render_instance_rows",
    "_render_timing_rows",
    "_render_spatial_rows",
    "_render_region_rows",
    "_render_calibration_rows",
    "_render_patient_rows",
)


class _Label:
    def __init__(self, text: str) -> None:
        object.__setattr__(self, "_text", text)

    def __repr__(self) -> str:
        return f"QLabel({self._text!r})"


def _label(text: str) -> _Label:
    return _Label(text)


class _Form:
    def __init__(self, log: list, tag: str) -> None:
        object.__setattr__(self, "log", log)
        object.__setattr__(self, "tag", tag)

    def addRow(self, *args) -> None:
        self.log.append(("addRow", self.tag, tuple(repr(arg) for arg in args)))


class _Group:
    def __init__(self, log: list, tag: str) -> None:
        object.__setattr__(self, "log", log)
        object.__setattr__(self, "tag", tag)

    def show(self) -> None:
        self.log.append(("show", self.tag))

    def hide(self) -> None:
        self.log.append(("hide", self.tag))


class _Panel:
    """Records the panel's own state transitions instead of drawing them."""

    def __init__(self, log: list) -> None:
        object.__setattr__(self, "log", log)
        object.__setattr__(self, "_last_calibration_key", None)
        for name in (
            "_instance_form",
            "_timing_form",
            "_spatial_form",
            "_regions_form",
            "_calibration_form",
            "_patient_form",
        ):
            object.__setattr__(self, name, _Form(log, name))
        for name in (
            "_instance_group",
            "_timing_group",
            "_spatial_group",
            "_regions_group",
            "_calibration_group",
            "_patient_group",
        ):
            object.__setattr__(self, name, _Group(log, name))

    def _clear_form(self, form) -> None:
        self.log.append(("clear", form.tag))

    def _add_region_row(self, region) -> None:
        self.log.append(("region_row", repr(region)))

    def _add_spatial_calibration_rows(self, calibration, reason, contexts) -> None:
        self.log.append(("spatial_cal", repr(calibration), repr(reason), repr(contexts)))

    def _add_mmode_calibration_row(self, snapshot) -> None:
        self.log.append(("mmode_row", snapshot.mmode_calibrated, snapshot.mmode_has_time_scale))

    def _add_doppler_calibration_row(self, snapshot) -> None:
        self.log.append(("doppler_row", snapshot.doppler_calibrated, snapshot.doppler_partial))


def _compile_stages() -> object:
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    wanted = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in STAGES:
            node.decorator_list = []
            wanted.append(node)
    missing = set(STAGES) - {node.name for node in wanted}
    if missing:
        raise AssertionError(f"stages not found: {sorted(missing)}")
    future = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations", asname=None)], level=0)
    module = ast.Module(body=[future] + wanted, type_ignores=[])
    ast.fix_missing_locations(module)
    return compile(module, str(SOURCE), "exec")


def _namespace() -> dict:
    namespace = {
        "tr": tr,
        "QLabel": _label,
        "PropertiesSnapshot": PropertiesSnapshot,
        "RegionSummary": RegionSummary,
        "ViewerState": ViewerState,
        "format_measurement": format_measurement,
        "format_bmi": format_bmi,
        "format_fps": format_fps,
        "format_frame_time_ms": format_frame_time_ms,
        "format_frequency_mhz": format_frequency_mhz,
        "format_patient_height_cm": format_patient_height_cm,
        "format_patient_weight_kg": format_patient_weight_kg,
        "format_pixel_spacing_mm": format_pixel_spacing_mm,
        "source_name": source_name,
    }
    exec(_compile_stages(), namespace)  # noqa: S102 - the subject under test
    return namespace


_SNAPSHOT = dict(
    modality="US",
    series_description="",
    manufacturer=None,
    manufacturer_model=None,
    software_versions=None,
    image_type=None,
    number_of_frames=1,
    media_format="dicom",
    frame_time_ms=None,
    cine_rate_fps=None,
    frame_time_vector_present=False,
    heart_rate_bpm=None,
    pixel_spacing_mm=None,
    pixel_spacing_source=None,
    transducer_frequency_mhz=None,
    regions=(),
    depth_calibrated=False,
    mmode_calibrated=False,
    mmode_has_time_scale=False,
    doppler_calibrated=False,
    doppler_has_time_from_dicom=False,
    doppler_has_velocity_from_dicom=False,
    doppler_partial=False,
    patient_height_m=None,
    patient_weight_kg=None,
    bsa_m2=None,
)


def _snapshot(**overrides) -> PropertiesSnapshot:
    return PropertiesSnapshot(**{**_SNAPSHOT, **overrides})


def _render(snapshot: PropertiesSnapshot, state: ViewerState | None = None, panel=None) -> list:
    namespace = _namespace()
    log: list = []
    panel = panel or _Panel(log)
    # The stage methods are the implementation, so bind the real ones; only the
    # widgets and the row helpers stay recorded doubles.
    for stage in STAGES:
        if stage != "update_from_snapshot":
            object.__setattr__(panel, stage, namespace[stage].__get__(panel))
    namespace["update_from_snapshot"](panel, snapshot, state=state)
    return log


def test_the_instance_group_lists_only_what_the_header_carries() -> None:
    log = _render(_snapshot(series_description="A4C", manufacturer="GE", number_of_frames=42))

    values = [entry[2][1] for entry in log if entry[0] == "addRow" and entry[1] == "_instance_form"]

    assert values[0] == "QLabel('US')", "modality is always the first row"
    assert any("A4C" in value for value in values)
    assert any("GE" in value for value in values)
    assert any("42" in value for value in values)  # only because frames > 1
    assert ("show", "_instance_group") in log


def test_a_single_frame_clip_gets_no_frames_row() -> None:
    log = _render(_snapshot(number_of_frames=1))

    rows = [entry[2] for entry in log if entry[0] == "addRow" and entry[1] == "_instance_form"]
    assert not any("42" in row for row in rows)
    assert len(rows) == 1, "modality only"


def test_the_timing_group_hides_when_nothing_was_measured() -> None:
    log = _render(_snapshot())

    assert ("hide", "_timing_group") in log
    assert ("show", "_timing_group") not in log


def test_the_timing_rows_carry_units() -> None:
    log = _render(_snapshot(frame_time_ms=33.3, cine_rate_fps=30.0, heart_rate_bpm=72.0))

    rows = [entry[2][1] for entry in log if entry[0] == "addRow" and entry[1] == "_timing_form"]

    assert any("33.3" in row and "ms" in row for row in rows)
    assert any("30" in row and "fps" in row for row in rows)
    assert any("72" in row and "bpm" in row for row in rows)
    assert ("show", "_timing_group") in log


def test_the_spatial_group_reports_the_source_next_to_the_scale() -> None:
    log = _render(_snapshot(pixel_spacing_mm=(0.31, 0.42), pixel_spacing_source="DICOM"))

    rows = [entry[2][1] for entry in log if entry[0] == "addRow" and entry[1] == "_spatial_form"]

    assert any("0.31" in row and "0.42" in row and "mm" in row for row in rows)
    assert any(source_name("DICOM") in row for row in rows)
    assert ("show", "_spatial_group") in log


def test_the_spatial_group_hides_without_a_scale() -> None:
    log = _render(_snapshot())

    assert ("hide", "_spatial_group") in log


def test_regions_are_delegated_and_hidden_when_absent() -> None:
    region = RegionSummary(
        index=0,
        spatial_format="Spectral",
        data_type="PW",
        bounds=(0, 10, 0, 10),
        delta_x=0.024,
        delta_y=0.5,
        units_x=3,
        units_y=6,
        ref_y0=None,
    )

    with_region = _render(_snapshot(regions=(region,)))
    assert any(entry[0] == "region_row" for entry in with_region)
    assert ("show", "_regions_group") in with_region

    without = _render(_snapshot())
    assert not any(entry[0] == "region_row" for entry in without)
    assert ("hide", "_regions_group") in without


def test_the_calibration_group_is_always_shown_with_all_three_axes() -> None:
    log = _render(_snapshot(depth_calibrated=True, mmode_calibrated=True, doppler_partial=True))

    kinds = [entry[0] for entry in log if entry[0] in ("spatial_cal", "mmode_row", "doppler_row")]
    assert kinds == ["spatial_cal", "mmode_row", "doppler_row"]
    assert ("show", "_calibration_group") in log


def test_patient_bmi_needs_both_height_and_weight() -> None:
    both = _render(_snapshot(patient_height_m=1.75, patient_weight_kg=70.0))
    bmi_rows = [
        entry for entry in both if entry[0] == "addRow" and entry[1] == "_patient_form" and "BMI" in entry[2][0].upper()
    ]
    assert bmi_rows, "height and weight together produce a BMI row"
    assert ("show", "_patient_group") in both

    height_only = _render(_snapshot(patient_height_m=1.75))
    assert not any(
        entry[0] == "addRow" and entry[1] == "_patient_form" and "BMI" in entry[2][0].upper() for entry in height_only
    )

    # A zero weight is not a measurement either: no BMI may be invented from it.
    zero_weight = _render(_snapshot(patient_height_m=1.75, patient_weight_kg=0.0))
    assert not any(
        entry[0] == "addRow" and entry[1] == "_patient_form" and "BMI" in entry[2][0].upper() for entry in zero_weight
    )
    assert ("show", "_patient_group") in height_only, "a measured height still shows the group"

    neither = _render(_snapshot())
    assert ("hide", "_patient_group") in neither


def test_zero_height_and_weight_are_not_measurements() -> None:
    log = _render(_snapshot(patient_height_m=0.0, patient_weight_kg=0.0))

    assert not any(entry[0] == "addRow" and entry[1] == "_patient_form" for entry in log)
    assert ("hide", "_patient_group") in log


def test_an_identical_snapshot_is_not_re_rendered() -> None:
    """The dedup key exists so a frame switch does not rebuild the whole panel."""
    namespace = _namespace()
    log: list = []
    panel = _Panel(log)
    for stage in STAGES:
        if stage != "update_from_snapshot":
            object.__setattr__(panel, stage, namespace[stage].__get__(panel))
    snapshot = _snapshot(frame_time_ms=40.0)

    namespace["update_from_snapshot"](panel, snapshot)
    first = len(log)
    namespace["update_from_snapshot"](panel, snapshot)

    assert len(log) == first, "the second call must be a no-op"
