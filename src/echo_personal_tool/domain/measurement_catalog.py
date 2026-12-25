"""Measurement tool catalog: stable ids, RU/EN labels, units (TP-0, spec 2026-10-15 §5, §8.1).

Pure domain module (no Qt, no infrastructure).  It is the single source for:

* **Measurements** (:data:`MEASUREMENTS`) — the results a tool produces
  (``lv.lvedd``, ``av.vti`` …) with one-language labels (D-02), the physical
  quantity and the rounding rule.
* **Tools** (:data:`CATALOG`) — every button of the Measures menu with a
  stable id, its action payload, contexts, requirements and the
  ``legacy_ids`` used by the version-2 tool layout (``"<action>|<view>|…"``).
* **Sections** (:data:`SECTIONS`) — the built-in anatomical sections.

TP-0 PR-1 has **no visible change**: the panel still renders
``presentation/measures_menu._MENU``; the catalog mirrors it one-to-one and
``tests/unit/test_measurement_catalog.py`` keeps both in sync.  TP-1 switches
the labels of the panel, overlay, report text and PDF to this catalog.

Label rules (spec §5.1 with the user's Q-03 answers, 2026-10-16):

1. One label, one language — the interface language.  No bracketed
   translations.
2. EN — ASE 2025 abbreviations (Table 6 «Measurement dictionary»); entries not
   yet reconciled with the full table carry ``verified=False`` (TP-0 PR-3).
3. RU — Russian clinical abbreviations.  Latin is allowed only for the
   symbols and terms in :data:`RU_LATIN_ALLOWLIST`: wave/quantity symbols
   (E, A, e′, a′, s′, Vmax, Vps, Ved, dP/dt, Qp, Qs), the terms kept
   untranslated by decision Q-03 (DT, IVRT, VTI, DVI) and the proper names
   (TAPSE, PISA, GLS, GWI, GCW, GWW, GWE — the last four are the
   Myocardial Work indices, plan А.9).
4. Biplane in RU is «Биплан» (not «бипланово»).
5. Indexed values in RU take a lower-case «и» prefix: иКДО, иОЛП, иУО …
6. PASP in RU is «Сист. ДЛА».

Units (decisions Q-01/Q-02, 2026-10-16): linear dimensions are shown in
**mm** by default; TP-1 adds the switch «Линейные размеры: мм / см (ASE)».
Doppler velocities: **CW — m/s, PW and TDI — cm/s** (D-17).

ASE 2025 (TP-0 PR-3): the measurement dictionary of the reporting standard
lives in :mod:`echo_personal_tool.domain.ase_table6`; a measurement points at
its row through :attr:`MeasurementSpec.ase_row`, and the deviations of the
project from the table (mm instead of cm, cm/s instead of m/s) are listed
there with a reason — nothing deviates silently.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType

from echo_personal_tool.domain.ase_table6 import TABLE6_BY_ID as _TABLE6_BY_ID
from echo_personal_tool.domain.ase_table6 import Table6Row


def ase_table6_row(row_id: str | None) -> Table6Row | None:
    """Row of ASE 2025 Table 6 by id (``None`` when the row is unknown)."""
    if not row_id:
        return None
    return _TABLE6_BY_ID.get(row_id)


# ── Vocabulary ──────────────────────────────────────────────────────

LANGUAGES: tuple[str, ...] = ("ru", "en")

CTX_2D = "2d"
CTX_M = "m"
CTX_PW = "pw"
CTX_CW = "cw"
CTX_TDI = "tdi"
CTX_VESSEL = "vessel"
CTX_VESSEL_SPATIAL = "vessel_spatial"  # Explicit spatial override, not spectral vessel Doppler.
CONTEXTS: tuple[str, ...] = (CTX_2D, CTX_M, CTX_PW, CTX_CW, CTX_TDI, CTX_VESSEL, CTX_VESSEL_SPATIAL)
DOPPLER_CONTEXTS: frozenset[str] = frozenset({CTX_PW, CTX_CW, CTX_TDI})

REQ_SPATIAL = "spatial_calibration"
REQ_DOPPLER = "doppler_calibration"
REQ_MMODE = "mmode_calibration"
REQ_BSA = "bsa"
REQ_FRAME_TIMING = "frame_timing"  # cine loop with a known frame rate

FLAG_EXPERIMENTAL = "experimental"
FLAG_AI = "ai"  # ONNX inference; hidden in builds without AI segmentation
FLAG_SEQUENCE = "sequence"  # one tool, several results in a fixed order
FLAG_MULTIVIEW = "multiview"  # compares two clips
FLAG_CARDIAC = "cardiac"  # echocardiography only; hidden in every other study profile
# Organ ultrasound only (item 11): the «объём по трём измерениям» tool belongs to
# the abdominal, renal and thyroid studies, which list it explicitly.  A study
# without a tool list (echo, vessels) does not get the button.
FLAG_ORGAN_ONLY = "organ"


class ToolKind(str, Enum):
    """What the user does with the tool in the viewer."""

    DISTANCE = "distance"
    AREA = "area"
    VOLUME = "volume"
    PEAK = "peak"
    INTERVAL = "interval"
    TRACE = "trace"
    AUTO = "auto"
    INPUT = "input"
    ACTION = "action"  # command without a measurement of its own

    def __str__(self) -> str:
        return str(self.value)


class Quantity(str, Enum):
    """Physical quantity of a result; the display unit follows from it."""

    LENGTH = "length"  # chamber / wall / vessel dimension — mm or cm (Q-01)
    ORIFICE = "orifice"  # diameter used in area formulas (LVOT, RVOT, MV) — cm
    PISA_RADIUS = "pisa_radius"  # cm
    VTI = "vti"  # cm
    VELOCITY = "velocity"  # CW m/s, PW/TDI cm/s (Q-02 / D-17)
    TIME = "time"  # ms
    AREA = "area"  # cm²
    VOLUME = "volume"  # mL
    MASS = "mass"  # g
    BSA = "bsa"  # m²
    INDEXED_LENGTH = "indexed_length"  # mm/m²
    INDEXED_VOLUME = "indexed_volume"  # mL/m²
    INDEXED_MASS = "indexed_mass"  # g/m²
    INDEXED_AREA = "indexed_area"  # cm²/m²
    PRESSURE = "pressure"  # mmHg
    PRESSURE_RATE = "pressure_rate"  # mmHg/s
    RATE = "rate"  # bpm
    RATIO = "ratio"  # dimensionless
    PERCENT = "percent"  # %

    def __str__(self) -> str:
        return str(self.value)


# Q-01 (2026-10-16): linear dimensions in mm by default; "cm" is the ASE
# option of the TP-1 switch «Линейные размеры: мм / см (ASE)».
LINEAR_UNIT_MM = "mm"
LINEAR_UNIT_CM = "cm"
LINEAR_UNIT_OPTIONS: tuple[str, ...] = (LINEAR_UNIT_MM, LINEAR_UNIT_CM)
DEFAULT_LINEAR_UNIT = LINEAR_UNIT_MM

_FIXED_UNITS: Mapping[Quantity, str] = MappingProxyType(
    {
        Quantity.ORIFICE: "cm",
        Quantity.PISA_RADIUS: "cm",
        Quantity.VTI: "cm",
        Quantity.TIME: "ms",
        Quantity.AREA: "cm²",
        Quantity.VOLUME: "mL",
        Quantity.MASS: "g",
        Quantity.BSA: "m²",
        Quantity.INDEXED_LENGTH: "mm/m²",
        Quantity.INDEXED_VOLUME: "mL/m²",
        Quantity.INDEXED_MASS: "g/m²",
        Quantity.INDEXED_AREA: "cm²/m²",
        Quantity.PRESSURE: "mmHg",
        Quantity.PRESSURE_RATE: "mmHg/s",
        Quantity.RATE: "bpm",
        Quantity.RATIO: "",
        Quantity.PERCENT: "%",
    }
)


def velocity_unit_for_mode(mode: str | None) -> str:
    """Q-02 / D-17: CW in m/s; PW and TDI in cm/s (unknown → cm/s)."""
    return "m/s" if (mode or "").strip().lower() == CTX_CW else "cm/s"


def display_unit(
    quantity: Quantity,
    *,
    linear_unit: str = DEFAULT_LINEAR_UNIT,
    doppler_mode: str | None = None,
) -> str:
    """Display unit of a quantity under the user's unit settings."""
    if quantity is Quantity.LENGTH:
        if linear_unit not in LINEAR_UNIT_OPTIONS:
            raise ValueError(f"unknown linear unit: {linear_unit!r}")
        return linear_unit
    if quantity is Quantity.VELOCITY:
        return velocity_unit_for_mode(doppler_mode)
    return _FIXED_UNITS[quantity]


# ── Records ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Label:
    """Short label for rows/overlay and full name for tooltips and the report."""

    short: str
    full: str


@dataclass(frozen=True)
class ActionPayload:
    """What the panel emits today for a tool (mirrors ``_MenuButton``).

    ``action`` is the ``MeasurementAction`` value (``None`` for buttons that
    only set a caliper/Doppler label).  :attr:`legacy_id` reproduces
    ``_MenuButton.tool_id`` — the id stored in tool layout v2.
    """

    action: str | None = None
    view: str = "A4C"
    phase: str = "ED"
    caliper_label: str = ""
    doppler_peak: str = ""
    doppler_interval: str = ""
    doppler_trace: str = ""
    vessel: bool = False

    @property
    def legacy_id(self) -> str:
        return "|".join(
            (
                str(self.action),
                self.view,
                self.phase,
                self.caliper_label,
                self.doppler_peak,
                self.doppler_interval,
                self.doppler_trace,
            )
        )


@dataclass(frozen=True)
class MeasurementSpec:
    """One result: labels, quantity, rounding and the ASE reference."""

    id: str
    labels: Mapping[str, Label]
    quantity: Quantity
    decimals: int
    doppler_mode: str | None = None  # expected mode of a velocity (cw/pw/tdi)
    ase_ref: str | None = None  # "Table 6", "Table 2", "ASE 2025 DD" …
    ase_row: str | None = None  # row of ASE 2025 Table 6 (see ase_table6)
    verified: bool = False  # reconciled with the ASE source
    synonyms: tuple[str, ...] = ()
    indexed: bool = False

    def label(self, language: str) -> Label:
        return self.labels[_language(language)]

    def unit(self, *, linear_unit: str = DEFAULT_LINEAR_UNIT, doppler_mode: str | None = None) -> str:
        return display_unit(self.quantity, linear_unit=linear_unit, doppler_mode=doppler_mode or self.doppler_mode)

    def decimals_for(self, unit: str) -> int:
        """Rounding for the shown unit (linear: mm → base, cm → base+1; m/s → as in ASE)."""
        if self.quantity is Quantity.LENGTH:
            return self.decimals if unit in ("", LINEAR_UNIT_MM, "px") else self.decimals + 1
        if self.quantity is Quantity.ORIFICE:
            return max(0, self.decimals - 1) if unit in (LINEAR_UNIT_MM, "px") else self.decimals
        if self.quantity is Quantity.VELOCITY:
            native = velocity_unit_for_mode(self.doppler_mode)
            if unit in ("", native):
                return self.decimals
            if native == "cm/s" and unit == "m/s":
                row = ase_table6_row(self.ase_row)
                if row is not None and row.unit == "m/s":
                    return row.decimals + self.decimals
                return 2 if self.decimals <= 1 else self.decimals + 1
            if native == "m/s" and unit == "cm/s":
                return max(0, self.decimals - 1)
        return self.decimals


def ase_mode_unit(spec: MeasurementSpec) -> str:
    """Unit of a measurement in the «ASE» mode (TP-0 PR-3).

    The mode of the ASE 2025 table: linear dimensions in **cm** (the project
    shows mm by default — D-12), CW velocities in **m/s**, PW and TDI in
    **cm/s** (D-05/D-17).  Used by the reconciliation test: the ASE row of a
    measurement must match this unit, unless the deviation is documented in
    ``ase_table6.ASE_UNIT_DEVIATIONS``.
    """
    if spec.quantity is Quantity.LENGTH:
        return LINEAR_UNIT_CM
    if spec.quantity is Quantity.VELOCITY:
        return velocity_unit_for_mode(spec.doppler_mode)
    return display_unit(spec.quantity, linear_unit=LINEAR_UNIT_CM, doppler_mode=spec.doppler_mode)


@dataclass(frozen=True)
class ToolSpec:
    """Catalog entry of one tool (spec §8.1)."""

    id: str
    kind: ToolKind
    labels: Mapping[str, Label]
    section: str
    payload: ActionPayload
    contexts: frozenset[str]
    result_keys: tuple[str, ...] = ()
    synonyms: tuple[str, ...] = ()
    requires: frozenset[str] = frozenset()
    flags: frozenset[str] = frozenset()
    default_key: str | None = None
    label_key: str = ""  # current locale key (menu.*), until TP-1
    reference_id: str | None = None
    legacy_ids: tuple[str, ...] = field(default=())

    def label(self, language: str) -> Label:
        return self.labels[_language(language)]

    @property
    def legacy_id(self) -> str:
        return self.payload.legacy_id


@dataclass(frozen=True)
class SectionSpec:
    id: str
    legacy_key: str  # group key of _MENU / layout v2
    labels: Mapping[str, Label]
    flags: frozenset[str] = frozenset()

    def label(self, language: str) -> Label:
        return self.labels[_language(language)]


def _language(language: str) -> str:
    code = (language or "").strip().lower()[:2]
    return code if code in LANGUAGES else "en"


def _labels(ru: tuple[str, str] | str, en: tuple[str, str] | str) -> Mapping[str, Label]:
    ru_short, ru_full = (ru, ru) if isinstance(ru, str) else ru
    en_short, en_full = (en, en) if isinstance(en, str) else en
    return MappingProxyType({"ru": Label(ru_short, ru_full), "en": Label(en_short, en_full)})


# ── Label validation (A-12) ─────────────────────────────────────────

# Latin tokens allowed in Russian labels: symbols of quantities and waves, and
# the abbreviations kept in English by decision Q-03 (DT, IVRT, VTI, DVI).
# TAPSE, PISA, GLS, GWI/GCW/GWW/GWE are international names used as proper
# names (spec §5.2, "как «метод Симпсона»"); listed separately so they can be
# revisited. Myocardial Work indices (plan А.9) follow GLS: the vendor world
# writes GWI/GCW/GWW/GWE, translating them would hide the search terms.
RU_SYMBOLS: frozenset[str] = frozenset({"E", "A", "e′", "a′", "s′", "Vmax", "Vps", "Ved", "dP/dt", "Qp", "Qs", "RR"})
RU_UNTRANSLATED_TERMS: frozenset[str] = frozenset({"DT", "IVRT", "VTI", "DVI"})
#: Proper names kept in Latin: TAPSE/PISA/GLS and the Myocardial Work indices
#: (GWI/GCW/GWW/GWE, plan А.9) plus the LA strain phases (LASr/LAScd/LASct,
#: plan А.6), the RV free-wall abbreviation (RV, plan А.7) and the wall-motion
#: score index (WMSI, plan А.11) — the write-in and the report both use these
#: exact abbreviations, translating them would hide the search terms.
RU_PROPER_NAMES: frozenset[str] = frozenset(
    {"TAPSE", "PISA", "GLS", "GWI", "GCW", "GWW", "GWE", "LASr", "LAScd", "LASct", "RV", "WMSI"}
)
RU_LATIN_ALLOWLIST: frozenset[str] = RU_SYMBOLS | RU_UNTRANSLATED_TERMS | RU_PROPER_NAMES

# A Latin "word" in a Russian label: letters plus the prime (e′).  "dP/dt" and
# "Δt" are cut out first; other slashes separate symbols ("E/A", "E/e′").
_LATIN_TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z′]*")
_RU_COMPOUND_SYMBOLS: tuple[str, ...] = ("dP/dt", "Δt")
_CYRILLIC_RE = re.compile(r"[\u0400-\u04FF]")


def ru_label_violations(text: str) -> list[str]:
    """Latin tokens of a Russian label that are not in the allowlist."""
    for symbol in _RU_COMPOUND_SYMBOLS:
        text = text.replace(symbol, " ")
    return [token for token in _LATIN_TOKEN_RE.findall(text) if token not in RU_LATIN_ALLOWLIST]


def en_label_violations(text: str) -> list[str]:
    """Cyrillic characters in an English label."""
    return _CYRILLIC_RE.findall(text)


# ── Measurements ────────────────────────────────────────────────────

_T6 = "Table 6"
_T2 = "Table 2"
_DIAS = "ASE 2025 Diastolic"
_RIGHT = "ASE 2025 Right Heart"
_AS2017 = "ASE 2017 AS"
_MS2017 = "ASE 2017 MS"
_AR2017 = "ASE 2017 AR"
_MR2017 = "ASE 2017 MR/TR"
_CH2015 = "ASE 2015 Chambers"


def _m(
    mid: str,
    ru: tuple[str, str],
    en: tuple[str, str],
    quantity: Quantity,
    decimals: int,
    *,
    mode: str | None = None,
    ase: str | None = None,
    ase_row: str | None = None,
    verified: bool = False,
    synonyms: tuple[str, ...] = (),
    indexed: bool = False,
) -> MeasurementSpec:
    return MeasurementSpec(
        id=mid,
        labels=_labels(ru, en),
        quantity=quantity,
        decimals=decimals,
        doppler_mode=mode,
        ase_ref=ase,
        ase_row=ase_row,
        verified=verified,
        synonyms=synonyms,
        indexed=indexed,
    )


# Pressure gradients are shown to tenths (user request, 0.1 mmHg): the
# ultrasound machine prints «71.03 / 44.23 mmHg», and a rounded «71 / 44»
# hides the value the physician compares with the device.  Listed in
# ``ase_table6.ASE_FINER_DECIMALS`` — the app never rounds *coarser* than ASE,
# here it deliberately rounds finer.
_GRAD = 1

_LEN, _ORI, _PIS, _VTI, _VEL, _TIM = (
    Quantity.LENGTH,
    Quantity.ORIFICE,
    Quantity.PISA_RADIUS,
    Quantity.VTI,
    Quantity.VELOCITY,
    Quantity.TIME,
)

_MEASUREMENT_LIST: tuple[MeasurementSpec, ...] = (
    # ── Regurgitation (vena contracta, AR jet vs LVOT) ──
    # The VC calipers follow ASE Table 6 (cm, one decimal); the AR jet comparison
    # tools store the jet first and the LVOT second, and the ratio is directed.
    _m("mr.vc", ("ШК МР", "Ширина шейки митральной регургитации"), ("MR VC", "Mitral regurgitation vena contracta width"), _ORI, 1, ase=_T6, ase_row="mr.vc", verified=True, synonyms=("MR VC", "vena contracta МР", "ШК МР")),
    _m("ar.vc", ("ШК АР", "Ширина шейки аортальной регургитации"), ("AR VC", "Aortic regurgitation vena contracta width"), _ORI, 1, ase=_T6, ase_row="ar.vc", verified=True, synonyms=("AR VC", "vena contracta АР", "ШК АР")),
    _m("ar.jet_d1", ("Ширина струи АР", "Ширина струи аортальной регургитации"), ("AR jet width", "Aortic regurgitation jet width"), _LEN, 1),
    _m("ar.jet_s1", ("Площадь струи АР", "Площадь струи аортальной регургитации"), ("AR jet area", "Aortic regurgitation jet area"), Quantity.AREA, 2),
    _m("lvot.s", ("Площадь ВТЛЖ", "Площадь поперечного сечения выносящего тракта ЛЖ"), ("LVOT area", "LVOT cross-sectional area"), Quantity.AREA, 2),
    _m("ar.jet_d_ratio", ("Струя АР/ВТЛЖ", "Отношение ширины струи аортальной регургитации к ширине ВТЛЖ"), ("AR jet/LVOT width", "AR jet width as a percentage of the LVOT width"), Quantity.PERCENT, 0),
    _m("ar.jet_s_ratio", ("Площадь АР/ВТЛЖ", "Отношение площади струи аортальной регургитации к площади ВТЛЖ"), ("AR jet/LVOT area", "AR jet area as a percentage of the LVOT area"), Quantity.PERCENT, 0),
    _m("pr.vc", ("ШК ЛР", "Ширина шейки пульмональной регургитации"), ("PR VC", "Pulmonary regurgitation vena contracta width"), _ORI, 1, synonyms=("PR VC", "vena contracta ЛР", "ШК ЛР")),
    _m("ar.reversal_edv", ("Реверс в аорте: конечно-диастолическая скорость", "Реверс в аорте: конечно-диастолическая скорость"), ("AR Reversal EDV", "Aortic flow reversal, end-diastolic velocity"), _VEL, 1, mode=CTX_PW, synonyms=("AR Reversal EDV",)),
    _m("mr.pv_s_reversal", ("Систолический реверс в лёгочной вене", "Систолический реверс в лёгочной вене"), ("MR PV S Reversal", "Pulmonary vein systolic reversal"), _VEL, 1, mode=CTX_PW, synonyms=("MR PV S Reversal",)),
    _m("tr.hv_s_reversal", ("Систолический реверс в печёночной вене", "Систолический реверс в печёночной вене"), ("TR HV S Reversal", "Hepatic vein systolic reversal"), _VEL, 1, mode=CTX_PW, synonyms=("TR HV S Reversal",)),
    _m("pr.pa_d_reversal", ("Диастолический реверс в ветви ЛА", "Диастолический реверс в ветви ЛА"), ("PR PA D Reversal", "PA branch diastolic reversal"), _VEL, 1, mode=CTX_PW, synonyms=("PR PA D Reversal",)),
    _m("tr.pisa_r", ("Радиус PISA ТР", "Радиус PISA трикуспидальной регургитации"), ("PISA TR", "TR PISA radius"), _PIS, 1, synonyms=("PISA TR", "TR PISA radius")),
    _m("pr.jet_width", ("Ширина струи ЛР", "Ширина струи лёгочной регургитации"), ("PR Jet Width", "Pulmonary regurgitation jet width"), _ORI, 1, synonyms=("PR Jet Width",)),
    _m("pr.annulus_width", ("Ширина кольца ЛК", "Ширина кольца лёгочного клапана для ЛР"), ("PR Annulus Width", "Pulmonary annulus width for PR"), _ORI, 1, synonyms=("PR Annulus Width", "Pulmonary annulus width (PR)", "Ширина кольца ЛК (ЛР)")),
    _m("tr.vc", ("ШК ТР", "Ширина шейки трикуспидальной регургитации"), ("TR VC", "Tricuspid regurgitation vena contracta width"), _ORI, 1, synonyms=("TR VC", "vena contracta ТР", "ШК ТР")),
    # ── LV linear (protocol «ЛЖ линейно») ──
    _m("lv.ivsd", ("МЖП", "Толщина межжелудочковой перегородки в диастолу"),
       ("IVSD", "Interventricular septal thickness in diastole"), _LEN, 0, ase=_T6, ase_row='lv.ivsd', verified=True, synonyms=("IVSd", "ivs", "межжелудочковая перегородка")),
    _m("lv.lvedd", ("КДР ЛЖ", "Конечно-диастолический размер ЛЖ"),
       ("LVEDD", "LV end-diastolic dimension"), _LEN, 0, ase=_T6, ase_row='lv.lvedd', verified=True, synonyms=("LVIDd", "LVEDD", "lvedd", "edd", "кдр")),
    _m("lv.lvpwd", ("ЗСЛЖ", "Толщина задней стенки ЛЖ в диастолу"),
       ("LVPWD", "LV posterior wall thickness in diastole"), _LEN, 0, ase=_T6, ase_row='lv.lvpwd', verified=True, synonyms=("LVPWd", "pw", "задняя стенка")),
    _m("lv.lvesd", ("КСР ЛЖ", "Конечно-систолический размер ЛЖ"),
       ("LVESD", "LV end-systolic dimension"), _LEN, 0, ase=_T6, ase_row='lv.lvesd', verified=True, synonyms=("LVIDs", "LVESD", "lvesd", "esd", "кср")),
    _m("lv.rwt", ("ОТС", "Относительная толщина стенок ЛЖ"), ("RWT", "Relative wall thickness"),
       Quantity.RATIO, 2, ase=_T6, ase_row='lv.rwt', verified=True),
    _m("lv.mass", ("ММЛЖ", "Масса миокарда ЛЖ"), ("LV mass", "LV mass"), Quantity.MASS, 0, ase=_CH2015, verified=True, synonyms=("LVM", "lvm")),
    _m("lv.mass_i", ("иММЛЖ", "Индекс массы миокарда ЛЖ"), ("LVMi", "LV mass index"),
       Quantity.INDEXED_MASS, 0, ase=_CH2015, verified=True, synonyms=("LVMI", "иммлж", "ИММЛЖ"), indexed=True),
    _m("lv.fs", ("ФУ", "Фракция укорочения ЛЖ"), ("LV FS", "Fractional shortening"), Quantity.PERCENT, 0, ase=_T6, ase_row='lv.fs', verified=True, synonyms=('FS',)),
    _m("lv.ef_teich", ("ФВ ЛЖ по Тейхольцу", "Фракция выброса ЛЖ по Тейхольцу"),
       ("LVEF Teichholz", "LV ejection fraction (Teichholz)"), Quantity.PERCENT, 0),
    _m("lv.edv_teich", ("КДО ЛЖ (Тейхольц)", "Конечно-диастолический объём ЛЖ по Тейхольцу"),
       ("LV EDV (Teichholz)", "LV end-diastolic volume (Teichholz)"), Quantity.VOLUME, 0, synonyms=("КДО ЛЖ (T)", "LV EDV (T)")),
    _m("lv.esv_teich", ("КСО ЛЖ (Тейхольц)", "Конечно-систолический объём ЛЖ по Тейхольцу"),
       ("LV ESV (Teichholz)", "LV end-systolic volume (Teichholz)"), Quantity.VOLUME, 0, synonyms=("КСО ЛЖ (T)", "LV ESV (T)")),
    _m("lv.gls_a4c", ("GLS ЛЖ · 4-кам.", "Глобальная продольная деформация ЛЖ, 4-камерная позиция"),
       ("LV GLS A4C", "LV global longitudinal strain, apical 4-chamber"), Quantity.PERCENT, 1, synonyms=("GLS A4C", "ГлобПродДеф 4C")),
    _m("lv.gls_a2c", ("GLS ЛЖ · 2-кам.", "Глобальная продольная деформация ЛЖ, 2-камерная позиция"),
       ("LV GLS A2C", "LV global longitudinal strain, apical 2-chamber"), Quantity.PERCENT, 1, synonyms=("GLS A2C", "ГлобПродДеф 2C")),
    _m("lv.gls_a3c", ("GLS ЛЖ · 3-кам.", "Глобальная продольная деформация ЛЖ, 3-камерная позиция"),
       ("LV GLS A3C", "LV global longitudinal strain, apical 3-chamber"), Quantity.PERCENT, 1, synonyms=("GLS A3C", "ГлобПродДеф 3C")),
    # ── Simpson (protocol «Симпсон Биплан») ──
    _m("lv.edv_a4c", ("КДО · 4-кам.", "Конечно-диастолический объём ЛЖ, 4-камерная позиция"),
       ("LVEDV A4C", "LV end-diastolic volume, apical 4-chamber"), Quantity.VOLUME, 0, ase=_T6, ase_row='lv.lvedv', verified=True, synonyms=("Simpson 4C EDV", "Simpson 4C КДО", "edv 4c", "кдо 4")),
    _m("lv.esv_a4c", ("КСО · 4-кам.", "Конечно-систолический объём ЛЖ, 4-камерная позиция"),
       ("LVESV A4C", "LV end-systolic volume, apical 4-chamber"), Quantity.VOLUME, 0, ase=_T6, ase_row='lv.lvesv', verified=True, synonyms=("Simpson 4C ESV", "Simpson 4C КСО", "esv 4c", "ксо 4")),
    _m("lv.edv_a2c", ("КДО · 2-кам.", "Конечно-диастолический объём ЛЖ, 2-камерная позиция"),
       ("LVEDV A2C", "LV end-diastolic volume, apical 2-chamber"), Quantity.VOLUME, 0, ase=_T6, ase_row='lv.lvedv', verified=True, synonyms=("Simpson 2C EDV", "Simpson 2C КДО", "edv 2c", "кдо 2")),
    _m("lv.esv_a2c", ("КСО · 2-кам.", "Конечно-систолический объём ЛЖ, 2-камерная позиция"),
       ("LVESV A2C", "LV end-systolic volume, apical 2-chamber"), Quantity.VOLUME, 0, ase=_T6, ase_row='lv.lvesv', verified=True, synonyms=("Simpson 2C ESV", "Simpson 2C КСО", "esv 2c", "ксо 2")),
    _m("lv.edv_bp", ("КДО ЛЖ Биплан", "Конечно-диастолический объём ЛЖ, метод дисков Биплан"),
       ("LVEDV (biplane)", "LV end-diastolic volume, biplane method of disks"), Quantity.VOLUME, 0, ase=_T6, ase_row='lv.lvedv', verified=True, synonyms=("edv", "кдо", "simpson", "симпсон")),
    _m("lv.esv_bp", ("КСО ЛЖ Биплан", "Конечно-систолический объём ЛЖ, метод дисков Биплан"),
       ("LVESV (biplane)", "LV end-systolic volume, biplane method of disks"), Quantity.VOLUME, 0, ase=_T6, ase_row='lv.lvesv', verified=True, synonyms=("esv", "ксо")),
    _m("lv.ef_bp", ("ФВ ЛЖ Биплан", "Фракция выброса ЛЖ, метод дисков Биплан"),
       ("LV EF (biplane)", "LV ejection fraction, biplane method of disks"), Quantity.PERCENT, 0, ase=_T6, ase_row='lv.ef', verified=True, synonyms=('ef', 'lvef', 'фв', 'LVEF', 'LV EF')),
    _m("lv.edvi", ("иКДО", "Индекс конечно-диастолического объёма ЛЖ"),
       ("LVEDVi", "LV end-diastolic volume index"), Quantity.INDEXED_VOLUME, 0, ase=_T6, ase_row='lv.lvedvi', verified=True, synonyms=("EDVi", "ИКДО"), indexed=True),
    _m("lv.edvi_a4c", ("иКДО · 4-кам.", "Индекс конечно-диастолического объёма ЛЖ, 4-камерная позиция"),
       ("LVEDVi A4C", "LV end-diastolic volume index, apical 4-chamber"), Quantity.INDEXED_VOLUME, 0,
       synonyms=("EDVi 4C", "LVEDVi A4C"), indexed=True),
    _m("lv.edvi_a2c", ("иКДО · 2-кам.", "Индекс конечно-диастолического объёма ЛЖ, 2-камерная позиция"),
       ("LVEDVi A2C", "LV end-diastolic volume index, apical 2-chamber"), Quantity.INDEXED_VOLUME, 0,
       synonyms=("EDVi 2C", "LVEDVi A2C"), indexed=True),
    _m("lv.edvi_bp", ("иКДО Биплан", "Индекс конечно-диастолического объёма ЛЖ, метод дисков Биплан"),
       ("LVEDVi (biplane)", "LV end-diastolic volume index, biplane"), Quantity.INDEXED_VOLUME, 0,
       synonyms=("EDVi BP", "EDVi Bi"), indexed=True),
    _m("lv.esvi", ("иКСО", "Индекс конечно-систолического объёма ЛЖ"),
       ("LVESVi", "LV end-systolic volume index"), Quantity.INDEXED_VOLUME, 0, ase=_T6, ase_row='lv.lvesvi', verified=True, synonyms=("ESVi", "ИКСО"), indexed=True),
    _m("lv.esvi_a4c", ("иКСО · 4-кам.", "Индекс конечно-систолического объёма ЛЖ, 4-камерная позиция"),
       ("LVESVi A4C", "LV end-systolic volume index, apical 4-chamber"), Quantity.INDEXED_VOLUME, 0,
       synonyms=("ESVi 4C", "LVESVi A4C"), indexed=True),
    _m("lv.esvi_a2c", ("иКСО · 2-кам.", "Индекс конечно-систолического объёма ЛЖ, 2-камерная позиция"),
       ("LVESVi A2C", "LV end-systolic volume index, apical 2-chamber"), Quantity.INDEXED_VOLUME, 0,
       synonyms=("ESVi 2C", "LVESVi A2C"), indexed=True),
    _m("lv.esvi_bp", ("иКСО Биплан", "Индекс конечно-систолического объёма ЛЖ, метод дисков Биплан"),
       ("LVESVi (biplane)", "LV end-systolic volume index, biplane"), Quantity.INDEXED_VOLUME, 0,
       synonyms=("ESVi BP", "ESVi Bi"), indexed=True),
    _m("lv.sv", ("УО", "Ударный объём"), ("LV SV", "Stroke volume"), Quantity.VOLUME, 0, ase=_T6, ase_row='lv.sv', verified=True, synonyms=('SV',)),
    _m("lv.svi", ("иУО", "Индекс ударного объёма"), ("LV SVi", "Stroke volume index"), Quantity.INDEXED_VOLUME, 0, ase=_T6, ase_row='lv.svi', verified=True, synonyms=('ИУО', 'SVi'), indexed=True),
    # ── LA (protocol «Объём ЛП») ──
    _m("la.lav_a4c", ("ОЛП · 4-кам.", "Объём ЛП, 4-камерная позиция"), ("LAV A4C", "LA volume, apical 4-chamber"),
       Quantity.VOLUME, 0, ase=_T6, ase_row='la.vol', verified=True, synonyms=("LAV 4C", "ОЛП 4C", "lav")),
    _m("la.lav_a2c", ("ОЛП · 2-кам.", "Объём ЛП, 2-камерная позиция"), ("LAV A2C", "LA volume, apical 2-chamber"),
       Quantity.VOLUME, 0, ase=_T6, ase_row='la.vol', verified=True, synonyms=("LAV 2C", "ОЛП 2C")),
    _m("la.lav_bp", ("ОЛП Биплан", "Объём ЛП, метод дисков Биплан"), ("LAV (biplane)", "LA volume, biplane"),
       Quantity.VOLUME, 0, ase=_T6, ase_row='la.vol', verified=True),
    _m("la.lavi", ("иОЛП", "Индекс объёма ЛП"), ("LAVi", "LA volume index"), Quantity.INDEXED_VOLUME, 0, ase=_T6, ase_row='la.voli', verified=True, synonyms=("LAVI", "ИОЛП"), indexed=True),
    _m("la.lavi_a4c", ("иОЛП · 4-кам.", "Индекс объёма ЛП, 4-камерная позиция"),
       ("LAVi A4C", "LA volume index, apical 4-chamber"), Quantity.INDEXED_VOLUME, 0, synonyms=("LAVi 4C",), indexed=True),
    _m("la.lavi_bp", ("иОЛП Биплан", "Индекс объёма ЛП, метод дисков Биплан"),
       ("LAVi (biplane)", "LA volume index, biplane"), Quantity.INDEXED_VOLUME, 0, synonyms=("LAVi BP", "LAVi Bi"), indexed=True),
    _m("la.area", ("Площадь ЛП", "Площадь левого предсердия"), ("LA area", "Left atrial area"), Quantity.AREA, 2,
       synonyms=("S ЛП", "S LA", "LA area 4C")),
    _m("la.ap", ("ЛП ПЗР", "Переднезадний размер ЛП"), ("LA AP", "LA anteroposterior dimension"), _LEN, 0, ase=_T6, ase_row='la.ap', verified=True, synonyms=("LA", "лп")),
    # ── Aorta ──
    _m("av.d", ("АК", "Диаметр аортального клапана"), ("AV diam", "Aortic valve diameter"), _LEN, 0, ase=_AS2017, verified=True, synonyms=("AV",)),
    _m("ao.annulus", ("Кольцо АК", "Диаметр фиброзного кольца аортального клапана"),
       ("AoVAd", "Aortic annulus diameter"), _LEN, 0, ase=_T6, ase_row='aov.annulus_d', verified=True, synonyms=('Annulus', 'кольцо', 'Ao annulus', 'AoV annulus')),
    _m("ao.sinus", ("Синусы аорты", "Диаметр аорты на уровне синусов Вальсальвы"),
       ("AoSoV", "Sinus of Valsalva diameter"), _LEN, 0, ase=_T6, ase_row='ao.sov', verified=True, synonyms=('Ao Sinus', 'синус аорты', 'SoV')),
    _m("ao.stj", ("СТС", "Диаметр аорты на уровне синотубулярного соединения"),
       ("AoSTJ", "Sinotubular junction diameter"), _LEN, 0, ase=_T6, ase_row='ao.stj', verified=True, synonyms=('Ao Junction', 'переход', 'STJ')),
    _m("ao.asc", ("Восх. аорта", "Диаметр проксимального отдела восходящей аорты"),
       ("AoAsc", "Proximal ascending aorta diameter"), _LEN, 0, ase=_T6, ase_row='ao.asc', verified=True, synonyms=('Prox Ao', 'восходящая', 'Asc Ao')),
    # ── RA ──
    _m("ra.d", ("ПП", "Размер правого предсердия"), ("RA minor", "RA minor-axis dimension"), _LEN, 0, ase=_T6, ase_row='ra.minor', verified=True, synonyms=('RA',)),
    _m("ra.vol", ("ОПП", "Объём правого предсердия"), ("RAV", "RA volume"), Quantity.VOLUME, 0, ase=_T6, ase_row='ra.vol', verified=True, synonyms=("RAV",)),
    _m("ra.ravi", ("иОПП", "Индекс объёма правого предсердия"), ("RAVi", "RA volume index"), Quantity.INDEXED_VOLUME, 0,
       synonyms=("RAVi", "RA index"), indexed=True),
    _m("ra.area", ("Площадь ПП", "Площадь правого предсердия"), ("RA area", "Right atrial area"), Quantity.AREA, 2,
       synonyms=("S ПП", "S RA")),
    _m("ra.rap", ("ДПП", "Давление в правом предсердии"), ("RAP", "Right atrial pressure"), Quantity.PRESSURE, 0, ase=_T6, ase_row='ra.rap', verified=True),
    _m("ivc.d", ("НПВ", "Диаметр нижней полой вены"), ("IVC", "Inferior vena cava diameter"), _LEN, 0,
       ase=_RIGHT, verified=True, synonyms=("IVC",)),
    _m("ivc.d_exp", ("НПВ выдох", "Диаметр НПВ на выдохе"), ("IVC exp", "IVC diameter at expiration"), _LEN, 0,
       ase=_RIGHT, verified=True),
    _m("ivc.d_insp", ("НПВ вдох", "Диаметр НПВ на вдохе"), ("IVC insp", "IVC diameter at inspiration"), _LEN, 0,
       ase=_RIGHT, verified=True),
    # ── RV ──
    _m("rv.rvot_prox", ("ВТПЖ", "Проксимальный диаметр выносящего тракта ПЖ"),
       ("RVOTd", "Proximal RVOT diameter"), _LEN, 0, ase=_T6, ase_row='rv.rvotd', verified=True, synonyms=('RVOT', 'RVOT prox')),
    _m("rv.basal", ("ПЖ базальный", "Базальный диаметр ПЖ"), ("RV basal", "RV basal diameter"), _LEN, 0, ase=_T6, ase_row='rv.basal', verified=True, synonyms=('RV Basal', 'RVD1', 'RVD basal')),
    _m("rv.mid", ("ПЖ средний", "Средний диаметр ПЖ"), ("RVD mid", "RV mid-cavity diameter"), _LEN, 0,
       synonyms=("RV Mid", "RVD2")),
    _m("rv.tapse", ("TAPSE", "Систолическая экскурсия кольца трикуспидального клапана"),
       ("TAPSE", "Tricuspid annular plane systolic excursion"), _LEN, 0, ase=_T6, ase_row='rv.tapse', verified=True),
    _m("rv.s_prime", ("s′ ПЖ", "Систолическая скорость кольца ТК (тканевой допплер)"),
       ("RV TDI s′", "Tricuspid annular systolic velocity (TDI)"), _VEL, 1, mode=CTX_TDI, ase=_T6, ase_row='rv.tdi_s_prime', verified=True, synonyms=("s' RV", "s' ПЖ", "S'", 'RV s′')),
    _m("rv.fac", ("ФИП ПЖ", "Фракционное изменение площади ПЖ"), ("RV FAC", "RV fractional area change"),
       Quantity.PERCENT, 0, ase=_T6, ase_row='rv.fac', verified=True, synonyms=("FAC", "FAC ПЖ")),
    _m("rv.rvsp", ("Сист. ДПЖ", "Систолическое давление в ПЖ"), ("RVSP", "RV systolic pressure"),
       Quantity.PRESSURE, 0, ase=_T6, ase_row='rv.rvsp', verified=True, synonyms=("СДПЖ",)),
    # ── Mitral inflow / diastolic function ──
    _m("mv.e", ("E", "Пиковая скорость волны E митрального потока"), ("MV E", "Mitral inflow E-wave velocity"), _VEL, 0, mode=CTX_PW, ase=_T6, ase_row='mv.e', verified=True, synonyms=('Peak E', 'пик e', 'E')),
    _m("mv.a", ("A", "Пиковая скорость волны A митрального потока"), ("MV A", "Mitral inflow A-wave velocity"), _VEL, 0, mode=CTX_PW, ase=_T6, ase_row='mv.a', verified=True, synonyms=('Peak A', 'пик a', 'A')),
    _m("mv.ea", ("E/A", "Отношение E/A"), ("MV E/A", "E/A ratio"), Quantity.RATIO,1, ase=_T6, ase_row='mv.ea', verified=True, synonyms=('MV E/A', 'E/A')),
    _m("mv.dt", ("DT", "Время замедления волны E"), ("DT", "E-wave deceleration time"), _TIM, 0, ase=_DIAS, verified=True, synonyms=("ВЗ", "deceleration")),
    _m("tdi.e_sept", ("e′ септ.", "Скорость e′ септальной части кольца МК"), ("e′ septal", "Septal e′ velocity"),
       _VEL, 1, mode=CTX_TDI, ase=_DIAS, verified=True, synonyms=("e'Sept", "e' sept", "e sept")),
    _m("tdi.e_lat", ("e′ лат.", "Скорость e′ латеральной части кольца МК"), ("e′ lateral", "Lateral e′ velocity"),
       _VEL, 1, mode=CTX_TDI, ase=_DIAS, verified=True, synonyms=("e'Lat", "e' lat", "e lat")),
    _m("tdi.e_avg", ("e′ ср.", "Средняя скорость e′"), ("e′ average", "Average e′ velocity"), _VEL, 1, mode=CTX_TDI, ase=_DIAS, verified=True, synonyms=("e' mean",)),
    _m("mv.e_e_avg", ("E/e′ ср.", "Отношение E к средней e′"), ("MV average E/e′", "E/e′ average"), Quantity.RATIO,0, ase=_T6, ase_row='mv.avg_e_e', verified=True, synonyms=("E/e' mean", 'E/e′ average')),
    _m("tdi.e_e_sept", ("E/e′ септ.", "Отношение E к септальной e′"), ("MV E/e′ septal", "E/e′ septal ratio"),
       Quantity.RATIO, 0, synonyms=("E/e' sept", "e/e′ септ")),
    _m("tdi.e_e_lat", ("E/e′ лат.", "Отношение E к латеральной e′"), ("MV E/e′ lateral", "E/e′ lateral ratio"),
       Quantity.RATIO, 0, synonyms=("E/e' lat", "e/e′ лат")),
    _m("tdi.s_prime_sept", ("s′ септ.", "Систолическая скорость септальной части кольца МК"),
       ("Septal s′ velocity", "Septal annular systolic velocity"), _VEL, 1, mode=CTX_TDI, synonyms=("s' sept",)),
    _m("tdi.s_prime_lat", ("s′ лат.", "Систолическая скорость латеральной части кольца МК"),
       ("Lateral s′ velocity", "Lateral annular systolic velocity"), _VEL, 1, mode=CTX_TDI, synonyms=("s' lat",)),
    _m("tdi.e_a_prime", ("e′/a′", "Отношение пиков скоростей e′ и a′"), ("MV e′/a′", "e′/a′ ratio"),
       Quantity.RATIO, 0, synonyms=("e'/a'", "e/a'")),
    _m("lv.ivrt", ("IVRT", "Время изоволюмического расслабления ЛЖ"), ("IVRT", "Isovolumic relaxation time"), _TIM, 0, ase=_DIAS, verified=True, synonyms=("ВИР",)),
    # ── Mitral valve ──
    _m("mv.vmax", ("Vmax МК", "Максимальная скорость через митральный клапан"), ("MV Vmax", "Mitral peak velocity"),
       _VEL, 1, mode=CTX_CW, ase=_MS2017, verified=True, synonyms=("МК Vmax",)),
    _m("mv.vti", ("VTI МК", "VTI митрального потока"), ("MV VTI", "Mitral VTI"), _VTI, 0, mode=CTX_CW, ase=_MS2017, verified=True, synonyms=("МК VTI",)),
    _m("mv.pht", ("ВПД МК", "Время полуспада градиента давления на МК"), ("MV PHT", "Mitral pressure half-time"),
       _TIM, 0, ase=_T6, ase_row='mv.pht', verified=True, synonyms=("МК PHT", "PHT")),
    _m("mv.pisa_r", ("Радиус PISA МС", "Радиус PISA при митральном стенозе"), ("PISA r MS", "PISA radius, MS"),
       _PIS,1, ase=_MS2017, verified=True, synonyms=("PISA MS", "PISA MS (радиус)", "PISA MS (radius)")),
    _m("mv.d", ("Диаметр кольца МК", "Диаметр кольца митрального клапана"), ("MV annulus diam", "Mitral annulus diameter"),
       _ORI,1, ase=_MR2017, verified=True, synonyms=("MVd",)),
    _m("mr.vmax", ("Vmax МР", "Максимальная скорость струи МР"), ("MR peak Vel", "MR peak velocity"), _VEL, 1, mode=CTX_CW, ase=_T6, ase_row='mr.peak_vel', verified=True, synonyms=('МР Vmax', 'MR Vmax')),
    _m("mr.vti", ("VTI МР", "VTI струи МР"), ("MR VTI", "MR VTI"), _VTI, 0, mode=CTX_CW, ase=_T6, ase_row='mr.vti', verified=True, synonyms=("МР VTI",)),
    _m("mr.dpdt", ("dP/dt ЛЖ", "dP/dt ЛЖ по струе МР (Δt 1→3 м/с)"), ("LV dP/dt", "LV dP/dt from the MR jet (Δt 1→3 m/s)"),
       Quantity.PRESSURE_RATE, 0, ase=_T6, ase_row='mr.dpdt', verified=True, synonyms=('MR dP/dt', 'МР dP/dt', 'МР dP/dt (Δt 1→3 м/с)', 'MR dP/dt (Δt 1→3 m/s)', 'LV dP/dt')),
    _m("mr.pisa_r", ("Радиус PISA МР", "Радиус PISA при митральной регургитации"), ("MR PISA r", "PISA radius, MR"),
       _PIS,1, ase=_T6, ase_row='mr.pisa_r', verified=True, synonyms=('PISA MR', 'PISA MR (радиус)', 'PISA MR (radius)', 'PISA r MR')),
    # ── Aortic valve (protocol «Аортальный стеноз») ──
    _m("lvot.d", ("Диаметр ВТЛЖ", "Диаметр выносящего тракта ЛЖ"), ("LVOTd", "LVOT diameter"), _ORI, 1, ase=_T6, ase_row='lv.lvotd', verified=True, synonyms=('LVOTd', 'lvot', 'LVOT diam')),
    _m("lvot.vti", ("VTI ВТЛЖ", "VTI выносящего тракта ЛЖ"), ("LVOT VTI", "LVOT VTI"), _VTI, 0, mode=CTX_PW, ase=_T6, ase_row='lv.lvot_vti', verified=True, synonyms=("ВТЛЖ VTI",)),
    _m("lvot.vmax", ("Vmax ВТЛЖ", "Максимальная скорость в выносящем тракте ЛЖ"), ("LVOT Vmax", "LVOT peak velocity"),
       _VEL, 0, mode=CTX_PW, ase=_AS2017, verified=True, synonyms=("ВТЛЖ Vmax",)),
    _m("av.vmax", ("Vmax АК", "Максимальная скорость через аортальный клапан"), ("AoV peak vel", "Aortic valve peak velocity"),
       _VEL, 1, mode=CTX_CW, ase=_T6, ase_row='aov.peak_vel', verified=True, synonyms=('АК Vmax', 'AVmax Vel', 'AV Vmax')),
    _m("av.vti", ("VTI АК", "VTI аортального клапана"), ("AoV VTI", "Aortic valve VTI"), _VTI, 0, mode=CTX_CW, ase=_T6, ase_row='aov.vti', verified=True, synonyms=('АК VTI', 'AV VTI')),
    _m("av.pg_peak", ("Град. макс. АК", "Максимальный градиент давления на АК"), ("AoV peak PG", "AV peak gradient"),
       Quantity.PRESSURE, _GRAD, ase=_T6, ase_row='aov.peak_pg', verified=True, synonyms=('PGmax', 'AV PGmax', 'AV peak PG')),
    _m("av.pg_mean", ("Град. ср. АК", "Средний градиент давления на АК"), ("AoV mean PG", "AV mean gradient"),
       Quantity.PRESSURE, _GRAD, ase=_T6, ase_row='aov.mean_pg', verified=True, synonyms=('AV Mean Gr', 'PGmean', 'АК сред. градиент', 'AV mean PG')),
    _m("av.ava_vti", ("Площадь АК", "Площадь аортального клапана (уравнение непрерывности, VTI)"),
       ("AVA (continuity)", "Aortic valve area, continuity equation (VTI)"), Quantity.AREA,1, ase=_T6, ase_row='aov.ava_continuity', verified=True, synonyms=('AVA', 'AVA (VTI)')),
    _m("av.avai", ("иПлощадь АК", "Индекс площади аортального клапана"), ("AVAi", "Aortic valve area index"),
       Quantity.INDEXED_AREA, 2, indexed=True, synonyms=("Площадь АК инд.",)),
    _m("av.dvi", ("DVI", "Безразмерный индекс (VTI ВТЛЖ / VTI АК)"), ("AoV DI", "Dimensionless index (LVOT VTI / AV VTI)"),
       Quantity.RATIO, 2, ase=_T6, ase_row='aov.di', verified=True, synonyms=('Безразм. индекс', 'DVI')),
    _m("av.at", ("Время уск. АК", "Время ускорения потока через АК"), ("AV AT", "Aortic acceleration time"), _TIM, 0, ase=_AS2017, verified=True, synonyms=("Время ускорения АК", "AV acceleration time")),
    _m("av.et", ("Время изгн. АК", "Время изгнания ЛЖ"), ("AV ET", "LV ejection time"), _TIM, 0,
       synonyms=("Время изгнания АК", "AV ejection time")),
    _m("ar.vmax", ("Vmax АР", "Максимальная скорость струи АР"), ("AR peak vel", "AR peak velocity"), _VEL, 1, mode=CTX_CW, ase=_T6, ase_row='ar.peak_vel', verified=True, synonyms=('АР Vmax', 'AR Vmax')),
    _m("ar.vti", ("VTI АР", "VTI струи АР"), ("AR VTI", "AR VTI"), _VTI, 0, mode=CTX_CW, ase=_AR2017, verified=True, synonyms=("АР VTI",)),
    _m("ar.pht", ("ВПД АР", "Время полуспада градиента давления АР"), ("AR PHT", "AR pressure half-time"), _TIM, 0, ase=_T6, ase_row='ar.pht', verified=True, synonyms=("АР PHT",)),
    _m("ar.pisa_r", ("Радиус PISA АР", "Радиус PISA при аортальной регургитации"), ("PISA r AR", "PISA radius, AR"),
       _PIS,1, ase=_AR2017, verified=True, synonyms=("PISA AR", "PISA AR (радиус)", "PISA AR (radius)")),
    # ── Tricuspid / pulmonary (protocol «ТР / Сист. ДЛА») ──
    _m("tv.vmax", ("Vmax ТК", "Максимальная скорость через трикуспидальный клапан"), ("TV Vmax", "Tricuspid peak velocity"),
       _VEL, 1, mode=CTX_CW, synonyms=("ТК Vmax",)),
    _m("tv.vti", ("VTI ТК", "VTI трикуспидального потока"), ("TV VTI", "Tricuspid VTI"), _VTI, 0, mode=CTX_CW, ase=_T6, ase_row='tv.vti', verified=True, synonyms=("ТК VTI",)),
    _m("tv.pht", ("ВПД ТК", "Время полуспада градиента давления на ТК"), ("TV PHT", "Tricuspid pressure half-time"),
       _TIM, 0, synonyms=("ТК PHT",)),
    _m("tr.vmax", ("Vmax ТР", "Максимальная скорость струи ТР"), ("TRmax Vel", "Peak TR velocity"), _VEL, 1, mode=CTX_CW, ase=_T6, ase_row='tr.peak_vel', verified=True, synonyms=("TR Vmax", "ТР Vmax", "TRpeak")),
    _m("tr.vti", ("VTI ТР", "VTI струи ТР"), ("TR VTI", "TR VTI"), _VTI, 0, mode=CTX_CW, ase=_T6, ase_row='tr.vti', verified=True, synonyms=("ТР VTI",)),
    _m("tr.pg", ("Град. ТР", "Максимальный градиент давления ТР"), ("TRmax PG", "Peak TR gradient"),
       Quantity.PRESSURE, _GRAD, ase=_T6, ase_row='tr.peak_pg', verified=True, synonyms=("TR PGmax",)),
    _m("tr.dpdt", ("dP/dt ПЖ", "dP/dt ПЖ по струе ТР (Δt 1→2 м/с)"), ("RV dP/dt", "RV dP/dt from the TR jet (Δt 1→2 m/s)"),
       Quantity.PRESSURE_RATE, 0, synonyms=("TR dP/dt", "ТР dP/dt", "ТР dP/dt (Δt 1→2 м/с)", "TR dP/dt (Δt 1→2 m/s)")),
    _m("pa.pasp", ("Сист. ДЛА", "Систолическое давление в лёгочной артерии"), ("PASP", "Pulmonary artery systolic pressure"),
       Quantity.PRESSURE, 0, ase=_T6, ase_row='rv.pasp', verified=True, synonyms=("СДЛА", "pasp", "сдла")),
    _m("pa.mpap", ("Ср. ДЛА", "Среднее давление в лёгочной артерии"), ("mPAP", "Mean pulmonary artery pressure"),
       Quantity.PRESSURE, 0, ase=_RIGHT, verified=True),
    _m("pv.vmax", ("Vmax ЛК", "Максимальная скорость через клапан ЛА"), ("PV peak vel", "Pulmonic valve peak velocity"),
       _VEL, 1, mode=CTX_CW, ase=_T6, ase_row='pv.peak_vel', verified=True, synonyms=('ЛК Vmax', 'PV Vmax')),
    _m("pv.vti", ("VTI ЛК", "VTI клапана ЛА"), ("PV VTI", "Pulmonic valve VTI"), _VTI, 0, mode=CTX_CW, ase=_T6, ase_row='pv.vti', verified=True, synonyms=("ЛК VTI",)),
    _m("rvot.vmax", ("Vmax ВТПЖ", "Максимальная скорость в выносящем тракте ПЖ"), ("RVOT peak vel", "RVOT peak velocity"),
       _VEL, 0, mode=CTX_PW, ase=_T6, ase_row='rv.rvot_peak_vel', verified=True, synonyms=('ВТПЖ Vmax', 'RVOT Vmax')),
    _m("rvot.vti", ("VTI ВТПЖ", "VTI выносящего тракта ПЖ"), ("RVOT VTI", "RVOT VTI"), _VTI, 0, mode=CTX_PW, ase=_T6, ase_row='rv.rvot_vti', verified=True, synonyms=("ВТПЖ VTI",)),
    _m("rvot.d", ("Диаметр ВТПЖ", "Диаметр ВТПЖ в месте измерения VTI (для Qp)"), ("RVOTd", "RVOT diameter (for Qp)"),
       _ORI, 1, ase=_T6, ase_row='rv.rvotd', verified=True, synonyms=('RVOTd', 'RVOTd (для Qp)', 'RVOTd (for Qp)', 'RVOT diam')),
    _m("rvot.at", ("Время уск. ВТПЖ", "Время ускорения потока в ВТПЖ"), ("RVOT AccT", "RVOT acceleration time"), _TIM, 0, ase=_T6, ase_row='rv.rvot_acct', verified=True, synonyms=('PAAT', 'AcT', 'Время ускорения ВТПЖ (PAAT)', 'RVOT acceleration time (PAAT)', 'RVOT AT')),
    _m("pr.vmax", ("Vmax ЛР", "Максимальная скорость струи регургитации на ЛК"), ("PRmax Vel", "PR peak velocity"),
       _VEL, 1, mode=CTX_CW, ase=_T6, ase_row='pr.max_vel_diastolic', verified=True, synonyms=('ПР Vmax', 'PR Vmax')),
    _m("pr.vti", ("VTI ЛР", "VTI струи регургитации на ЛК"), ("PR VTI", "PR VTI"), _VTI, 0, mode=CTX_CW, ase=_RIGHT, verified=True, synonyms=("ПР VTI",)),
    _m("pr.pht", ("ВПД ЛР", "Время полуспада градиента давления регургитации на ЛК"), ("PR PHT", "PR pressure half-time"),
       _TIM, 0, ase=_T6, ase_row='pr.pht', verified=True, synonyms=("ПР PHT",)),
    # ── Strain ──
    _m("lv.gls", ("GLS ЛЖ", "Глобальная продольная деформация ЛЖ"), ("LV GLS", "LV global longitudinal strain"),
       Quantity.PERCENT, 1, ase=_T6, ase_row='lv.gls', verified=True, synonyms=("strain", "стрейн", "speckle")),
    # ── Myocardial Work (план А.9) — non-invasive pressure-strain loops ──
    _m("lv.gwi", ("GWI ЛЖ", "Глобальный индекс работы миокарда"), ("LV GWI", "LV global work index"),
       Quantity.RATIO, 0, synonyms=("GWI", "работа миокарда")),
    _m("lv.gcw", ("GCW ЛЖ", "Конструктивная работа миокарда"), ("LV GCW", "LV constructive work"),
       Quantity.RATIO, 0, synonyms=("GCW",)),
    _m("lv.gww", ("GWW ЛЖ", "Потерянная работа миокарда"), ("LV GWW", "LV wasted work"),
       Quantity.RATIO, 0, synonyms=("GWW",)),
    _m("lv.gwe", ("GWE ЛЖ", "Эффективность работы миокарда"), ("LV GWE", "LV work efficiency"),
       Quantity.PERCENT, 1, synonyms=("GWE",)),
    # ── LA strain (план А.6) — reservoir / conduit / booster of the LA roof arc ──
    _m("la.lasr", ("LASr ЛП", "Стрейн резервуара ЛП (пик положительный)"), ("LA LASr", "LA reservoir strain"),
       Quantity.PERCENT, 1, synonyms=("LASr", "резервуар")),
    _m("la.lascd", ("LAScd ЛП", "Стрейн проводника ЛП"), ("LA LAScd", "LA conduit strain"),
       Quantity.PERCENT, 1, synonyms=("LAScd", "проводник")),
    _m("la.lasct", ("LASct ЛП", "Стрейн сокращения ЛП (бустер)"), ("LA LASct", "LA booster (contractile) strain"),
       Quantity.PERCENT, 1, synonyms=("LASct", "бустер")),
    # ── RV strain (план А.7) — free-wall GLS of the traced RV wall ──
    _m("rv.gls", ("RV GLS ПЖ", "Стрейн свободной стенки ПЖ (пик систолический)"), ("RV GLS", "RV free-wall strain"),
       Quantity.PERCENT, 1, synonyms=("RV FWLS", "RV free-wall strain", "стенка ПЖ (стрейн)", "RV free wall (strain)")),
    # ── Layered LV strain (план А.8) — per-layer GLS and the transmural gradient ──
    _m("lv.gls_mid", ("ГлПродДеф среднего слоя ЛЖ", "Глобальная продольная деформация среднего слоя миокарда ЛЖ"),
       ("LV GLS mid-wall", "LV mid-wall global longitudinal strain"),
       Quantity.PERCENT, 1, synonyms=("GLS mid-wall", "GLS mid", "средний слой (стрейн)", "Mid-wall (strain)")),
    _m("lv.gls_epi", ("ГлПродДеф эпикарда ЛЖ", "Глобальная продольная деформация эпикарда ЛЖ"),
       ("LV GLS epicardial", "LV epicardial global longitudinal strain"),
       Quantity.PERCENT, 1, synonyms=("GLS epicardial", "GLS epi", "эпикард (стрейн)", "Epicardial (strain)")),
    _m("lv.gls_gradient", ("Градиент эндо−эпи ЛЖ", "Трансмуральный градиент продольной деформации (ГлПродДеф эпикарда минус ГлПродДеф эндокарда)"),
       ("LV endo−epi gradient", "Transmural longitudinal strain gradient (epicardial minus endocardial GLS)"),
       Quantity.PERCENT, 1, synonyms=("transmural gradient", "трансмуральный градиент", "градиент эндо-эпи", "Endo−epi gradient")),
    # ── Stress echo (план А.11) — WMSI per stage and its delta ──
    _m("lv.wmsi_rest", ("WMSI покой", "Индекс нарушения локальной сократимости, покой — средний балл по оценённым сегментам"),
       ("WMSI rest", "Wall Motion Score Index at rest — mean over the scored segments"),
       Quantity.RATIO, 2, synonyms=("WMSI", "WMSI rest", "ИММ покой", "индекс сократимости")),
    _m("lv.wmsi_stress", ("WMSI стресс", "Индекс нарушения локальной сократимости, стресс"),
       ("WMSI stress", "Wall Motion Score Index at stress"),
       Quantity.RATIO, 2, synonyms=("WMSI stress", "ИММ стресс")),
    _m("lv.wmsi_delta", ("ΔWMSI (стресс−покой)", "Прирост индекса нарушения локальной сократимости при стрессе (положительный — ухудшилось)"),
       ("ΔWMSI (stress−rest)", "Wall Motion Score Index change at stress (positive — worse)"),
       Quantity.RATIO, 2, synonyms=("WMSI delta", "прирост WMSI")),
    # ── Vessels ──
    _m("vessel.psv", ("Vps", "Пиковая систолическая скорость"), ("PSV", "Peak systolic velocity"), _VEL, 1, mode=CTX_PW,
       synonyms=("PSV", "ПСС")),
    _m("vessel.edv", ("Ved", "Конечная диастолическая скорость"), ("EDV", "End-diastolic velocity"), _VEL, 1, mode=CTX_PW,
       synonyms=("EDV", "КДС")),
    _m("vessel.stenosis_d", ("Стеноз по диаметру", "Степень стеноза по диаметру"), ("Stenosis (diam)", "Diameter stenosis"),
       Quantity.PERCENT, 0, synonyms=("Стеноз по диаметру (%)", "Stenosis by diameter (%)")),
    _m("vessel.stenosis_area", ("Стеноз по площади", "Степень стеноза по площади"), ("Stenosis (area)", "Area stenosis"),
       Quantity.PERCENT, 0, synonyms=("Стеноз по площади (%)", "Stenosis by area (%)")),
    # ── Abdominal organs (ОБП + почки, item 2 of the 2026-11-06 list) ──
    _m("liver.llt", ("Толщина ЛД печени", "Толщина левой доли печени"),
       ("Liver LL", "Left liver lobe thickness"), _LEN, 0),
    _m("liver.rlt", ("Толщина ПД печени", "Толщина правой доли печени"),
       ("Liver RL", "Right liver lobe thickness"), _LEN, 0),
    _m("liver.kvr", ("КВР печени", "Косой вертикальный размер правой доли печени"),
       ("Liver KVR", "Oblique vertical size of the right liver lobe"), _LEN, 0, synonyms=("КВР",)),
    _m("gallbladder.length", ("Длина ЖП", "Продольный размер желчного пузыря"),
       ("GB length", "Gallbladder length"), _LEN, 0),
    _m("gallbladder.width", ("Ширина ЖП", "Поперечный размер желчного пузыря"),
       ("GB width", "Gallbladder width"), _LEN, 0),
    _m("gallbladder.wall", ("Стенка ЖП", "Толщина стенки желчного пузыря"),
       ("GB wall", "Gallbladder wall thickness"), _LEN, 0),
    _m("portal_vein.diameter", ("Воротная вена", "Диаметр воротной вены"),
       ("Portal vein", "Portal vein diameter"), _LEN, 0, synonyms=("ПВ", "PV")),
    _m("bile_duct.diameter", ("ОЖП", "Диаметр общего желчного протока"),
       ("CBD", "Common bile duct diameter"), _LEN, 0, synonyms=("ХВК",)),
    _m("pancreas.head", ("Головка ПЖ", "Передне-задний размер головки поджелудочной железы"),
       ("Pancreas head", "Pancreas head AP size"), _LEN, 0),
    _m("pancreas.body", ("Тело ПЖ", "Передне-задний размер тела поджелудочной железы"),
       ("Pancreas body", "Pancreas body AP size"), _LEN, 0),
    _m("pancreas.tail", ("Хвост ПЖ", "Передне-задний размер хвоста поджелудочной железы"),
       ("Pancreas tail", "Pancreas tail AP size"), _LEN, 0),
    _m("pancreas.duct", ("Проток ПЖ", "Диаметр протока поджелудочной железы"),
       ("Pancreatic duct", "Pancreatic duct diameter"), _LEN, 0),
    _m("spleen.length", ("Длина селезёнки", "Краниокаудальный размер селезёнки"),
       ("Spleen length", "Spleen craniocaudal size"), _LEN, 0),
    _m("spleen.width", ("Ширина селезёнки", "Поперечный (медиолатеральный) размер селезёнки"),
       ("Spleen width", "Spleen mediolateral size"), _LEN, 0),
    _m("abd_aorta.diameter", ("Брюшная аорта", "Диаметр брюшной аорты"),
       ("Abdominal aorta", "Abdominal aortic diameter"), _LEN, 0, synonyms=("Брюшная аорта",)),
    _m("kidney.right_length", ("Почка П длина", "Длина правой почки"),
       ("R kidney length", "Right kidney length"), _LEN, 0),
    _m("kidney.right_width", ("Почка П ширина", "Ширина правой почки"),
       ("R kidney width", "Right kidney width"), _LEN, 0),
    _m("kidney.right_thickness", ("Почка П толщина", "Толщина правой почки (передне-задний размер)"),
       ("R kidney thickness", "Right kidney thickness (AP size)"), _LEN, 0),
    _m("kidney.right_parenchyma", ("Почка П паренхима", "Толщина паренхимы правой почки"),
       ("R kidney parenchyma", "Right kidney parenchyma thickness"), _LEN, 0),
    _m("kidney.right_sinus", ("Почка П синус", "Размер синуса правой почки"),
       ("R kidney sinus", "Right kidney sinus size"), _LEN, 0),
    _m("kidney.left_length", ("Почка Л длина", "Длина левой почки"),
       ("L kidney length", "Left kidney length"), _LEN, 0),
    _m("kidney.left_width", ("Почка Л ширина", "Ширина левой почки"),
       ("L kidney width", "Left kidney width"), _LEN, 0),
    _m("kidney.left_thickness", ("Почка Л толщина", "Толщина левой почки (передне-задний размер)"),
       ("L kidney thickness", "Left kidney thickness (AP size)"), _LEN, 0),
    _m("kidney.left_parenchyma", ("Почка Л паренхима", "Толщина паренхимы левой почки"),
       ("L kidney parenchyma", "Left kidney parenchyma thickness"), _LEN, 0),
    _m("kidney.left_sinus", ("Почка Л синус", "Размер синуса левой почки"),
       ("L kidney sinus", "Left kidney sinus size"), _LEN, 0),
    _m("bladder.length", ("МП длина", "Длина мочевого пузыря"),
       ("Bladder length", "Urinary bladder length"), _LEN, 0),
    _m("bladder.width", ("МП ширина", "Ширина мочевого пузыря"),
       ("Bladder width", "Urinary bladder width"), _LEN, 0),
    _m("bladder.depth", ("МП глубина", "Глубина мочевого пузыря (передне-задний размер)"),
       ("Bladder depth", "Urinary bladder depth (AP size)"), _LEN, 0),
    _m("bladder.height", ("МП высота", "Высота мочевого пузыря"),
       ("Bladder height", "Urinary bladder height"), _LEN, 0),
    _m("bladder.wall", ("МП стенка", "Толщина стенки мочевого пузыря"),
       ("Bladder wall", "Urinary bladder wall thickness"), _LEN, 0),
    # ── Derived organ volumes (item 11: three dimensions, organ coefficient) ──
    _m("bladder.volume", ("Объём МП", "Объём мочевого пузыря по трём размерам"),
       ("Bladder volume", "Urinary bladder volume from three dimensions"), Quantity.VOLUME, 1),
    _m("thyroid.r_volume", ("Объём ЩЖ П", "Объём правой доли щитовидной железы"),
       ("R lobe volume", "Right thyroid lobe volume"), Quantity.VOLUME, 1),
    _m("thyroid.l_volume", ("Объём ЩЖ Л", "Объём левой доли щитовидной железы"),
       ("L lobe volume", "Left thyroid lobe volume"), Quantity.VOLUME, 1),
    _m("thyroid.volume", ("Объём ЩЖ", "Объём щитовидной железы (сумма долей)"),
       ("Thyroid volume", "Total thyroid volume"), Quantity.VOLUME, 1,
       synonyms=("Объём щитовидной железы", "Thyroid volume")),
    _m("organ.volume", ("Объём по 3", "Объём по трём измерениям (эллипсоид)"),
       ("Volume 3D", "Volume from three dimensions"), Quantity.VOLUME, 1,
       synonyms=("Объём по трём измерениям", "Volume from three measurements")),
    # ── Thyroid (item 3) ──
    _m("thyroid.r_thick", ("ЩЖ П длина", "Передне-задний размер правой доли щитовидной железы"),
       ("R lobe length", "Right thyroid lobe AP length"), _LEN, 0),
    _m("thyroid.r_width", ("ЩЖ П ширина", "Ширина правой доли щитовидной железы"),
       ("R lobe width", "Right thyroid lobe width"), _LEN, 0),
    _m("thyroid.r_height", ("ЩЖ П высота", "Сагиттальный размер правой доли щитовидной железы"),
       ("R lobe height", "Right thyroid lobe height"), _LEN, 0),
    _m("thyroid.l_thick", ("ЩЖ Л длина", "Передне-задний размер левой доли щитовидной железы"),
       ("L lobe length", "Left thyroid lobe AP length"), _LEN, 0),
    _m("thyroid.l_width", ("ЩЖ Л ширина", "Ширина левой доли щитовидной железы"),
       ("L lobe width", "Left thyroid lobe width"), _LEN, 0),
    _m("thyroid.l_height", ("ЩЖ Л высота", "Сагиттальный размер левой доли щитовидной железы"),
       ("L lobe height", "Left thyroid lobe height"), _LEN, 0),
    _m("thyroid.isthmus", ("Перешеек", "Передне-задний размер перешейка щитовидной железы"),
       ("Isthmus", "Thyroid isthmus thickness"), _LEN, 0),
    # ── Carotid intima-media thickness (item 4) ──
    _m("cca.imt_right", ("КИМ ОСА правая", "Толщина комплекса интима-медиа ОСА справа"),
       ("R CCA IMT", "Right common carotid intima-media thickness"), _LEN, 1, synonyms=("КИМ", "IMT")),
    _m("cca.imt_left", ("КИМ ОСА левая", "Толщина комплекса интима-медиа ОСА слева"),
       ("L CCA IMT", "Left common carotid intima-media thickness"), _LEN, 1, synonyms=("КИМ", "IMT")),
    # ── Fetal biometry (plan А.12, issue #650) — mm by gestational age ──
    _m("fetal.ao_root", ("Ао корень плода", "Диаметр корня аорты плода"),
       ("Fetal Ao root", "Fetal aortic root diameter"), _LEN, 1, synonyms=("аорта плода",)),
    _m("fetal.pa", ("ЛА плода", "Диаметр лёгочной артерии плода"),
       ("Fetal PA", "Fetal pulmonary artery diameter"), _LEN, 1, synonyms=("ЛПА",)),
    _m("fetal.lv_dia", ("ЛЖ плода (диам.)", "Диаметр левого желудочка плода"),
       ("Fetal LV dia", "Fetal left ventricle diameter"), _LEN, 1),
    _m("fetal.rv_dia", ("ПЖ плода (диам.)", "Диаметр правого желудочка плода"),
       ("Fetal RV dia", "Fetal right ventricle diameter"), _LEN, 1),
    # ── General ──
    _m("hr", ("ЧСС", "Частота сердечных сокращений"), ("HR", "Heart rate"), Quantity.RATE, 0, ase=_T6, ase_row='hr', verified=True),
    _m("patient.bsa", ("ППТ", "Площадь поверхности тела"), ("BSA", "Body surface area"), Quantity.BSA, 2),
    # ── Additional cataloged results (issue 482: single precision source) ──
    _m("lv.ef_a4c", ("ФВ ЛЖ · 4-кам.", "Фракция выброса ЛЖ, 4-камерная"),
       ("LV EF · A4C", "LV ejection fraction, A4C"), Quantity.PERCENT, 0),
    _m("lv.ef_a2c", ("ФВ ЛЖ · 2-кам.", "Фракция выброса ЛЖ, 2-камерная"),
       ("LV EF · A2C", "LV ejection fraction, A2C"), Quantity.PERCENT, 0),
    _m("lv.length_a4c", ("Длина ЛЖ · 4-кам.", "Длина полости ЛЖ, 4-камерная"),
       ("LV length · A4C", "LV cavity length, A4C"), _LEN, 0),
    _m("lv.length_a2c", ("Длина ЛЖ · 2-кам.", "Длина полости ЛЖ, 2-камерная"),
       ("LV length · A2C", "LV cavity length, A2C"), _LEN, 0),
    _m("lv.edvi_teich", ("иКДО ЛЖ (Тейх.)", "Индекс КДО ЛЖ по Тейхгольцу"),
       ("LVEDVi (Teich.)", "LV end-diastolic volume index, Teichholz"),
       Quantity.INDEXED_VOLUME, 0, indexed=True),
    _m("lv.esvi_teich", ("иКСО ЛЖ (Тейх.)", "Индекс КСО ЛЖ по Тейхгольцу"),
       ("LVESVi (Teich.)", "LV end-systolic volume index, Teichholz"),
       Quantity.INDEXED_VOLUME, 0, indexed=True),
    _m("la.lav_al", ("ОЛП (однопл. пл.-дл.)", "Объём левого предсердия, одноплоскостной метод площадь-длина"),
       ("LAV (single-plane area-length)", "Left atrial volume, single-plane area-length"),
       Quantity.VOLUME, 0),
    _m("la.lavi_al", ("иОЛП (пл.-дл.)", "Индекс объёма ЛП, площадь-длина"),
       ("LAVi (area-length)", "Left atrial volume index, area-length"),
       Quantity.INDEXED_VOLUME, 0, indexed=True),
    _m("la.length", ("Длина ЛП", "Продольный размер левого предсердия"),
       ("LA length", "Left atrial length"), _LEN, 0),
    _m("rv.edv_a4c", ("КДО ПЖ · 4-кам.", "Конечно-диастолический объём ПЖ, 4-камерная"),
       ("RVEDV · A4C", "RV end-diastolic volume, A4C"),
       Quantity.VOLUME, 0),
    _m("rv.esv_a4c", ("КСО ПЖ · 4-кам.", "Конечно-систолический объём ПЖ, 4-камерная"),
       ("RVESV · A4C", "RV end-systolic volume, A4C"),
       Quantity.VOLUME, 0),
    _m("indexed.linear", ("иЛин. размер", "Индексированный линейный размер"),
       ("Indexed linear", "Indexed linear dimension"), Quantity.INDEXED_LENGTH, 2, indexed=True),
    _m("vessel.ri", ("ИР сосуда", "Индекс резистентности сосуда"),
       ("Vessel RI", "Vessel resistance index"), Quantity.RATIO, 2),
    _m("vessel.sd", ("С/Д сосуда", "Систоло-диастолическое отношение сосуда"),
       ("Vessel S/D", "Vessel systolic-diastolic ratio"), Quantity.RATIO, 2),
    _m("vessel.mv", ("Ср. скор. сосуда", "Средняя скорость кровотока в сосуде"),
       ("Vessel Vmean", "Vessel mean flow velocity"), _VEL, 1, mode=CTX_PW),
    _m("mv.vmean", ("Ср. скор. МК", "Средняя скорость трансмитрального потока"),
       ("MV Vmean", "Mitral mean flow velocity"), _VEL, 0, mode=CTX_PW),
    _m("mr.vmean", ("Ср. скор. МР", "Средняя скорость струи МР"),
       ("MR Vmean", "MR mean jet velocity"), _VEL, 1, mode=CTX_CW),
    _m("av.vmean", ("Ср. скор. АК", "Средняя скорость потока через АК"),
       ("AV Vmean", "AoV mean flow velocity"), _VEL, 1, mode=CTX_CW),
    _m("lvot.vmean", ("Ср. скор. ВТЛЖ", "Средняя скорость потока в ВТЛЖ"),
       ("LVOT Vmean", "LVOT mean flow velocity"), _VEL, 0, mode=CTX_PW),
    _m("ar.vmean", ("Ср. скор. АР", "Средняя скорость струи АР"),
       ("AR Vmean", "AR mean jet velocity"), _VEL, 1, mode=CTX_CW),
    _m("tv.vmean", ("Ср. скор. ТК", "Средняя скорость транстрикуспидального потока"),
       ("TV Vmean", "Tricuspid mean flow velocity"), _VEL, 1, mode=CTX_CW),
    _m("tr.vmean", ("Ср. скор. ТР", "Средняя скорость струи ТР"),
       ("TR Vmean", "TR mean jet velocity"), _VEL, 1, mode=CTX_CW),
    _m("pv.vmean", ("Ср. скор. ЛК", "Средняя скорость потока через ЛК"),
       ("PV Vmean", "Pulmonic valve mean velocity"), _VEL, 1, mode=CTX_CW),
    _m("rvot.vmean", ("Ср. скор. ВТПЖ", "Средняя скорость потока в ВТПЖ"),
       ("RVOT Vmean", "RVOT mean flow velocity"), _VEL, 0, mode=CTX_PW),
    _m("pr.vmean", ("Ср. скор. ЛР", "Средняя скорость струи регургитации на ЛК"),
       ("PR Vmean", "PR mean jet velocity"), _VEL, 1, mode=CTX_CW),
    _m("doppler.vmax", ("Пик. скор. потока", "Максимальная допплеровская скорость"),
       ("Doppler Vmax", "Peak Doppler velocity"), _VEL, 1, mode=CTX_PW),
    _m("doppler.vmean", ("Ср. скор. потока", "Средняя допплеровская скорость"),
       ("Doppler Vmean", "Mean Doppler velocity"), _VEL, 1, mode=CTX_PW),
    _m("doppler.pg_peak", ("Пик. ГД потока", "Максимальный градиент давления потока"),
       ("Doppler peak PG", "Peak Doppler pressure gradient"), Quantity.PRESSURE, _GRAD),
    _m("doppler.pg_mean", ("Ср. ГД потока", "Средний градиент давления потока"),
       ("Doppler mean PG", "Mean Doppler pressure gradient"), Quantity.PRESSURE, _GRAD),
    _m("doppler.vti", ("Интеграл скор. потока", "Интеграл линейной скорости потока"),
       ("Doppler VTI", "Doppler velocity time integral"), _VTI, 0, mode=CTX_PW),
    _m("doppler.pht", ("ВПД потока", "Время полуспада градиента давления"),
       ("Doppler PHT", "Doppler pressure half-time"), _TIM, 0),
    _m("doppler.at", ("Время уск. потока", "Время ускорения допплеровского потока"),
       ("Doppler AT", "Doppler acceleration time"), _TIM, 0),
    _m("doppler.et", ("Время изгн. потока", "Время изгнания допплеровского потока"),
       ("Doppler ET", "Doppler ejection time"), _TIM, 0),
    _m("doppler.time", ("Интервал времени", "Временной интервал калипера"),
       ("Time interval", "Caliper time interval"), _TIM, 1),
    _m("mr.vca_3d", ("Площадь шейки МР (3Д)", "Площадь шейки митральной регургитации"), ("3D MR VCA", "Mitral regurgitation vena contracta area"), Quantity.AREA, 2, ase=_T6, ase_row="mr.vca_3d", verified=True),
    _m("ar.vca_3d", ("Площадь шейки АР (3Д)", "Площадь шейки аортальной регургитации"), ("3D AR VCA", "Aortic regurgitation vena contracta area"), Quantity.AREA, 2, ase=_T6, ase_row="ar.vca_3d", verified=True),
    _m("planimeter.area", ("Площадь контура", "Планиметрическая площадь контура"),
       ("Planimeter area", "Planimetric contour area"), Quantity.AREA, 2),
    _m("planimeter.volume", ("Объём контура", "Планиметрический объём контура"),
       ("Planimeter volume", "Planimetric contour volume"), Quantity.VOLUME, 0),
    _m("planimeter.length", ("Длина контура", "Планиметрическая длина контура"),
       ("Planimeter length", "Planimetric contour length"), _LEN, 0),
    _m("caliper.length", ("Дистанция калипера", "Линейный размер калипера"),
       ("Caliper distance", "Linear caliper distance"), _LEN, 0),
    _m("caliper.length_submm", ("Точный размер сосуда", "Субмиллиметровый размер сосуда"),
       ("Vessel caliper", "Submillimeter vessel caliper"), _LEN, 1),
    _m("caliper.pixel", ("Размер в пикселях", "Некалиброванный размер в пикселях"),
       ("Pixel distance", "Uncalibrated pixel distance"), _LEN, 1),
    _m("caliper.stenosis_pct", ("Доля стеноза", "Относительная доля или степень стеноза"),
       ("Stenosis ratio", "Relative ratio or stenosis percentage"), Quantity.PERCENT, 1),
    _m("caliper.area", ("Площадь сечения", "Площадь поперечного сечения калипера"),
       ("Cross-section area", "Caliper cross-sectional area"), Quantity.AREA, 2),
)  # fmt: skip

MEASUREMENTS: Mapping[str, MeasurementSpec] = MappingProxyType({m.id: m for m in _MEASUREMENT_LIST})

# ── Sections ────────────────────────────────────────────────────────


def _s(sid: str, legacy: str, ru: str, en: str, flags: frozenset[str] = frozenset()) -> SectionSpec:
    return SectionSpec(sid, legacy, _labels(ru, en), flags)


_SECTION_LIST: tuple[SectionSpec, ...] = (
    _s("general", "menu.general", "Общие", "General"),
    _s("lv", "menu.lv_diastole_group", "Левый желудочек", "Left Ventricle"),
    _s("lv_auto", "menu.lv_auto", "ЛЖ авто", "LV Auto", frozenset({FLAG_AI})),
    _s("aorta", "menu.aorta", "Аорта", "Aorta"),
    _s("la", "menu.la_group", "Левое предсердие", "Left Atrium"),
    _s("ra", "menu.ra_group", "Правое предсердие", "Right Atrium"),
    _s("rv", "menu.rv_group", "Правый желудочек", "Right Ventricle"),
    _s("diastolic", "menu.diastolic_group", "Диастолическая функция", "Diastolic Function"),
    _s("mv_av", "menu.mv_group", "Допплер МК/АК", "MV/AV Doppler"),
    _s("tv_pv", "menu.tv_group", "Допплер ТК/ЛК", "TV/PV Doppler"),
    _s("strain", "menu.strain_group", "Стрейн", "Strain", frozenset({FLAG_EXPERIMENTAL, "pref:show_strain"})),
    _s("vessels", "menu.vessels_group", "Сосуды", "Vessels"),
    _s("mmode", "menu.mmode_group", "М-режим", "M-Mode"),
    _s("precerebral", "menu.precerebral_group", "Прецеребральные артерии", "Precerebral arteries"),
    _s("abdomen", "menu.abdomen_group", "Органы брюшной полости", "Abdominal organs"),
    _s("kidney", "menu.kidney_group", "Почки и мочевой пузырь", "Kidneys and bladder"),
    _s("thyroid", "menu.thyroid_group", "Щитовидная железа", "Thyroid gland"),
    _s("fetal", "menu.fetal_group", "Фетальная ЭхоКГ", "Fetal echo"),
)

SECTIONS: Mapping[str, SectionSpec] = MappingProxyType({s.id: s for s in _SECTION_LIST})
SECTION_BY_LEGACY_KEY: Mapping[str, str] = MappingProxyType({s.legacy_key: s.id for s in _SECTION_LIST})

# ── Tools ───────────────────────────────────────────────────────────

_A = ActionPayload
_2D = frozenset({CTX_2D})
_MM = frozenset({CTX_M})
_PW = frozenset({CTX_PW})
_CW = frozenset({CTX_CW})
_TDI = frozenset({CTX_TDI})
_VES = frozenset({CTX_VESSEL})
_VES_SPATIAL = frozenset({CTX_VESSEL_SPATIAL})
_DOP = frozenset(DOPPLER_CONTEXTS)
_SP = frozenset({REQ_SPATIAL})
_DC = frozenset({REQ_DOPPLER})
_MC = frozenset({REQ_MMODE})


def _t(
    tid: str,
    kind: ToolKind,
    section: str,
    label_key: str,
    payload: ActionPayload,
    contexts: frozenset[str],
    *,
    results: tuple[str, ...] | None = None,
    ru: tuple[str, str] | str | None = None,
    en: tuple[str, str] | str | None = None,
    synonyms: tuple[str, ...] = (),
    requires: frozenset[str] = frozenset(),
    flags: frozenset[str] = frozenset(),
    key: str | None = None,
    reference_id: str | None = None,
) -> ToolSpec:
    """A tool whose id is a measurement id inherits that measurement's labels."""
    if results is None:
        results = (tid,) if tid in MEASUREMENTS else ()
    if ru is None or en is None:
        if len(results) != 1:
            raise ValueError(f"{tid}: labels required for a tool with {len(results)} results")
        base = MEASUREMENTS[results[0]]
        ru = ru or (base.labels["ru"].short, base.labels["ru"].full)
        en = en or (base.labels["en"].short, base.labels["en"].full)
    return ToolSpec(
        id=tid,
        kind=kind,
        labels=_labels(ru, en),
        section=section,
        payload=payload,
        contexts=contexts,
        result_keys=results,
        synonyms=synonyms,
        requires=requires,
        flags=flags,
        default_key=key,
        label_key=label_key,
        reference_id=reference_id,
        legacy_ids=(payload.legacy_id,),
    )


_K = ToolKind
_AI = frozenset({FLAG_AI, "profile:full"})
_LA_AUTO = frozenset({FLAG_AI, "profile:full", FLAG_EXPERIMENTAL, "pref:show_la_auto"})
_STRAIN = frozenset({FLAG_EXPERIMENTAL, "pref:show_strain"})
# Item 5 of the 2026-11-06 list: heart-rate tools are experimental.  The flag
# is mirrored on the «ЧСС» button of the patient line and on «D/S маркеры»
# (see ``tool_buttons.buttons``), so one checkbox governs the whole branch.
_HR = frozenset({FLAG_EXPERIMENTAL, "pref:show_heart_rate_tools", FLAG_CARDIAC})
_LV_ED = ("lv.ivsd", "lv.lvedd", "lv.lvpwd")
_MI = ("mv.e", "mv.dt", "mv.a", "mv.ea")

_TOOL_LIST: tuple[ToolSpec, ...] = (
    # ── General ──
    _t("tool.caliper", _K.DISTANCE, "general", "menu.caliper", _A("caliper"), _2D | _VES_SPATIAL, key="L",
       ru=("Калипер", "Линейное измерение"), en=("Caliper", "Linear caliper"), requires=_SP,
       synonyms=("distance", "линейка", "расстояние")),
    _t("hr.auto", _K.AUTO, "general", "menu.heart_rate", _A("heart_rate"), _2D, results=("hr",),
       ru=("Авто-ЧСС", "ЧСС автоматически по кинопетле"), en=("Auto HR", "Automatic heart rate from the cine loop"), requires=frozenset({REQ_FRAME_TIMING}),
       synonyms=("Auto-HR", "Авто-ЧСС", "hr"), flags=_HR),
    _t("hr.doppler", _K.INTERVAL, "general", "menu.doppler_heart_rate", _A(None, doppler_interval="RR"), _DOP,
       results=("hr",), ru=("ЧСС по допплеру", "ЧСС по интервалу RR на спектре"),
       en=("Doppler HR", "Heart rate from the RR interval on the spectrum"), requires=_DC, synonyms=("RR", "Doppler HR"), flags=_HR),
    _t("tool.area", _K.AREA, "general", "menu.spline_area", _A("spline_area"), _2D | _VES_SPATIAL, ru=("Площадь", "Площадь (сплайн)"),
       en=("Area", "Spline area"), requires=_SP, synonyms=("Spline Area", "planimetry", "планиметрия")),
    _t("tool.organ_volume", _K.VOLUME, "general", "menu.organ_volume", _A("organ_volume"), _2D,
       results=("organ.volume",), requires=_SP, flags=frozenset({FLAG_ORGAN_ONLY}),
       ru=("Объём по 3", "Объём по трём измерениям (три размера, эллипсоид)"),
       en=("Volume 3D", "Volume from three dimensions (ellipsoid)"),
       synonyms=("Объём по трём измерениям", "Volume from three measurements", "volume 3d")),
    _t("tool.volume", _K.VOLUME, "general", "menu.spline_volume", _A("spline_volume"), _2D,
       ru=("Объём", "Объём (сплайн, метод дисков)"), en=("Volume", "Spline volume (method of disks)"), requires=_SP,
       synonyms=("Spline Volume",)),
    _t("tool.diameter_compare", _K.DISTANCE, "general", "menu.diameter_compare", _A("diameter_compare"), _2D,
       ru=("Сравнение диаметров", "Сравнение диаметров на двух клипах"),
       en=("Diameter compare", "Diameter comparison across two clips"), requires=_SP,
       flags=frozenset({FLAG_MULTIVIEW}), synonyms=("Diameter Compare",)),
    _t("tool.area_compare", _K.AREA, "general", "menu.area_compare", _A("area_compare"), _2D,
       ru=("Сравнение площадей", "Сравнение площадей на двух клипах"),
       en=("Area compare", "Area comparison across two clips"), requires=_SP,
       flags=frozenset({FLAG_MULTIVIEW}), synonyms=("Area Compare",)),
    # ── Left ventricle ──
    _t("lv.linear_ed", _K.DISTANCE, "lv", "menu.lv2d_all_diastole", _A("lv2d_all_diastole"), _2D, results=_LV_ED,
       ru=("ЛЖ-диастола", "МЖП, КДР ЛЖ и ЗСЛЖ в диастолу (В-режим)"),
       en=("LV-sequence", "IVSD, LVEDD and LVPWD in diastole (2D)"), requires=_SP,
       flags=frozenset({FLAG_SEQUENCE}),
       synonyms=("МЖП-КДР-ЗСЛЖ (2D)", "IVSd-LVIDd-LVPWd (2D)", "lvidd", "lvedd", "кдр", "linear")),
    _t("lv.lvesd", _K.DISTANCE, "lv", "menu.lv2d_es", _A("lv2d_es"), _2D, requires=_SP,
       synonyms=("КСР (2D)", "LVIDs (2D)")),
    _t("lv.edv_a4c", _K.VOLUME, "lv", "menu.simpson_ed_kdo", _A("manual_simpson", view="A4C", phase="ED"), _2D,
       requires=_SP),
    _t("lv.esv_a4c", _K.VOLUME, "lv", "menu.simpson_es_kso", _A("manual_simpson", view="A4C", phase="ES"), _2D,
       requires=_SP),
    _t("lv.edv_a2c", _K.VOLUME, "lv", "menu.simpson_biplane_kdo", _A("manual_simpson", view="A2C", phase="ED"), _2D,
       requires=_SP),
    _t("lv.esv_a2c", _K.VOLUME, "lv", "menu.simpson_biplane_kso", _A("manual_simpson", view="A2C", phase="ES"), _2D,
       requires=_SP),
    # ── LV auto (ONNX) ──
    _t("lv.ef_bp.auto", _K.AUTO, "lv_auto", "menu.auto_ef_biplane", _A("auto_ef", view="A4C", phase="ED"), _2D,
       results=("lv.ef_bp",), ru=("ФВ ЛЖ Биплан авто", "Однокликовая биплановая фракция выброса ЛЖ (ИИ)"),
       en=("LV EF (biplane) auto", "One-click biplane LV ejection fraction (AI)"), requires=_SP,
       flags=_AI, synonyms=("ФВ Биплан Авто", "Auto EF Biplane", "auto ef", "авто фв", "biplane ef", "биплан фв")),
    _t("lv.edv_a4c.auto", _K.AUTO, "lv_auto", "menu.simpson_ed_kdo", _A("mbs_simpson", view="A4C", phase="ED"), _2D,
       results=("lv.edv_a4c",), ru=("КДО · 4-кам. авто", "КДО ЛЖ, 4-камерная позиция — автоконтур (ИИ)"),
       en=("LVEDV A4C auto", "LV end-diastolic volume, apical 4-chamber — auto contour (AI)"), requires=_SP,
       flags=_AI, synonyms=("Simpson 4C EDV", "Simpson 4C КДО", "auto", "авто", "ии")),
    _t("lv.esv_a4c.auto", _K.AUTO, "lv_auto", "menu.simpson_es_kso", _A("mbs_simpson", view="A4C", phase="ES"), _2D,
       results=("lv.esv_a4c",), ru=("КСО · 4-кам. авто", "КСО ЛЖ, 4-камерная позиция — автоконтур (ИИ)"),
       en=("LVESV A4C auto", "LV end-systolic volume, apical 4-chamber — auto contour (AI)"), requires=_SP,
       flags=_AI, synonyms=("Simpson 4C ESV", "Simpson 4C КСО", "auto", "авто", "ии")),
    _t("lv.edv_a2c.auto", _K.AUTO, "lv_auto", "menu.simpson_a2c_ed_auto", _A("mbs_simpson", view="A2C", phase="ED"), _2D,
       results=("lv.edv_a2c",), ru=("КДО · 2-кам. авто", "КДО ЛЖ, 2-камерная позиция — автоконтур (ИИ)"),
       en=("LVEDV A2C auto", "LV end-diastolic volume, apical 2-chamber — auto contour (AI)"), requires=_SP,
       flags=_AI, synonyms=("КДО 2-кам. Авто", "LVEDV 2C Auto", "a2c edv auto", "auto", "авто", "ии")),
    _t("lv.esv_a2c.auto", _K.AUTO, "lv_auto", "menu.simpson_a2c_es_auto", _A("mbs_simpson", view="A2C", phase="ES"), _2D,
       results=("lv.esv_a2c",), ru=("КСО · 2-кам. авто", "КСО ЛЖ, 2-камерная позиция — автоконтур (ИИ)"),
       en=("LVESV A2C auto", "LV end-systolic volume, apical 2-chamber — auto contour (AI)"), requires=_SP,
       flags=_AI, synonyms=("КСО 2-кам. Авто", "LVESV 2C Auto", "a2c esv auto", "auto", "авто", "ии")),
    # ── Aorta ──
    _t("av.d", _K.DISTANCE, "aorta", "menu.av", _A(None, caliper_label="AV"), _2D, requires=_SP),
    _t("ao.annulus", _K.DISTANCE, "aorta", "menu.annulus", _A(None, caliper_label="Annulus"), _2D, requires=_SP),
    _t("ao.sinus", _K.DISTANCE, "aorta", "menu.ao_sinus", _A(None, caliper_label="Ao Sinus"), _2D, requires=_SP),
    _t("ao.stj", _K.DISTANCE, "aorta", "menu.ao_junction", _A(None, caliper_label="Ao Junction"), _2D, requires=_SP),
    _t("ao.asc", _K.DISTANCE, "aorta", "menu.prox_ao", _A(None, caliper_label="Prox Ao"), _2D, requires=_SP),
    # ── Left atrium ──
    _t("la.ap", _K.DISTANCE, "la", "menu.la_lavir", _A("la_diameter"), _2D, requires=_SP),
    _t("la.lav_a4c", _K.VOLUME, "la", "menu.lav_4c", _A("lav_4c"), _2D, requires=_SP),
    _t("la.lav_a4c.ai_plus", _K.AUTO, "la", "menu.lav_4c_ai_plus", _A("lav_4c_ai_plus"), _2D, results=("la.lav_a4c",),
       ru=("ОЛП · 4-кам. ИИ+", "Объём ЛП, 4-камерная позиция — ИИ с уточнением"),
       en=("LAV A4C AI+", "LA volume, apical 4-chamber — AI with refinement"), requires=_SP, flags=_LA_AUTO,
       synonyms=("ОЛП 4C ИИ+", "LAV 4C AI+")),
    _t("la.lav_a4c.auto", _K.AUTO, "la", "menu.lav_4c_auto", _A("lav_4c_auto"), _2D, results=("la.lav_a4c",),
       ru=("ОЛП · 4-кам. ИИ", "Объём ЛП, 4-камерная позиция — ИИ"), en=("LAV A4C AI", "LA volume, apical 4-chamber — AI"),
       requires=_SP, flags=_LA_AUTO, synonyms=("ОЛП 4C ИИ", "LAV 4C AI")),
    _t("la.lav_a2c", _K.VOLUME, "la", "menu.lav_bi", _A("lav_bi"), _2D, requires=_SP),
    # ── Right atrium ──
    _t("ra.d", _K.DISTANCE, "ra", "menu.ra_diameter", _A("ra_diameter"), _2D, requires=_SP),
    _t("ra.vol", _K.VOLUME, "ra", "menu.rav_volume", _A("rav_volume"), _2D, requires=_SP),
    _t("ivc.d", _K.DISTANCE, "ra", "menu.ivc_diameter", _A(None, caliper_label="IVC"), _2D, requires=_SP),
    # ── Right ventricle ──
    _t("rv.rvot_prox", _K.DISTANCE, "rv", "menu.rv_rvot", _A(None, caliper_label="RVOT"), _2D, requires=_SP),
    _t("rv.basal", _K.DISTANCE, "rv", "menu.rv_basal", _A("rv_basal"), _2D, requires=_SP),
    _t("rv.mid", _K.DISTANCE, "rv", "menu.rv_mid", _A(None, caliper_label="RV mid"), _2D, requires=_SP),
    _t("rv.tapse", _K.DISTANCE, "rv", "menu.rv_tapse", _A("rv_tapse"), frozenset({CTX_M, CTX_2D}),
       requires=frozenset({REQ_MMODE})),
    _t("rv.s_prime", _K.PEAK, "rv", "menu.s_prime_rv", _A("rv_s_prime"), _TDI, requires=_DC),
    _t("rv.fac", _K.AREA, "rv", "menu.rv_fac", _A("rv_fac", view="A4C"), _2D, requires=_SP),
    # ── Diastolic function ──
    _t("mv.inflow", _K.PEAK, "diastolic", "menu.mitral_inflow", _A("doppler_mitral_inflow"), _PW, results=_MI,
       ru=("Митральный поток", "Митральный поток: E, DT, A"), en=("Mitral inflow", "Mitral inflow: E, DT, A"),
       requires=_DC, flags=frozenset({FLAG_SEQUENCE}), synonyms=("Mitral Inflow", "e/a")),
    _t("mv.e", _K.PEAK, "diastolic", "menu.peak_e", _A(None, doppler_peak="E"), _PW, requires=_DC),
    _t("mv.a", _K.PEAK, "diastolic", "menu.peak_a", _A(None, doppler_peak="A"), _PW, requires=_DC),
    _t("mv.dt", _K.INTERVAL, "diastolic", "menu.dt", _A(None, doppler_interval="DT"), _PW, requires=_DC),
    _t("tdi.e_sept", _K.PEAK, "diastolic", "menu.e_sept", _A(None, doppler_peak="e_sept"), _TDI, requires=_DC),
    _t("tdi.e_lat", _K.PEAK, "diastolic", "menu.e_lat", _A(None, doppler_peak="e_lat"), _TDI, requires=_DC),
    _t("lv.ivrt", _K.INTERVAL, "diastolic", "menu.ivrt", _A(None, doppler_interval="IVRT"), _PW, requires=_DC),
    # ── MV / AV Doppler ──
    _t("mv.vmax", _K.PEAK, "mv_av", "menu.mv_vmax", _A(None, doppler_peak="MV Vmax"), _CW, requires=_DC),
    _t("mv.vti", _K.TRACE, "mv_av", "menu.mv_vti", _A(None, doppler_trace="MV VTI"), _CW, requires=_DC),
    _t("mv.vti.auto", _K.AUTO, "mv_av", "menu.trace_auto_mv",
       _A("doppler_trace_auto", doppler_trace="MV VTI"), _CW, results=("mv.vti",),
       ru=("Автотрасса VTI МК", "Автоматическая трассировка VTI МК"),
       en=("Auto-trace MV VTI", "Automatic MV VTI trace"), requires=_DC,
       synonyms=("Автотрассировка МК VTI", "auto")),
    _t("mv.pht", _K.INTERVAL, "mv_av", "menu.mv_pht", _A(None, doppler_interval="MV PHT"), _CW, requires=_DC),
    _t("mv.pisa_r", _K.DISTANCE, "mv_av", "menu.pisa_ms", _A(None, caliper_label="PISA MS"), _2D, requires=_SP),
    _t("mr.vc", _K.DISTANCE, "mv_av", "menu.mr_vc", _A(None, caliper_label="MR VC"), _2D, results=("mr.vc",), requires=_SP),
    _t("mr.vmax", _K.PEAK, "mv_av", "menu.mr_vmax", _A(None, doppler_peak="MR Vmax"), _CW, requires=_DC),
    _t("mr.vti", _K.TRACE, "mv_av", "menu.mr_vti", _A(None, doppler_trace="MR VTI"), _CW, requires=_DC),
    _t("mr.vti.auto", _K.AUTO, "mv_av", "menu.trace_auto_mr",
       _A("doppler_trace_auto", doppler_trace="MR VTI"), _CW, results=("mr.vti",),
       ru=("Автотрасса VTI МР", "Автоматическая трассировка VTI МР"),
       en=("Auto-trace MR VTI", "Automatic MR VTI trace"), requires=_DC,
       synonyms=("Автотрассировка МР VTI", "auto")),
    _t("mr.dpdt", _K.INTERVAL, "mv_av", "menu.mr_dpdt", _A(None, doppler_interval="MR dP/dt"), _CW, requires=_DC),
    _t("mr.pisa_r", _K.DISTANCE, "mv_av", "menu.pisa_mr", _A(None, caliper_label="PISA MR"), _2D, requires=_SP),
    _t("av.vmax", _K.PEAK, "mv_av", "menu.av_vmax", _A(None, doppler_peak="AV Vmax"), _CW, requires=_DC),
    _t("av.vti", _K.TRACE, "mv_av", "menu.av_vti", _A(None, doppler_trace="AV VTI"), _CW, requires=_DC),
    _t("av.vti.auto_direct", _K.AUTO, "mv_av", "menu.trace_auto_av",
       _A("doppler_trace_auto", doppler_trace="AV VTI"), _CW, results=("av.vti",),
       ru=("Автотрасса VTI АК (прямая)", "Автоматическая трассировка VTI АК (прямой вызов)"),
       en=("Auto-trace AV VTI direct", "Automatic AV VTI trace (direct)"), requires=_DC,
       synonyms=("Автотрассировка АК VTI прямая", "auto_direct", "Автотрассировка АК VTI", "Auto-trace AV VTI")),
    _t("av.vti.auto", _K.AUTO, "mv_av", "menu.trace_auto_region_av",
       _A("doppler_trace_auto_region", doppler_trace="AV VTI"), _CW, results=("av.vti",),
       ru=("Автотрасса VTI АК", "Автоматическая трассировка VTI АК в выбранной области"),
       en=("Auto-trace AV VTI", "Automatic AV VTI trace in a selected region"), requires=_DC,
       synonyms=("Автотрассировка АК VTI", "auto", "Автотрассировка АК VTI (регион)", "Auto-trace AV VTI (region)")),
    _t("av.at", _K.INTERVAL, "mv_av", "menu.av_at", _A(None, doppler_interval="AV AT"), _CW, requires=_DC),
    _t("av.et", _K.INTERVAL, "mv_av", "menu.av_et", _A(None, doppler_interval="AV ET"), _CW, requires=_DC),
    _t("lvot.vmax", _K.PEAK, "mv_av", "menu.lvot_vmax", _A(None, doppler_peak="LVOT Vmax"), _PW, requires=_DC),
    _t("lvot.vti", _K.TRACE, "mv_av", "menu.lvot_vti", _A(None, doppler_trace="LVOT VTI"), _PW, requires=_DC),
    _t("lvot.vti.auto", _K.AUTO, "mv_av", "menu.trace_auto_lvot",
       _A("doppler_trace_auto", doppler_trace="LVOT VTI"), _PW, results=("lvot.vti",),
       ru=("Автотрасса VTI ВТЛЖ", "Автоматическая трассировка VTI выносящего тракта ЛЖ"),
       en=("Auto-trace LVOT VTI", "Automatic LVOT VTI trace"), requires=_DC,
       synonyms=("Автотрассировка ВТЛЖ VTI", "auto", "Автотрассировка ЛОК VTI")),
    _t("ar.vc", _K.DISTANCE, "mv_av", "menu.ar_vc", _A(None, caliper_label="AR VC"), _2D, results=("ar.vc",), requires=_SP),
    _t("ar.jet.diameter_compare", _K.ACTION, "mv_av", "menu.ar_jet_diameter_compare", _A("ar_jet_diameter_compare"), _2D, results=("ar.jet_d1", "lvot.d", "ar.jet_d_ratio"), ru=("Сравн. ширин АР", "Сравнение ширины струи аортальной регургитации с шириной ВТЛЖ"), en=("AR jet/LVOT width", "Compare the AR jet width with the LVOT width"), requires=_SP),
    _t("ar.jet.area_compare", _K.ACTION, "mv_av", "menu.ar_jet_area_compare", _A("ar_jet_area_compare"), _2D, results=("ar.jet_s1", "lvot.s", "ar.jet_s_ratio"), ru=("Сравн. площадей АР", "Сравнение площади струи аортальной регургитации с площадью ВТЛЖ"), en=("AR jet/LVOT area", "Compare the AR jet area with the LVOT area"), requires=_SP),
    _t("ar.vmax", _K.PEAK, "mv_av", "menu.ar_vmax", _A(None, doppler_peak="AR Vmax"), _CW, requires=_DC),
    _t("ar.vti", _K.TRACE, "mv_av", "menu.ar_vti", _A(None, doppler_trace="AR VTI"), _CW, requires=_DC),
    _t("ar.vti.auto", _K.AUTO, "mv_av", "menu.trace_auto_ar",
       _A("doppler_trace_auto", doppler_trace="AR VTI"), _CW, results=("ar.vti",),
       ru=("Автотрасса VTI АР", "Автоматическая трассировка VTI АР"),
       en=("Auto-trace AR VTI", "Automatic AR VTI trace"), requires=_DC,
       synonyms=("Автотрассировка АР VTI", "auto")),
    _t("ar.pht", _K.INTERVAL, "mv_av", "menu.ar_pht", _A(None, doppler_interval="AR PHT"), _CW, requires=_DC),
    _t("ar.reversal_edv", _K.PEAK, "mv_av", "menu.ar_reversal_edv", _A(None, doppler_peak="AR Reversal EDV"), _PW, requires=_DC),
    _t("mr.pv_s_reversal", _K.PEAK, "mv_av", "menu.mr_pv_s_reversal", _A(None, doppler_peak="MR PV S Reversal"), _PW, requires=_DC),
    _t("ar.pisa_r", _K.DISTANCE, "mv_av", "menu.pisa_ar", _A(None, caliper_label="PISA AR"), _2D, requires=_SP),
    _t("lvot.d", _K.DISTANCE, "mv_av", "menu.lvotd", _A(None, caliper_label="LVOTd"), _2D, requires=_SP),
    _t("mv.d", _K.DISTANCE, "mv_av", "menu.mvd", _A(None, caliper_label="MVd"), _2D, requires=_SP),
    # ── TV / PV Doppler ──
    _t("tv.vmax", _K.PEAK, "tv_pv", "menu.tv_vmax", _A(None, doppler_peak="TV Vmax"), _CW, requires=_DC),
    _t("tv.vti", _K.TRACE, "tv_pv", "menu.tv_vti", _A(None, doppler_trace="TV VTI"), _CW, requires=_DC),
    _t("tv.vti.auto", _K.AUTO, "tv_pv", "menu.trace_auto_tv",
       _A("doppler_trace_auto", doppler_trace="TV VTI"), _CW, results=("tv.vti",),
       ru=("Автотрасса VTI ТК", "Автоматическая трассировка VTI ТК"),
       en=("Auto-trace TV VTI", "Automatic TV VTI trace"), requires=_DC,
       synonyms=("Автотрассировка ТК VTI", "auto", "Автотрассировка ТПК VTI")),
    _t("tv.pht", _K.INTERVAL, "tv_pv", "menu.tv_pht", _A(None, doppler_interval="TV PHT"), _CW, requires=_DC),
    _t("tr.hv_s_reversal", _K.PEAK, "tv_pv", "menu.tr_hv_s_reversal", _A(None, doppler_peak="TR HV S Reversal"), _PW, requires=_DC),
    _t("pr.pa_d_reversal", _K.PEAK, "tv_pv", "menu.pr_pa_d_reversal", _A(None, doppler_peak="PR PA D Reversal"), _PW, requires=_DC),
    _t("tr.pisa_r", _K.DISTANCE, "tv_pv", "menu.pisa_tr", _A(None, caliper_label="PISA TR"), _2D, requires=_SP),
    _t("tr.vc", _K.DISTANCE, "tv_pv", "menu.tr_vc", _A(None, caliper_label="TR VC"), _2D, results=("tr.vc",), requires=_SP),
    _t("tr.vmax", _K.PEAK, "tv_pv", "menu.tr_vmax", _A(None, doppler_peak="TR Vmax"), _CW, requires=_DC),
    _t("tr.vti", _K.TRACE, "tv_pv", "menu.tr_vti", _A(None, doppler_trace="TR VTI"), _CW, requires=_DC),
    _t("tr.vti.auto_direct", _K.AUTO, "tv_pv", "menu.trace_auto_tr",
       _A("doppler_trace_auto", doppler_trace="TR VTI"), _CW, results=("tr.vti",),
       ru=("Автотрасса VTI ТР (прямая)", "Автоматическая трассировка VTI ТР (прямой вызов)"),
       en=("Auto-trace TR VTI direct", "Automatic TR VTI trace (direct)"), requires=_DC,
       synonyms=("Автотрассировка ТР VTI прямая", "auto_direct", "Автотрассировка ТР VTI", "Auto-trace TR VTI")),
    _t("tr.dpdt", _K.INTERVAL, "tv_pv", "menu.tr_dpdt", _A(None, doppler_interval="TR dP/dt"), _CW, requires=_DC),
    _t("tr.vti.auto", _K.AUTO, "tv_pv", "menu.trace_auto_region_tr",
       _A("doppler_trace_auto_region", doppler_trace="TR VTI"), _CW, results=("tr.vti",),
       ru=("Автотрасса VTI ТР", "Автоматическая трассировка VTI ТР в выбранной области"),
       en=("Auto-trace TR VTI", "Automatic TR VTI trace in a selected region"), requires=_DC,
       synonyms=("Автотрассировка ТР VTI", "auto", "Автотрассировка ТР VTI (регион)", "Auto-trace TR VTI (region)")),
    _t("pv.vmax", _K.PEAK, "tv_pv", "menu.pv_vmax", _A(None, doppler_peak="PV Vmax"), _CW, requires=_DC),
    _t("pv.vti", _K.TRACE, "tv_pv", "menu.pv_vti", _A(None, doppler_trace="PV VTI"), _CW, requires=_DC),
    _t("pv.vti.auto", _K.AUTO, "tv_pv", "menu.trace_auto_pv",
       _A("doppler_trace_auto", doppler_trace="PV VTI"), _CW, results=("pv.vti",),
       ru=("Автотрасса VTI ЛК", "Автоматическая трассировка VTI ЛК"),
       en=("Auto-trace PV VTI", "Automatic PV VTI trace"), requires=_DC,
       synonyms=("Автотрассировка ЛК VTI", "auto", "Автотрассировка ПК VTI")),
    _t("rvot.vmax", _K.PEAK, "tv_pv", "menu.rvot_vmax", _A(None, doppler_peak="RVOT Vmax"), _PW, requires=_DC),
    _t("rvot.vti", _K.TRACE, "tv_pv", "menu.rvot_vti", _A(None, doppler_trace="RVOT VTI"), _PW, requires=_DC),
    _t("rvot.vti.auto", _K.AUTO, "tv_pv", "menu.trace_auto_rvot",
       _A("doppler_trace_auto", doppler_trace="RVOT VTI"), _PW, results=("rvot.vti",),
       ru=("Автотрасса VTI ВТПЖ", "Автоматическая трассировка VTI выносящего тракта ПЖ"),
       en=("Auto-trace RVOT VTI", "Automatic RVOT VTI trace"), requires=_DC,
       synonyms=("Автотрассировка ВТПЖ VTI", "auto", "Автотрассировка ПОК VTI")),
    _t("rvot.d", _K.DISTANCE, "tv_pv", "menu.rvotd", _A(None, caliper_label="RVOTd"), _2D, requires=_SP),
    _t("rvot.at", _K.INTERVAL, "tv_pv", "menu.rvot_at", _A(None, doppler_interval="RVOT AT"), _PW, requires=_DC),
    _t("pr.jet_width", _K.DISTANCE, "tv_pv", "menu.pr_jet_width", _A(None, caliper_label="PR Jet Width"), _2D, requires=_SP),
    _t("pr.annulus_width", _K.DISTANCE, "tv_pv", "menu.pr_annulus_width", _A(None, caliper_label="PR Annulus Width"), _2D, requires=_SP),
    _t("pr.vc", _K.DISTANCE, "tv_pv", "menu.pr_vc", _A(None, caliper_label="PR VC"), _2D, results=("pr.vc",), requires=_SP),
    _t("pr.vmax", _K.PEAK, "tv_pv", "menu.pr_vmax", _A(None, doppler_peak="PR Vmax"), _CW, requires=_DC),
    _t("pr.vti", _K.TRACE, "tv_pv", "menu.pr_vti", _A(None, doppler_trace="PR VTI"), _CW, requires=_DC),
    _t("pr.vti.auto", _K.AUTO, "tv_pv", "menu.trace_auto_pr",
       _A("doppler_trace_auto", doppler_trace="PR VTI"), _CW, results=("pr.vti",),
       ru=("Автотрасса VTI ЛР", "Автоматическая трассировка VTI ЛР"),
       en=("Auto-trace PR VTI", "Automatic PR VTI trace"), requires=_DC,
       synonyms=("Автотрассировка ПР VTI", "auto")),
    _t("pr.pht", _K.INTERVAL, "tv_pv", "menu.pr_pht", _A(None, doppler_interval="PR PHT"), _CW, requires=_DC),
    # ── Strain (experimental) ──
    _t("ste.view_a4c", _K.ACTION, "strain", "menu.strain_pos_a4c", _A("ste_view_a4c"), _2D,
       ru=("Позиция 4-кам.", "Стрейн: апикальная 4-камерная позиция"), en=("A4C view", "Strain: apical 4-chamber view"),
       flags=_STRAIN, synonyms=("Позиция A4C", "Position A4C")),
    _t("ste.view_a2c", _K.ACTION, "strain", "menu.strain_pos_a2c", _A("ste_view_a2c"), _2D,
       ru=("Позиция 2-кам.", "Стрейн: апикальная 2-камерная позиция"), en=("A2C view", "Strain: apical 2-chamber view"),
       flags=_STRAIN, synonyms=("Позиция A2C", "Position A2C")),
    _t("ste.view_a3c", _K.ACTION, "strain", "menu.strain_pos_a3c", _A("ste_view_a3c"), _2D,
       ru=("Позиция 3-кам.", "Стрейн: апикальная 3-камерная позиция"), en=("A3C view", "Strain: apical 3-chamber view"),
       flags=_STRAIN, synonyms=("Позиция A3C", "Position A3C")),
    _t("ste.run", _K.AUTO, "strain", "menu.speckle_tracking", _A("speckle_tracking", view="A4C"), _2D,
       results=("lv.gls",), ru=("Спекл-трекинг", "Спекл-трекинг: продольная деформация ЛЖ"),
       en=("Speckle tracking", "Speckle tracking: LV longitudinal strain"), requires=_SP, flags=_STRAIN,
       synonyms=("Speckle Tracking", "ste", "gls", "стрейн")),
    # А.6/А.7: the LA roof-arc and RV free-wall strain traces live in the same
    # «Стрейн» section as the LV STE tools (user feedback, issue #643/#641
    # follow-up): one experimental section hides and shows them together.
    _t("la.strain", _K.PEAK, "strain", "menu.la_strain_trace", _A("la_strain", view="A4C"), _2D,
       results=("la.lasr", "la.lascd", "la.lasct"), requires=_SP, flags=_STRAIN,
       ru=("Стрейн ЛП", "Стрейн ЛП: резервуар/проводник/бустер"),
       en=("LA strain", "LA strain: reservoir/conduit/booster"),
       synonyms=("LA strain", "LA contour (strain)", "стрейн ЛП", "Контур ЛП (стрейн)")),
    _t("rv.gls", _K.PEAK, "strain", "menu.rv_free_wall", _A("rv_free_wall", view="A4C"), _2D, requires=_SP,
       flags=_STRAIN, ru=("Стрейн ПЖ", "Стрейн ПЖ: свободная стенка"),
       en=("RV strain", "RV strain: free wall"),
       synonyms=("RV strain", "RV free wall", "стрейн ПЖ", "Стенка ПЖ (стрейн)")),
    # ── Vessels ──
    _t("vessel.psv_edv", _K.PEAK, "vessels", "menu.vessel_psv_edv", _A("vessel_psv_edv", vessel=True), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("Vps / Ved", "Пиковая систолическая и конечная диастолическая скорость"),
       en=("PSV / EDV", "Peak systolic and end-diastolic velocity"), requires=_DC, flags=frozenset({FLAG_SEQUENCE}),
       synonyms=("PSV/EDV", "ПСС", "КДС")),
    _t("vessel.trace_up", _K.AUTO, "vessels", "menu.vessel_auto_trace_up", _A("vessel_auto_trace_up", vessel=True),
       _VES, results=("vessel.psv", "vessel.edv"), ru=("Автотрасса вверх", "Автотрассировка спектра выше изолинии"),
       en=("Auto-trace up", "Automatic trace above the baseline"), requires=_DC, synonyms=("Auto-Trace Вверх",)),
    _t("vessel.trace_down", _K.AUTO, "vessels", "menu.vessel_auto_trace_down",
       _A("vessel_auto_trace_down", vessel=True), _VES, results=("vessel.psv", "vessel.edv"),
       ru=("Автотрасса вниз", "Автотрассировка спектра ниже изолинии"),
       en=("Auto-trace down", "Automatic trace below the baseline"), requires=_DC, synonyms=("Auto-Trace Вниз",)),
    _t("vessel.average", _K.ACTION, "vessels", "menu.vessel_average", _A("vessel_average", vessel=True), _VES,
       ru=("Среднее по 3 циклам", "Усреднение по трём сердечным циклам"),
       en=("Average 3 cycles", "Average over three cardiac cycles")),
    _t("vessel.stenosis_d", _K.DISTANCE, "vessels", "menu.vessel_stenosis_diameter",
       _A("vessel_stenosis_diameter", vessel=True), _2D | _VES_SPATIAL, requires=_SP),
    _t("vessel.stenosis_area", _K.AREA, "vessels", "menu.vessel_stenosis_area",
       _A("vessel_stenosis_area", vessel=True), _2D | _VES_SPATIAL, requires=_SP),
    _t("vessel.clear", _K.ACTION, "vessels", "menu.vessel_clear", _A("vessel_clear", vessel=True), _VES,
       ru=("Очистить", "Очистить измерения сосуда"), en=("Clear", "Clear the vessel measurements")),
    _t("vessel.accept", _K.ACTION, "vessels", "menu.vessel_accept", _A("vessel_accept", vessel=True), _VES,
       ru=("Принять", "Принять измерения сосуда"), en=("Accept", "Accept the vessel measurements")),
    # ── M-mode ──
    _t("mmode.anatomic", _K.ACTION, "mmode", "menu.mmode_anatomic", _A("mmode"), _2D,
       ru=("Анатомический М-режим", "Построить анатомический М-режим по линии"),
       en=("Anatomic M-mode", "Build an anatomic M-mode along a line"), synonyms=("Anatomic M-Mode",)),
    _t("mmode.caliper", _K.DISTANCE, "mmode", "menu.mmode_caliper", _A("mmode_caliper"), _MM,
       ru=("Калипер М-режима", "Линейное измерение в М-режиме"), en=("M-mode caliper", "M-mode linear caliper"),
       requires=_MC, synonyms=("M-Mode Caliper",)),
    _t("mmode.time_hr", _K.INTERVAL, "mmode", "menu.mmode_time_hr", _A("mmode_time_hr"), _MM, results=("hr",),
       ru=("Время / ЧСС", "Интервал времени и ЧСС в М-режиме"), en=("Time / HR", "Time interval and heart rate in M-mode"),
       requires=_MC, flags=_HR),
    _t("lv.linear_ed.m", _K.DISTANCE, "mmode", "menu.teichholz_ed", _A("teichholz_ed"), _MM, results=_LV_ED,
       ru=("ЛЖ-диастола", "МЖП, КДР ЛЖ и ЗСЛЖ в диастолу (М-режим)"),
       en=("LV-sequence", "IVSD, LVEDD and LVPWD in diastole (M-mode)"), requires=_MC,
       flags=frozenset({FLAG_SEQUENCE, FLAG_CARDIAC}), synonyms=("МЖП-КДР-ЗСЛЖ", "IVSd-LVIDd-LVPWd", "teichholz", "тейхольц")),
    _t("lv.lvesd.m", _K.DISTANCE, "mmode", "menu.teichholz_es", _A("teichholz_es"), _MM, results=("lv.lvesd",),
       ru=("КСР ЛЖ", "Конечно-систолический размер ЛЖ (М-режим)"), en=("LVESD", "LV end-systolic dimension (M-mode)"),
       requires=_MC, flags=frozenset({FLAG_CARDIAC}), synonyms=("КСР", "LVIDs", "teichholz")),
    _t("ivc.d_exp", _K.DISTANCE, "mmode", "menu.ivc_exp", _A("ivc_mmode_expir"), _MM,
       ru=("НПВ выдох", "Диаметр НПВ на выдохе (М-режим)"),
       en=("IVC expiration", "IVC diameter at expiration (M-mode)"), requires=_MC,
       flags=frozenset({FLAG_CARDIAC}), synonyms=("НПВ на выдохе", "IVC exp")),
    _t("ivc.d_insp", _K.DISTANCE, "mmode", "menu.ivc_insp", _A("ivc_mmode_insp"), _MM,
       ru=("НПВ вдох", "Диаметр НПВ на вдохе (М-режим)"),
       en=("IVC inspiration", "IVC diameter at inspiration (M-mode)"), requires=_MC,
       flags=frozenset({FLAG_CARDIAC}), synonyms=("НПВ на вдохе", "IVC insp")),
    # ── Abdominal organs (ОБП + почки) ──
    _t("liver.llt", _K.DISTANCE, "abdomen", "menu.liver_llt", _A(None, caliper_label="LIV-LL"), _2D, requires=_SP),
    _t("liver.rlt", _K.DISTANCE, "abdomen", "menu.liver_rlt", _A(None, caliper_label="LIV-RL"), _2D, requires=_SP),
    _t("liver.kvr", _K.DISTANCE, "abdomen", "menu.liver_kvr", _A(None, caliper_label="LIV-KVR"), _2D, requires=_SP),
    _t("gallbladder.length", _K.DISTANCE, "abdomen", "menu.gb_length", _A(None, caliper_label="GB-L"), _2D, requires=_SP),
    _t("gallbladder.width", _K.DISTANCE, "abdomen", "menu.gb_width", _A(None, caliper_label="GB-W"), _2D, requires=_SP),
    _t("gallbladder.wall", _K.DISTANCE, "abdomen", "menu.gb_wall", _A(None, caliper_label="GB-WALL"), _2D, requires=_SP),
    _t("portal_vein.diameter", _K.DISTANCE, "abdomen", "menu.portal_vein", _A(None, caliper_label="PV"), _2D, requires=_SP),
    _t("bile_duct.diameter", _K.DISTANCE, "abdomen", "menu.bile_duct", _A(None, caliper_label="CBD"), _2D, requires=_SP),
    _t("pancreas.head", _K.DISTANCE, "abdomen", "menu.pancreas_head", _A(None, caliper_label="PANC-H"), _2D, requires=_SP),
    _t("pancreas.body", _K.DISTANCE, "abdomen", "menu.pancreas_body", _A(None, caliper_label="PANC-B"), _2D, requires=_SP),
    _t("pancreas.tail", _K.DISTANCE, "abdomen", "menu.pancreas_tail", _A(None, caliper_label="PANC-T"), _2D, requires=_SP),
    _t("pancreas.duct", _K.DISTANCE, "abdomen", "menu.pancreas_duct", _A(None, caliper_label="PANC-D"), _2D, requires=_SP),
    _t("spleen.length", _K.DISTANCE, "abdomen", "menu.spleen_length", _A(None, caliper_label="SPL-L"), _2D, requires=_SP),
    _t("spleen.width", _K.DISTANCE, "abdomen", "menu.spleen_width", _A(None, caliper_label="SPL-W"), _2D, requires=_SP),
    _t("abd_aorta.diameter", _K.DISTANCE, "abdomen", "menu.abd_aorta", _A(None, caliper_label="AA"), _2D, requires=_SP),
    _t("kidney.right_length", _K.DISTANCE, "kidney", "menu.kidney_r_length", _A(None, caliper_label="RK-L"), _2D, requires=_SP),
    _t("kidney.right_width", _K.DISTANCE, "kidney", "menu.kidney_r_width", _A(None, caliper_label="RK-W"), _2D, requires=_SP),
    _t("kidney.right_thickness", _K.DISTANCE, "kidney", "menu.kidney_r_thickness", _A(None, caliper_label="RK-T"), _2D, requires=_SP),
    _t("kidney.right_parenchyma", _K.DISTANCE, "kidney", "menu.kidney_r_parenchyma", _A(None, caliper_label="RK-PAR"), _2D, requires=_SP),
    _t("kidney.right_sinus", _K.DISTANCE, "kidney", "menu.kidney_r_sinus", _A(None, caliper_label="RK-SIN"), _2D, requires=_SP),
    _t("vessel.renal_right", _K.PEAK, "kidney", "menu.vessel_renal_right",
       _A("vessel_psv_edv", vessel=True, caliper_label="RA-R"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("ПА почечная правая", "Показатели почечной артерии справа (ПСС/КДС/ИР)"),
       en=("R renal artery", "Right renal artery flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
    _t("kidney.left_length", _K.DISTANCE, "kidney", "menu.kidney_l_length", _A(None, caliper_label="LK-L"), _2D, requires=_SP),
    _t("kidney.left_width", _K.DISTANCE, "kidney", "menu.kidney_l_width", _A(None, caliper_label="LK-W"), _2D, requires=_SP),
    _t("kidney.left_thickness", _K.DISTANCE, "kidney", "menu.kidney_l_thickness", _A(None, caliper_label="LK-T"), _2D, requires=_SP),
    _t("kidney.left_parenchyma", _K.DISTANCE, "kidney", "menu.kidney_l_parenchyma", _A(None, caliper_label="LK-PAR"), _2D, requires=_SP),
    _t("kidney.left_sinus", _K.DISTANCE, "kidney", "menu.kidney_l_sinus", _A(None, caliper_label="LK-SIN"), _2D, requires=_SP),
    _t("vessel.renal_left", _K.PEAK, "kidney", "menu.vessel_renal_left",
       _A("vessel_psv_edv", vessel=True, caliper_label="RA-L"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("ПА почечная левая", "Показатели почечной артерии слева (ПСС/КДС/ИР)"),
       en=("L renal artery", "Left renal artery flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
    _t("bladder.length", _K.DISTANCE, "kidney", "menu.bladder_length", _A(None, caliper_label="BL-L"), _2D, requires=_SP),
    _t("bladder.width", _K.DISTANCE, "kidney", "menu.bladder_width", _A(None, caliper_label="BL-W"), _2D, requires=_SP),
    _t("bladder.depth", _K.DISTANCE, "kidney", "menu.bladder_depth", _A(None, caliper_label="BL-D"), _2D, requires=_SP),
    _t("bladder.height", _K.DISTANCE, "kidney", "menu.bladder_height", _A(None, caliper_label="BL-H"), _2D, requires=_SP),
    _t("bladder.wall", _K.DISTANCE, "kidney", "menu.bladder_wall", _A(None, caliper_label="BL-WALL"), _2D, requires=_SP),
    # ── Thyroid (item 3) ──
    _t("thyroid.r_thick", _K.DISTANCE, "thyroid", "menu.thyroid_r_thick", _A(None, caliper_label="TH-R-TH"), _2D, requires=_SP),
    _t("thyroid.r_width", _K.DISTANCE, "thyroid", "menu.thyroid_r_width", _A(None, caliper_label="TH-R-W"), _2D, requires=_SP),
    _t("thyroid.r_height", _K.DISTANCE, "thyroid", "menu.thyroid_r_height", _A(None, caliper_label="TH-R-H"), _2D, requires=_SP),
    _t("thyroid.l_thick", _K.DISTANCE, "thyroid", "menu.thyroid_l_thick", _A(None, caliper_label="TH-L-TH"), _2D, requires=_SP),
    _t("thyroid.l_width", _K.DISTANCE, "thyroid", "menu.thyroid_l_width", _A(None, caliper_label="TH-L-W"), _2D, requires=_SP),
    _t("thyroid.l_height", _K.DISTANCE, "thyroid", "menu.thyroid_l_height", _A(None, caliper_label="TH-L-H"), _2D, requires=_SP),
    _t("thyroid.isthmus", _K.DISTANCE, "thyroid", "menu.thyroid_isthmus", _A(None, caliper_label="TH-IST"), _2D, requires=_SP),
    # ── Fetal biometry (plan А.12, issue #650) — gestational-age Z-scores ──
    _t("fetal.ao_root", _K.DISTANCE, "fetal", "menu.fetal_ao_root", _A(None, caliper_label="FET-AO"), _2D, requires=_SP),
    _t("fetal.pa", _K.DISTANCE, "fetal", "menu.fetal_pa", _A(None, caliper_label="FET-PA"), _2D, requires=_SP),
    _t("fetal.lv_dia", _K.DISTANCE, "fetal", "menu.fetal_lv_dia", _A(None, caliper_label="FET-LV"), _2D, requires=_SP),
    _t("fetal.rv_dia", _K.DISTANCE, "fetal", "menu.fetal_rv_dia", _A(None, caliper_label="FET-RV"), _2D, requires=_SP),
    # ── Carotid intima-media thickness (item 4) ──
    _t("cca.imt_right", _K.DISTANCE, "precerebral", "menu.imt_right", _A(None, caliper_label="IMT-R"), _2D, requires=_SP),
    _t("cca.imt_left", _K.DISTANCE, "precerebral", "menu.imt_left", _A(None, caliper_label="IMT-L"), _2D, requires=_SP),
    #: Semi-automatic far-wall IMT (#558): a launcher for the research overlay
    #: editor.  It produces the same IMT-R/L measurements as the manual caliper
    #: tools, but via two editable boundaries plus explicit confirmation.
    _t("cca.imt_semiauto", _K.ACTION, "precerebral", "menu.imt_semiauto", _A("imt_semiauto"), _2D,
        results=("cca.imt_right", "cca.imt_left"),
        ru=("Полуавтоматический КИМ ОСА", "Полуавтоматическое измерение толщины интима-медиа ОСА"),
        en=("Semi-auto CCA IMT", "Semi-automatic carotid intima-media thickness"),
        requires=_SP),
    # ── Named-artery Doppler indicators (item 4) ──
    _t("vessel.bct", _K.PEAK, "precerebral", "menu.vessel_bct",
       _A("vessel_psv_edv", vessel=True, caliper_label="BCT"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("БЦС", "Показатели БЦС (ПСС/КДС/ИР)"),
       en=("BCT", "Brachiocephalic trunk flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
    _t("vessel.cca_right", _K.PEAK, "precerebral", "menu.vessel_cca_right",
       _A("vessel_psv_edv", vessel=True, caliper_label="CCA-R"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("ОСА правая", "Показатели ОСА справа (ПСС/КДС/ИР)"),
       en=("R CCA", "Right common carotid flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
    _t("vessel.cca_left", _K.PEAK, "precerebral", "menu.vessel_cca_left",
       _A("vessel_psv_edv", vessel=True, caliper_label="CCA-L"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("ОСА левая", "Показатели ОСА слева (ПСС/КДС/ИР)"),
       en=("L CCA", "Left common carotid flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
    _t("vessel.ica_right", _K.PEAK, "precerebral", "menu.vessel_ica_right",
       _A("vessel_psv_edv", vessel=True, caliper_label="ICA-R"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("ВСА правая", "Показатели ВСА справа (ПСС/КДС/ИР)"),
       en=("R ICA", "Right internal carotid flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
    _t("vessel.ica_left", _K.PEAK, "precerebral", "menu.vessel_ica_left",
       _A("vessel_psv_edv", vessel=True, caliper_label="ICA-L"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("ВСА левая", "Показатели ВСА слева (ПСС/КДС/ИР)"),
       en=("L ICA", "Left internal carotid flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
    _t("vessel.eca_right", _K.PEAK, "precerebral", "menu.vessel_eca_right",
       _A("vessel_psv_edv", vessel=True, caliper_label="ECA-R"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("НСА правая", "Показатели НСА справа (ПСС/КДС/ИР)"),
       en=("R ECA", "Right external carotid flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
    _t("vessel.eca_left", _K.PEAK, "precerebral", "menu.vessel_eca_left",
       _A("vessel_psv_edv", vessel=True, caliper_label="ECA-L"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("НСА левая", "Показатели НСА слева (ПСС/КДС/ИР)"),
       en=("L ECA", "Left external carotid flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
    _t("vessel.va_right", _K.PEAK, "precerebral", "menu.vessel_va_right",
       _A("vessel_psv_edv", vessel=True, caliper_label="VA-R"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("ПА позвоночная правая", "Показатели позвоночной артерии справа (ПСС/КДС/ИР)"),
       en=("R vertebral", "Right vertebral artery flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
    _t("vessel.va_left", _K.PEAK, "precerebral", "menu.vessel_va_left",
       _A("vessel_psv_edv", vessel=True, caliper_label="VA-L"), _VES,
       results=("vessel.psv", "vessel.edv"), ru=("ПА позвоночная левая", "Показатели позвоночной артерии слева (ПСС/КДС/ИР)"),
       en=("L vertebral", "Left vertebral artery flow indices"), requires=_DC, flags=frozenset({FLAG_SEQUENCE})),
)  # fmt: skip

CATALOG: Mapping[str, ToolSpec] = MappingProxyType({t.id: t for t in _TOOL_LIST})

#: ``legacy tool_id`` (layout v2) → stable catalog id.
LEGACY_ALIASES: Mapping[str, str] = MappingProxyType(
    {legacy: tool.id for tool in _TOOL_LIST for legacy in tool.legacy_ids}
)


def tools_in_section(section_id: str) -> tuple[ToolSpec, ...]:
    """Tools of a built-in section, in the default order."""
    tools = [tool for tool in _TOOL_LIST if tool.section == section_id]
    if section_id in {"mv_av", "tv_pv"}:
        # Present Doppler measures by metric across anatomy: manual VTI, auto
        # VTI, Vmax, then the remaining intervals/distances/actions.
        def doppler_order(tool: ToolSpec) -> int:
            tool_id = tool.id
            if tool_id.endswith(".vti"):
                group = 0
            elif ".vti.auto" in tool_id:
                group = 1
            elif tool.payload.doppler_peak:
                group = 2
            else:
                group = 3
            return group

        tools.sort(key=doppler_order)
    return tuple(tools)


def catalog_id_for_legacy(legacy_id: str) -> str | None:
    """Stable id for a layout-v2 ``tool_id``; ``None`` when unknown."""
    return LEGACY_ALIASES.get(legacy_id)


#: Internal caliper label (``LinearMeasurement.label``) → measurement id.
#: The viewer stores fixed labels (``IVSd``/``LVEDD``…); this map is the single
#: source for the projection of protocols and the report (D-11/D-12) so the two
#: directions never drift.
CALIPER_TO_MEASUREMENT: Mapping[str, str] = MappingProxyType(
    {
        "IVSd": "lv.ivsd",
        "IVSD": "lv.ivsd",
        "LVEDD": "lv.lvedd",
        "LVPWd": "lv.lvpwd",
        "LVPWD": "lv.lvpwd",
        "LVESD": "lv.lvesd",
        "LVOTd": "lvot.d",
        "MR VC": "mr.vc",
        "AR VC": "ar.vc",
        "AR Jet D1": "ar.jet_d1",
        "AR Jet S1": "ar.jet_s1",
        "LVOT S": "lvot.s",
        "AR Jet %D": "ar.jet_d_ratio",
        "AR Jet %S": "ar.jet_s_ratio",
        "PR VC": "pr.vc",
        "TR VC": "tr.vc",
        "LA": "la.ap",
        # Aortic root levels and the valve (2026-11-18 list, item 4): the rows
        # keep stable catalog keys instead of hashes of their display label.
        "AV": "av.d",
        "Annulus": "ao.annulus",
        "Ao Sinus": "ao.sinus",
        "Ao Junction": "ao.stj",
        "Prox Ao": "ao.asc",
        "MVd": "mv.d",
        "RV basal": "rv.basal",
        "RV mid": "rv.mid",
        "RVOT": "rv.rvot_prox",
        "RVOTd": "rvot.d",
        "PISA MS": "mv.pisa_r",
        "PISA MR": "mr.pisa_r",
        "PISA AR": "ar.pisa_r",
        "PISA TR": "tr.pisa_r",
        "IVC": "ivc.d",
        "IVC-EXP": "ivc.d_exp",
        "IVC-INSP": "ivc.d_insp",
        "LIV-LL": "liver.llt",
        "LIV-RL": "liver.rlt",
        "LIV-KVR": "liver.kvr",
        "GB-L": "gallbladder.length",
        "GB-W": "gallbladder.width",
        "GB-WALL": "gallbladder.wall",
        "PV": "portal_vein.diameter",
        "CBD": "bile_duct.diameter",
        "PANC-H": "pancreas.head",
        "PANC-B": "pancreas.body",
        "PANC-T": "pancreas.tail",
        "PANC-D": "pancreas.duct",
        "SPL-L": "spleen.length",
        "SPL-W": "spleen.width",
        "AA": "abd_aorta.diameter",
        "RK-L": "kidney.right_length",
        "RK-W": "kidney.right_width",
        "RK-T": "kidney.right_thickness",
        "RK-PAR": "kidney.right_parenchyma",
        "RK-SIN": "kidney.right_sinus",
        "LK-L": "kidney.left_length",
        "LK-W": "kidney.left_width",
        "LK-T": "kidney.left_thickness",
        "LK-PAR": "kidney.left_parenchyma",
        "LK-SIN": "kidney.left_sinus",
        "BL-L": "bladder.length",
        "BL-W": "bladder.width",
        "BL-D": "bladder.depth",
        "BL-H": "bladder.height",
        "BL-WALL": "bladder.wall",
        "TH-R-TH": "thyroid.r_thick",
        "TH-R-W": "thyroid.r_width",
        "TH-R-H": "thyroid.r_height",
        "TH-L-TH": "thyroid.l_thick",
        "TH-L-W": "thyroid.l_width",
        "TH-L-H": "thyroid.l_height",
        "TH-IST": "thyroid.isthmus",
        "FET-AO": "fetal.ao_root",
        "FET-PA": "fetal.pa",
        "FET-LV": "fetal.lv_dia",
        "FET-RV": "fetal.rv_dia",
        "IMT-R": "cca.imt_right",
        "IMT-L": "cca.imt_left",
    }
)


def measurement_for_caliper(label: str) -> str | None:
    """Measurement id of a caliper label; ``None`` when the label is unknown."""
    return CALIPER_TO_MEASUREMENT.get(label)


def format_measurement(measurement_id: str, value: float, unit: str = "") -> str:
    """Format *value* (already expressed in *unit*) with catalog precision alone.

    Single formatting entry point for tool status rows, the viewer results
    overlay, presentation HUD strings, and the report/PDF model (issue 482).
    """
    spec = MEASUREMENTS[measurement_id]
    resolved_unit = unit if unit != "" or spec.quantity is Quantity.RATIO else spec.unit()
    decimals = spec.decimals_for(resolved_unit)
    text = f"{float(value):.{decimals}f}"
    if text.startswith("-0") and float(text) == 0.0:
        return text[1:]
    return text


def tools_for_context(context: str) -> tuple[ToolSpec, ...]:
    """Tools available in a viewer context (``2d``, ``m``, ``pw`` …)."""
    if context not in CONTEXTS:
        raise ValueError(f"unknown context: {context!r}")
    return tuple(tool for tool in _TOOL_LIST if context in tool.contexts)


def validate_catalog() -> list[str]:
    """Consistency problems of the catalog (empty list = consistent)."""
    problems: list[str] = []
    if len(CATALOG) != len(_TOOL_LIST):
        problems.append("duplicate tool ids")
    if len(MEASUREMENTS) != len(_MEASUREMENT_LIST):
        problems.append("duplicate measurement ids")
    if len(LEGACY_ALIASES) != sum(len(t.legacy_ids) for t in _TOOL_LIST):
        problems.append("one legacy id maps to several tools")
    for tool in _TOOL_LIST:
        if tool.section not in SECTIONS:
            problems.append(f"{tool.id}: unknown section {tool.section}")
        if not tool.contexts or not tool.contexts <= set(CONTEXTS):
            problems.append(f"{tool.id}: bad contexts {sorted(tool.contexts)}")
        for key in tool.result_keys:
            if key not in MEASUREMENTS:
                problems.append(f"{tool.id}: unknown result {key}")
        if tool.kind is not ToolKind.ACTION and tool.kind not in (ToolKind.DISTANCE, ToolKind.AREA, ToolKind.VOLUME):
            if not tool.result_keys:
                problems.append(f"{tool.id}: {tool.kind} tool without results")
    return problems
