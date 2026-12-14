"""show_result's published contract: what it tells the panels, in what order.

The method is a 231-line presentation composer, and the widgets it drives need a
display server. Instead of a widget test, the function body is compiled on its
own and run against a recording double of the window: every attribute read,
every write and every collaborator call with its arguments is captured, in
order. The test therefore pins the *contract* - which panel receives which value
- without depending on Qt, fonts or a screen.

Every assertion below was taken from the implementation before it was split into
stages; the refactor had to reproduce the same recording byte for byte.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import numpy as np

from echo_personal_tool.application.diagnostics import log_boundary_failure
from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.models.speckle import StrainResult
from echo_personal_tool.domain.models.ste_analysis import StrainAnalysis, StrainStudy
from echo_personal_tool.domain.services.layered_strain import transmural_gradient_pp

SOURCE = Path("src/echo_personal_tool/presentation/strain_window.py")

COLLABORATORS = (
    "_control",
    "_curves_view",
    "_meta_label",
    "_overview",
    "_panel_a2c",
    "_panel_a4c",
    "_panel_dao",
    "_summary",
)


def _finite_float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def _compile_functions(*names: str) -> object:
    """Compile only the named module-level functions, so nothing imports Qt."""
    tree = ast.parse(SOURCE.read_text(encoding="utf-8"))
    wanted = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in names:
            node.decorator_list = []
            wanted.append(node)
    missing = set(names) - {node.name for node in wanted}
    if missing:
        raise AssertionError(f"functions not found: {sorted(missing)}")
    module = ast.Module(body=wanted, type_ignores=[])
    ast.fix_missing_locations(module)
    return compile(module, str(SOURCE), "exec")


STAGES = (
    "show_result",
    "_phase_provenance_parts",
    "_adopt_result",
    "_display_frame_index",
    "_meta_parts",
    "_update_summary_values",
    "_refresh_auxiliary_panels",
    "_show_a4c_panel",
    "_show_tracked_kernels",
    "_show_eeg_strip",
)


def _compile_show_result() -> object:
    return _compile_functions(*STAGES)


class _FakeAnalysis:
    view = "A4C"
    qc_status = "valid"


class _FakeStudy:
    """The study is the window's own state; view lookups report 'not measured'."""

    analyses: dict = {}

    def with_view(self, analysis):
        return self

    def gls_average(self):
        return None

    def views_valid(self):
        return []

    def view_gls(self, name):
        return None


class _Recorder:
    """Records reads, writes and calls on one collaborator."""

    def __init__(self, log: list, tag: str) -> None:
        object.__setattr__(self, "_log", log)
        object.__setattr__(self, "_tag", tag)
        object.__setattr__(self, "_store", {})

    def __getattr__(self, name: str):
        log = object.__getattribute__(self, "_log")
        tag = object.__getattribute__(self, "_tag")
        store = object.__getattribute__(self, "_store")
        if name in store:
            return store[name]

        def call(*args, **kwargs):
            log.append(("call", tag, name, repr(args)[:400], repr(sorted(kwargs.items()))[:400]))
            if name == "_capture_view_snapshot":
                return "SNAPSHOT"
            if name == "_qc_meta_parts":
                return ["QC-META"]
            if name == "_analysis_with_source":
                return _FakeAnalysis()
            return None

        return call

    def __setattr__(self, name: str, value) -> None:
        text = re.sub(r"0x[0-9a-f]+", "0xADDR", repr(value))
        object.__getattribute__(self, "_log").append(("set", self._tag, name, text[:200]))
        object.__getattribute__(self, "_store")[name] = value


def _record(result: StrainResult, frames: np.ndarray | None, position: str = "A4C", **kwargs) -> list:
    namespace = {
        "np": np,
        "tr": tr,
        "logging": __import__("logging"),
        "logger": __import__("logging").getLogger("strain-window-test"),
        "log_boundary_failure": log_boundary_failure,
        "StrainAnalysis": StrainAnalysis,
        "StrainStudy": StrainStudy,
        "StrainResult": StrainResult,
        "transmural_gradient_pp": transmural_gradient_pp,
        "_finite_float": _finite_float,
    }
    exec(_compile_show_result(), namespace)  # noqa: S102 - the subject under test
    log: list = []
    window = _Recorder(log, "self")
    store = object.__getattribute__(window, "_store")
    # Bind the real stage methods: they are the implementation, not collaborators.
    for stage in STAGES:
        if stage not in ("show_result", "_phase_provenance_parts"):
            store[stage] = namespace[stage].__get__(window)
    store = object.__getattribute__(window, "_store")
    for name in COLLABORATORS:
        store[name] = _Recorder(log, name)
    store["_position"] = position
    store["_study"] = _FakeStudy()
    window.isVisible = lambda: False
    window.show = lambda: log.append(("call", "self", "show"))
    window.raise_ = lambda: log.append(("call", "self", "raise_"))
    window.activateWindow = lambda: log.append(("call", "self", "activateWindow"))
    namespace["show_result"](window, result, frames=frames, **kwargs)
    return log


def _calls(log: list, tag: str) -> list[tuple]:
    return [entry for entry in log if entry[0] == "call" and entry[1] == tag]


def _bare_result(**overrides) -> StrainResult:
    base = dict(longitudinal=np.linspace(0.0, -20.0, 10), radial=np.zeros(10), gls=-20.0)
    base.update(overrides)
    return StrainResult(**base)


def test_the_meta_bar_carries_view_gls_qc_and_provenance() -> None:
    log = _record(_bare_result(tracking_quality_mean=0.87), frames=None)

    meta = _calls(log, "_meta_label")[0][3]

    # Localised through tr(), so assert against the same catalogue.
    assert f"{tr('strain.view_label')} A4C" in meta
    assert "GLS -20.0%" in meta
    assert tr("strain.qc_status_invalid") in meta  # honest QC marker, never a bare number
    assert "87%" in meta  # tracking fidelity
    assert "QC-META" in meta  # round-trip reasons
    assert "ED/ES 0/0" in meta  # phase provenance travels with its source


def test_the_a4c_panel_receives_the_frames_the_index_and_the_overlay() -> None:
    result = _bare_result()
    log = _record(result, frames=None)

    names = [entry[2] for entry in _calls(log, "_panel_a4c")]

    assert names == [
        "set_title_info",
        "set_hr",
        "set_frames",
        "set_frame",
        "set_tracked_overlay",
        "set_burned_ecg_strip",
        "set_ecg_visible",
    ]
    assert _calls(log, "_panel_a4c")[3][3] == "(1, 10)"  # display index is 1-based


def test_the_unmeasured_views_say_no_data() -> None:
    log = _record(_bare_result(), frames=None)

    assert _calls(log, "_panel_a2c")[0][3] == f"('{tr('strain.no_data')}',)"
    assert _calls(log, "_panel_dao")[0][3] == f"('{tr('strain.no_data')}',)"


def test_the_window_is_shown_and_raised_once_the_result_is_loaded() -> None:
    """The last three actions bring the window forward, exactly once."""
    log = _record(_bare_result(), frames=None)

    names = [entry[2] for entry in _calls(log, "self")]

    # isVisible() is a read, not a recorded call: the double returns False, so
    # show() runs before the window is raised.
    assert names[-3:] == ["show", "raise_", "activateWindow"]
    assert names.count("show") == 1 and names.count("raise_") == 1


def test_the_ecg_trace_carries_its_sample_rate_and_r_peaks() -> None:
    """A real ECG travels with the sampling frequency the panel needs to scale it."""
    from echo_personal_tool.domain.models.ecg import EcgLead, EcgWaveform, RPeakResult

    lead = EcgLead(
        name="II",
        samples=np.zeros(100),
        sampling_frequency=500.0,
        baseline=0,
        bits_stored=16,
    )
    waveform = EcgWaveform(leads=[lead], waveform_frequency=500.0, number_of_waveform_channels=1)
    r_peaks = RPeakResult(
        r_peak_indices=np.array([10, 60]),
        r_peak_times_ms=np.array([20.0, 120.0]),
        heart_rate_bpm=60.0,
        rr_intervals_ms=np.array([100.0]),
        confidence=0.9,
    )
    result = _bare_result(
        ecg_trace_for_display=np.zeros(100),
        ecg_waveform=waveform,
        r_peak_result=r_peaks,
        ed_index=3,
        es_index=7,
    )

    log = _record(result, frames=None)

    trace = [entry for entry in _calls(log, "_panel_a4c") if entry[2] == "show_ecg_trace"][0]
    # The recorded kwargs are a repr; assert on the text rather than evaluating it.
    assert "'ecg_sample_rate', 500.0" in trace[4]
    # The marker sits on ES (the strain curve names it) and ED is passed along.
    assert "'current_frame', 7" in trace[4]
    assert "'ed_frame', 3" in trace[4]
    assert "'es_frame', 7" in trace[4]
    assert "r_peak_times_ms" in trace[4]
    assert "20." in trace[4] and "120." in trace[4]
    assert ("call", "_panel_a4c", "set_ecg_visible", "(True,)", "[]") in log


def test_the_ecg_strip_is_hidden_when_the_clip_has_none() -> None:
    log = _record(_bare_result(), frames=None)

    assert ("call", "_panel_a4c", "set_ecg_visible", "(False,)", "[]") in log


def test_the_display_frame_is_the_ed_frame_when_the_cine_matches_the_trace() -> None:
    """With a full cine the ED frame is shown; a mismatch falls back to ES."""
    matching = _record(_bare_result(ed_index=3, es_index=7), frames=np.zeros((10, 20, 20, 3), dtype=np.uint8))
    # The frame count comes from the trace, the index from ED: 3 + 1 = 4.
    assert _calls(matching, "_panel_a4c")[3][3] == "(4, 10)"
    assert _calls(matching, "_panel_a4c")[2][4] == "[('index', 3)]"

    # A cine shorter than the strain trace cannot be the same clip: show ES.
    shorter = _record(_bare_result(ed_index=3, es_index=7), frames=np.zeros((5, 20, 20, 3), dtype=np.uint8))
    assert _calls(shorter, "_panel_a4c")[3][3] == "(8, 10)"
    assert _calls(shorter, "_panel_a4c")[2][4] == "[('index', 0)]"


def test_the_quality_gate_reads_the_kernel_counts() -> None:
    log = _record(_bare_result(kernels_accepted_count=5, kernels_total_count=6, kernels_rejected_count=1), frames=None)

    assert _calls(log, "_control")[0][2:] == ("update_quality", "(5, 6, 1)", "[]")


def test_the_heart_rate_reaches_the_summary_only_when_it_was_measured() -> None:
    measured = _record(_bare_result(heart_rate_bpm=72.0), frames=None)
    assert "'hr', 72.0" in _calls(measured, "_summary")[1][4]

    absent = _record(_bare_result(heart_rate_bpm=0.0), frames=None)
    assert "'hr', None" in _calls(absent, "_summary")[1][4]


def test_an_explicit_pixel_spacing_is_stored_as_floats() -> None:
    """The argument wins over the worker result (and a missing one leaves the default)."""
    log = _record(_bare_result(), frames=None, position="A4C", pixel_spacing_mm=(0.3, 0.4))

    spacings = [entry for entry in log if entry[0] == "set" and entry[2] == "_pixel_spacing_mm"]
    assert [entry[3] for entry in spacings][-1] == "(0.3, 0.4)"


def test_a_result_without_pixel_spacing_keeps_the_window_default() -> None:
    """StrainResult carries no ``pixel_spacing_mm``; the window must not crash on that."""
    log = _record(_bare_result(), frames=None, position="A4C")

    spacings = [entry for entry in log if entry[0] == "set" and entry[2] == "_pixel_spacing_mm"]
    assert spacings == []
