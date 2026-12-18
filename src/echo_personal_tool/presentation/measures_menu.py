"""Clinical-style Measures tab menu (from Measures-block.md)."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.doppler_catalog import HEART_RATE_INTERVAL_LABEL
from echo_personal_tool.presentation.dark_theme import get_theme_tokens
from echo_personal_tool.presentation.measurement_action import MeasurementAction
from echo_personal_tool.presentation.ui_animations import HoverButtonMixin
from echo_personal_tool.presentation.ui_metrics import control_height, text_width

if TYPE_CHECKING:
    from echo_personal_tool.application.user_preferences import UserPreferences

_MENU_BUTTON_HEIGHT_PX = 24
_ACCORDION_ANIM_MS = 180

CUSTOM_SECTION_PREFIX = "custom:"
TOOL_LAYOUT_VERSION = 2
MAX_CUSTOM_SECTIONS = 12
MAX_CUSTOM_SECTION_TITLE = 40


@dataclass(frozen=True)
class _MenuButton:
    label_key: str
    action: MeasurementAction | None = None
    view: str = "A4C"
    phase: str = "ED"
    caliper_label: str = ""
    doppler_peak: str = ""
    doppler_interval: str = ""
    doppler_trace: str = ""
    vessel: bool = False
    enabled: bool = True
    experimental: bool = False

    @property
    def label(self) -> str:
        return tr(self.label_key)

    @property
    def tool_id(self) -> str:
        """Stable identity of the button, independent of its section.

        The same ``label_key`` can appear in several sections (e.g. the manual
        and automatic Simpson ED entries), so the id is derived from the action
        payload that actually distinguishes the emitted measurement.
        """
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


def _btn(
    label_key: str,
    action: MeasurementAction | None = None,
    *,
    view: str = "A4C",
    phase: str = "ED",
    caliper_label: str = "",
    doppler_peak: str = "",
    doppler_interval: str = "",
    doppler_trace: str = "",
    vessel: bool = False,
    enabled: bool = True,
    experimental: bool = False,
) -> _MenuButton:
    return _MenuButton(
        label_key=label_key,
        action=action,
        view=view,
        phase=phase,
        caliper_label=caliper_label,
        doppler_peak=doppler_peak,
        doppler_interval=doppler_interval,
        doppler_trace=doppler_trace,
        vessel=vessel,
        enabled=enabled,
        experimental=experimental,
    )


_MENU: tuple[tuple[str, tuple[_MenuButton, ...]], ...] = (
    (
        "menu.general",
        (
            _btn("menu.caliper", MeasurementAction.CALIPER),
            _btn("menu.heart_rate", MeasurementAction.HEART_RATE),
            _btn("menu.doppler_heart_rate", doppler_interval=HEART_RATE_INTERVAL_LABEL),
            _btn("menu.spline_area", MeasurementAction.SPLINE_AREA),
            _btn("menu.organ_volume", MeasurementAction.ORGAN_VOLUME),
            _btn("menu.spline_volume", MeasurementAction.SPLINE_VOLUME),
            _btn("menu.diameter_compare", MeasurementAction.DIAMETER_COMPARE),
            _btn("menu.area_compare", MeasurementAction.AREA_COMPARE),
        ),
    ),
    (
        "menu.lv_diastole_group",
        (
            _btn("menu.lv2d_all_diastole", MeasurementAction.LV2D_ALL_DIASTOLE),
            _btn("menu.lv2d_es", MeasurementAction.LV2D_ES),
            _btn("menu.simpson_ed_kdo", MeasurementAction.MANUAL_SIMPSON, view="A4C", phase="ED"),
            _btn("menu.simpson_es_kso", MeasurementAction.MANUAL_SIMPSON, view="A4C", phase="ES"),
            _btn("menu.simpson_biplane_kdo", MeasurementAction.MANUAL_SIMPSON, view="A2C", phase="ED"),
            _btn("menu.simpson_biplane_kso", MeasurementAction.MANUAL_SIMPSON, view="A2C", phase="ES"),
        ),
    ),
    (
        "menu.lv_auto",
        (
            _btn("menu.auto_ef_biplane", MeasurementAction.AUTO_EF, view="A4C", phase="ED"),
            _btn("menu.simpson_ed_kdo", MeasurementAction.MBS_SIMPSON, view="A4C", phase="ED"),
            _btn("menu.simpson_es_kso", MeasurementAction.MBS_SIMPSON, view="A4C", phase="ES"),
            _btn("menu.simpson_a2c_ed_auto", MeasurementAction.MBS_SIMPSON, view="A2C", phase="ED"),
            _btn("menu.simpson_a2c_es_auto", MeasurementAction.MBS_SIMPSON, view="A2C", phase="ES"),
        ),
    ),
    (
        "menu.aorta",
        (
            _btn("menu.av", caliper_label="AV"),
            _btn("menu.annulus", caliper_label="Annulus"),
            _btn("menu.ao_sinus", caliper_label="Ao Sinus"),
            _btn("menu.ao_junction", caliper_label="Ao Junction"),
            _btn("menu.prox_ao", caliper_label="Prox Ao"),
        ),
    ),
    (
        "menu.la_group",
        (
            _btn("menu.la_lavir", MeasurementAction.LA_DIAMETER),
            _btn("menu.lav_4c", MeasurementAction.LAV_4C),
            _btn("menu.lav_4c_ai_plus", MeasurementAction.LAV_4C_AI_PLUS, experimental=True),
            _btn("menu.lav_4c_auto", MeasurementAction.LAV_4C_AUTO, experimental=True),
            _btn("menu.lav_bi", MeasurementAction.LAV_BI),
        ),
    ),
    (
        "menu.ra_group",
        (
            _btn("menu.ra_diameter", MeasurementAction.RA_DIAMETER),
            _btn("menu.rav_volume", MeasurementAction.RAV_VOLUME),
            _btn("menu.ivc_diameter", caliper_label="IVC"),
        ),
    ),
    (
        "menu.rv_group",
        (
            _btn("menu.rv_rvot", caliper_label="RVOT"),
            _btn("menu.rv_basal", MeasurementAction.RV_BASAL),
            _btn("menu.rv_mid", caliper_label="RV mid"),
            _btn("menu.rv_tapse", MeasurementAction.RV_TAPSE),
            _btn("menu.s_prime_rv", MeasurementAction.RV_S_PRIME),
            _btn("menu.rv_fac", MeasurementAction.RV_FAC, view="A4C"),
        ),
    ),
    (
        "menu.diastolic_group",
        (
            _btn("menu.mitral_inflow", MeasurementAction.DOPPLER_MITRAL_INFLOW),
            _btn("menu.peak_e", doppler_peak="E"),
            _btn("menu.peak_a", doppler_peak="A"),
            _btn("menu.dt", doppler_interval="DT"),
            _btn("menu.e_sept", doppler_peak="e_sept"),
            _btn("menu.e_lat", doppler_peak="e_lat"),
            _btn("menu.ivrt", doppler_interval="IVRT"),
        ),
    ),
    (
        "menu.mv_group",
        (
            _btn("menu.mv_vmax", doppler_peak="MV Vmax"),
            _btn("menu.mv_vti", doppler_trace="MV VTI"),
            _btn("menu.trace_auto_mv", MeasurementAction.DOPPLER_TRACE_AUTO, doppler_trace="MV VTI"),
            _btn("menu.mv_pht", doppler_interval="MV PHT"),
            _btn("menu.pisa_ms", caliper_label="PISA MS"),
            _btn("menu.mr_vc", caliper_label="MR VC"),
            _btn("menu.mr_vmax", doppler_peak="MR Vmax"),
            _btn("menu.mr_vti", doppler_trace="MR VTI"),
            _btn("menu.trace_auto_mr", MeasurementAction.DOPPLER_TRACE_AUTO, doppler_trace="MR VTI"),
            _btn("menu.mr_dpdt", doppler_interval="MR dP/dt"),
            _btn("menu.pisa_mr", caliper_label="PISA MR"),
            _btn("menu.av_vmax", doppler_peak="AV Vmax"),
            _btn("menu.av_vti", doppler_trace="AV VTI"),
            _btn("menu.trace_auto_av", MeasurementAction.DOPPLER_TRACE_AUTO, doppler_trace="AV VTI"),
            _btn("menu.trace_auto_region_av", MeasurementAction.DOPPLER_TRACE_AUTO_REGION, doppler_trace="AV VTI"),
            _btn("menu.av_at", doppler_interval="AV AT"),
            _btn("menu.av_et", doppler_interval="AV ET"),
            _btn("menu.lvot_vmax", doppler_peak="LVOT Vmax"),
            _btn("menu.lvot_vti", doppler_trace="LVOT VTI"),
            _btn("menu.trace_auto_lvot", MeasurementAction.DOPPLER_TRACE_AUTO, doppler_trace="LVOT VTI"),
            _btn("menu.ar_vc", caliper_label="AR VC"),
            _btn("menu.ar_jet_diameter_compare", MeasurementAction.AR_JET_DIAMETER_COMPARE),
            _btn("menu.ar_jet_area_compare", MeasurementAction.AR_JET_AREA_COMPARE),
            _btn("menu.ar_vmax", doppler_peak="AR Vmax"),
            _btn("menu.ar_vti", doppler_trace="AR VTI"),
            _btn("menu.trace_auto_ar", MeasurementAction.DOPPLER_TRACE_AUTO, doppler_trace="AR VTI"),
            _btn("menu.ar_pht", doppler_interval="AR PHT"),
            _btn("menu.ar_reversal_edv", doppler_peak="AR Reversal EDV"),
            _btn("menu.mr_pv_s_reversal", doppler_peak="MR PV S Reversal"),
            _btn("menu.pisa_ar", caliper_label="PISA AR"),
            _btn("menu.lvotd", caliper_label="LVOTd"),
            _btn("menu.mvd", caliper_label="MVd"),
        ),
    ),
    (
        "menu.tv_group",
        (
            _btn("menu.tv_vmax", doppler_peak="TV Vmax"),
            _btn("menu.tv_vti", doppler_trace="TV VTI"),
            _btn("menu.trace_auto_tv", MeasurementAction.DOPPLER_TRACE_AUTO, doppler_trace="TV VTI"),
            _btn("menu.tv_pht", doppler_interval="TV PHT"),
            _btn("menu.tr_hv_s_reversal", doppler_peak="TR HV S Reversal"),
            _btn("menu.pr_pa_d_reversal", doppler_peak="PR PA D Reversal"),
            _btn("menu.pisa_tr", caliper_label="PISA TR"),
            _btn("menu.tr_vc", caliper_label="TR VC"),
            _btn("menu.tr_vmax", doppler_peak="TR Vmax"),
            _btn("menu.tr_vti", doppler_trace="TR VTI"),
            _btn("menu.trace_auto_tr", MeasurementAction.DOPPLER_TRACE_AUTO, doppler_trace="TR VTI"),
            _btn("menu.tr_dpdt", doppler_interval="TR dP/dt"),
            _btn("menu.trace_auto_region_tr", MeasurementAction.DOPPLER_TRACE_AUTO_REGION, doppler_trace="TR VTI"),
            _btn("menu.pv_vmax", doppler_peak="PV Vmax"),
            _btn("menu.pv_vti", doppler_trace="PV VTI"),
            _btn("menu.trace_auto_pv", MeasurementAction.DOPPLER_TRACE_AUTO, doppler_trace="PV VTI"),
            _btn("menu.rvot_vmax", doppler_peak="RVOT Vmax"),
            _btn("menu.rvot_vti", doppler_trace="RVOT VTI"),
            _btn("menu.trace_auto_rvot", MeasurementAction.DOPPLER_TRACE_AUTO, doppler_trace="RVOT VTI"),
            _btn("menu.rvotd", caliper_label="RVOTd"),
            _btn("menu.rvot_at", doppler_interval="RVOT AT"),
            _btn("menu.pr_jet_width", caliper_label="PR Jet Width"),
            _btn("menu.pr_annulus_width", caliper_label="PR Annulus Width"),
            _btn("menu.pr_vc", caliper_label="PR VC"),
            _btn("menu.pr_vmax", doppler_peak="PR Vmax"),
            _btn("menu.pr_vti", doppler_trace="PR VTI"),
            _btn("menu.trace_auto_pr", MeasurementAction.DOPPLER_TRACE_AUTO, doppler_trace="PR VTI"),
            _btn("menu.pr_pht", doppler_interval="PR PHT"),
        ),
    ),
    (
        "menu.strain_group",
        (
            _btn("menu.strain_pos_a4c", MeasurementAction.STE_VIEW_A4C),
            _btn("menu.strain_pos_a2c", MeasurementAction.STE_VIEW_A2C),
            _btn("menu.strain_pos_a3c", MeasurementAction.STE_VIEW_A3C),
            _btn("menu.speckle_tracking", MeasurementAction.SPECKLE_TRACKING, view="A4C"),
            _btn("menu.la_strain_trace", MeasurementAction.LA_STRAIN, view="A4C"),
            _btn("menu.rv_free_wall", MeasurementAction.RV_FREE_WALL, view="A4C"),
        ),
    ),
    (
        "menu.vessels_group",
        (
            _btn("menu.vessel_psv_edv", MeasurementAction.VESSEL_PSV_EDV, vessel=True),
            _btn("menu.vessel_auto_trace_up", MeasurementAction.VESSEL_AUTO_TRACE_UP, vessel=True),
            _btn("menu.vessel_auto_trace_down", MeasurementAction.VESSEL_AUTO_TRACE_DOWN, vessel=True),
            _btn("menu.vessel_average", MeasurementAction.VESSEL_AVERAGE, vessel=True),
            _btn("menu.vessel_stenosis_diameter", MeasurementAction.VESSEL_STENOSIS_DIAMETER, vessel=True),
            _btn("menu.vessel_stenosis_area", MeasurementAction.VESSEL_STENOSIS_AREA, vessel=True),
            _btn("menu.vessel_clear", MeasurementAction.VESSEL_CLEAR, vessel=True),
            _btn("menu.vessel_accept", MeasurementAction.VESSEL_ACCEPT, vessel=True),
        ),
    ),
    (
        "menu.mmode_group",
        (
            _btn("menu.mmode_anatomic", MeasurementAction.MMODE),
            _btn("menu.mmode_caliper", MeasurementAction.MMODE_CALIPER),
            _btn("menu.mmode_time_hr", MeasurementAction.MMODE_TIME_HR),
            _btn("menu.teichholz_ed", MeasurementAction.TEICHHOLZ_ED),
            _btn("menu.teichholz_es", MeasurementAction.TEICHHOLZ_ES),
            _btn("menu.ivc_exp", MeasurementAction.IVC_MMODE_EXPIR),
            _btn("menu.ivc_insp", MeasurementAction.IVC_MMODE_INSP),
        ),
    ),
    # Organ sections of the non-cardiac study profiles (item 11).  The catalog
    # owns them; the buttons arrive with the organ measurements.
    (
        "menu.precerebral_group",
        (
            _btn("menu.imt_right", caliper_label="IMT-R"),
            _btn("menu.imt_left", caliper_label="IMT-L"),
            _btn("menu.imt_semiauto", MeasurementAction.IMT_SEMIAUTO),
            _btn("menu.vessel_bct", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="BCT"),
            _btn("menu.vessel_cca_right", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="CCA-R"),
            _btn("menu.vessel_cca_left", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="CCA-L"),
            _btn("menu.vessel_ica_right", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="ICA-R"),
            _btn("menu.vessel_ica_left", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="ICA-L"),
            _btn("menu.vessel_eca_right", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="ECA-R"),
            _btn("menu.vessel_eca_left", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="ECA-L"),
            _btn("menu.vessel_va_right", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="VA-R"),
            _btn("menu.vessel_va_left", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="VA-L"),
        ),
    ),
    (
        "menu.abdomen_group",
        (
            _btn("menu.liver_llt", caliper_label="LIV-LL"),
            _btn("menu.liver_rlt", caliper_label="LIV-RL"),
            _btn("menu.liver_kvr", caliper_label="LIV-KVR"),
            _btn("menu.gb_length", caliper_label="GB-L"),
            _btn("menu.gb_width", caliper_label="GB-W"),
            _btn("menu.gb_wall", caliper_label="GB-WALL"),
            _btn("menu.portal_vein", caliper_label="PV"),
            _btn("menu.bile_duct", caliper_label="CBD"),
            _btn("menu.pancreas_head", caliper_label="PANC-H"),
            _btn("menu.pancreas_body", caliper_label="PANC-B"),
            _btn("menu.pancreas_tail", caliper_label="PANC-T"),
            _btn("menu.pancreas_duct", caliper_label="PANC-D"),
            _btn("menu.spleen_length", caliper_label="SPL-L"),
            _btn("menu.spleen_width", caliper_label="SPL-W"),
            _btn("menu.abd_aorta", caliper_label="AA"),
        ),
    ),
    (
        "menu.kidney_group",
        (
            _btn("menu.kidney_r_length", caliper_label="RK-L"),
            _btn("menu.kidney_r_width", caliper_label="RK-W"),
            _btn("menu.kidney_r_thickness", caliper_label="RK-T"),
            _btn("menu.kidney_r_parenchyma", caliper_label="RK-PAR"),
            _btn("menu.kidney_r_sinus", caliper_label="RK-SIN"),
            _btn("menu.vessel_renal_right", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="RA-R"),
            _btn("menu.kidney_l_length", caliper_label="LK-L"),
            _btn("menu.kidney_l_width", caliper_label="LK-W"),
            _btn("menu.kidney_l_thickness", caliper_label="LK-T"),
            _btn("menu.kidney_l_parenchyma", caliper_label="LK-PAR"),
            _btn("menu.kidney_l_sinus", caliper_label="LK-SIN"),
            _btn("menu.vessel_renal_left", MeasurementAction.VESSEL_PSV_EDV, vessel=True, caliper_label="RA-L"),
            _btn("menu.bladder_length", caliper_label="BL-L"),
            _btn("menu.bladder_width", caliper_label="BL-W"),
            _btn("menu.bladder_depth", caliper_label="BL-D"),
            _btn("menu.bladder_height", caliper_label="BL-H"),
            _btn("menu.bladder_wall", caliper_label="BL-WALL"),
        ),
    ),
    (
        "menu.thyroid_group",
        (
            _btn("menu.thyroid_r_thick", caliper_label="TH-R-TH"),
            _btn("menu.thyroid_r_width", caliper_label="TH-R-W"),
            _btn("menu.thyroid_r_height", caliper_label="TH-R-H"),
            _btn("menu.thyroid_l_thick", caliper_label="TH-L-TH"),
            _btn("menu.thyroid_l_width", caliper_label="TH-L-W"),
            _btn("menu.thyroid_l_height", caliper_label="TH-L-H"),
            _btn("menu.thyroid_isthmus", caliper_label="TH-IST"),
        ),
    ),
    # Fetal biometry (plan А.12) — the fetal study profile's own section.
    (
        "menu.fetal_group",
        (
            _btn("menu.fetal_ao_root", caliper_label="FET-AO"),
            _btn("menu.fetal_pa", caliper_label="FET-PA"),
            _btn("menu.fetal_lv_dia", caliper_label="FET-LV"),
            _btn("menu.fetal_rv_dia", caliper_label="FET-RV"),
        ),
    ),
)


# Keep the catalog, legacy menu and layout migration on the same Doppler order.
def _doppler_button_order(button: _MenuButton) -> int:
    if button.doppler_trace and button.action is None:
        return 0
    if button.doppler_trace and button.action in {
        MeasurementAction.DOPPLER_TRACE_AUTO,
        MeasurementAction.DOPPLER_TRACE_AUTO_REGION,
    }:
        return 1
    if button.doppler_peak:
        return 2
    return 3


_MENU = tuple(
    (
        section,
        tuple(sorted(buttons, key=_doppler_button_order)) if section in {"menu.mv_group", "menu.tv_group"} else buttons,
    )
    for section, buttons in _MENU
)

# Keys of every built-in section, including ones a build may hide (see _filter_profile).
_BUILTIN_SECTION_ORDER: dict[str, int] = {key: index for index, (key, _buttons) in enumerate(_MENU)}

# Map group keys to preference flags for experimental features (only LV strain)
_EXPERIMENTAL_GROUPS: dict[str, str] = {
    "menu.strain_group": "show_strain",
}

# Map action values to preference flags for experimental buttons
_EXPERIMENTAL_BUTTONS: dict[str, str] = {
    "lav_4c_auto": "show_la_auto",
    "lav_4c_ai_plus": "show_la_auto",
}

# ONNX-based AI actions — hidden in the Presenter (lite) build entirely.
# LV Auto (MBS Simpson) runs ONNX auto-segmentation, so without ONNX the
# whole "menu.lv_auto" section would be dead weight.
_AI_ONNX_ACTIONS = frozenset(
    {
        str(MeasurementAction.AUTO_EF),
        str(MeasurementAction.LAV_4C_AI_PLUS),
        str(MeasurementAction.LAV_4C_AUTO),
        str(MeasurementAction.MBS_SIMPSON),
    }
)


def _filter_profile(
    menu: tuple[tuple[str, tuple[_MenuButton, ...]], ...],
) -> tuple[tuple[str, tuple[_MenuButton, ...]], ...]:
    """Drop actions that the current build cannot run or does not show.

    Release-hidden research tools (see :data:`HIDDEN_TOOL_IDS`) and, where the
    build has no ONNX, AI actions go.  Empty built-in groups (organ sections
    whose buttons have not arrived yet) go too, so the rendered menu always
    matches what ``apply_tool_layout`` keeps.  The raw ``_MENU`` stays complete
    for source builds; this filter is the release gate.
    """
    from echo_personal_tool.application.profile_settings import get_profile_capabilities
    from echo_personal_tool.domain.measurement_catalog import LEGACY_ALIASES
    from echo_personal_tool.domain.release_visibility import HIDDEN_TOOL_IDS

    menu = tuple(
        (
            group_key,
            tuple(btn for btn in buttons if LEGACY_ALIASES.get(btn.tool_id) not in HIDDEN_TOOL_IDS),
        )
        for group_key, buttons in menu
    )
    if not get_profile_capabilities().ai_segmentation:
        menu = tuple(
            (group_key, tuple(btn for btn in buttons if str(btn.action) not in _AI_ONNX_ACTIONS))
            for group_key, buttons in menu
        )
    return tuple((group_key, buttons) for group_key, buttons in menu if buttons or is_custom_section_key(group_key))


def _filter_experimental(
    menu: tuple[tuple[str, tuple[_MenuButton, ...]], ...],
    preferences: UserPreferences | None = None,
) -> tuple[tuple[str, tuple[_MenuButton, ...]], ...]:
    """Hide experimental groups/buttons unless their preference is enabled."""
    if preferences is None:
        return menu

    filtered: list[tuple[str, tuple[_MenuButton, ...]]] = []
    for group_key, buttons in menu:
        pref_key = _EXPERIMENTAL_GROUPS.get(group_key)
        if pref_key is not None and not getattr(preferences, pref_key, False):
            continue

        visible_buttons = []
        for btn in buttons:
            if btn.experimental:
                btn_pref = _EXPERIMENTAL_BUTTONS.get(str(btn.action), "")
                if btn_pref and not getattr(preferences, btn_pref, False):
                    continue
            visible_buttons.append(btn)

        # User sections stay even when every tool in them is hidden.
        if visible_buttons or is_custom_section_key(group_key):
            filtered.append((group_key, tuple(visible_buttons)))
    return tuple(filtered)


def _filter_menu(
    menu: tuple[tuple[str, tuple[_MenuButton, ...]], ...],
    preferences: UserPreferences | None = None,
) -> tuple[tuple[str, tuple[_MenuButton, ...]], ...]:
    """Filter menu based on build profile and user preferences for experimental features."""
    return _filter_experimental(_filter_profile(menu), preferences)


def tool_menu_catalog() -> tuple[tuple[str, tuple[_MenuButton, ...]], ...]:
    """All tools the build offers, in their default section and order.

    Experimental features are included regardless of their preference so the
    customization dialog stays stable across toggles; they are still gated at
    render time by :func:`_filter_experimental`.
    """
    return _filter_profile(_MENU)


def is_custom_section_key(key: str) -> bool:
    """User-created sections carry the ``custom:`` prefix; built-ins use catalog keys."""
    return key.startswith(CUSTOM_SECTION_PREFIX) and len(key) > len(CUSTOM_SECTION_PREFIX)


def default_tool_layout() -> list[dict[str, object]]:
    """Default section/tool layout (every tool enabled, built-in titles)."""
    return [
        {
            "key": group_key,
            "title": None,
            "items": [{"id": spec.tool_id, "enabled": True} for spec in buttons],
        }
        for group_key, buttons in tool_menu_catalog()
    ]


def decode_tool_layout(raw: object) -> list[dict[str, object]]:
    """Parse a persisted layout string, tolerating anything malformed.

    Two formats are understood:

    * version 1 — a bare list of ``{key, items}``; sections come in catalog
      order and have no titles;
    * version 2 — ``{"version": 2, "sections": [{key, title, items}]}``, where
      the array order is the display order and ``title`` is set only for
      user sections.

    Unknown built-in keys are dropped, and a ``custom:`` section without a
    non-empty title is skipped.  Duplicate section keys keep the first entry.
    """
    if not isinstance(raw, str) or not raw.strip():
        return []
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if isinstance(data, dict):
        if data.get("version") != TOOL_LAYOUT_VERSION:
            return []
        entries = data.get("sections")
    else:
        entries = data  # version 1: bare list
    if not isinstance(entries, list):
        return []

    layout: list[dict[str, object]] = []
    seen: set[str] = set()
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        key = entry.get("key")
        items = entry.get("items")
        if not isinstance(key, str) or not isinstance(items, list):
            continue
        title: str | None = None
        if is_custom_section_key(key):
            raw_title = entry.get("title")
            title = raw_title.strip()[:MAX_CUSTOM_SECTION_TITLE] if isinstance(raw_title, str) else ""
            if not title:
                continue
        elif key not in _BUILTIN_SECTION_ORDER:
            continue
        if key in seen:
            continue
        seen.add(key)
        clean_items: list[dict[str, object]] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            tool_id = item.get("id")
            if not isinstance(tool_id, str) or not tool_id:
                continue
            clean_items.append({"id": tool_id, "enabled": bool(item.get("enabled", True))})
        layout.append({"key": key, "title": title, "items": clean_items})
    if not isinstance(data, dict):
        # Version 1 has no explicit order: its sections always followed the catalog.
        layout.sort(key=lambda entry: _BUILTIN_SECTION_ORDER.get(str(entry["key"]), len(_MENU)))
    return layout


def encode_tool_layout(layout: list[dict[str, object]]) -> str:
    """Serialize sections (in display order) as a version-2 layout."""
    sections: list[dict[str, object]] = []
    for entry in layout:
        key = str(entry.get("key", ""))
        title = entry.get("title") if is_custom_section_key(key) else None
        sections.append({"key": key, "title": title, "items": entry.get("items", [])})
    return json.dumps({"version": TOOL_LAYOUT_VERSION, "sections": sections}, ensure_ascii=False)


def custom_section_titles(preferences: UserPreferences | None) -> dict[str, str]:
    """Titles of the user-created sections saved in the preferences."""
    raw = getattr(preferences, "tool_panel_layout_json", "") if preferences is not None else ""
    titles: dict[str, str] = {}
    for entry in decode_tool_layout(raw):
        key = str(entry["key"])
        if is_custom_section_key(key):
            titles.setdefault(key, str(entry["title"]))
    return titles


def normalize_tool_layout(
    catalog: tuple[tuple[str, tuple[_MenuButton, ...]], ...],
    layout: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Complete, ordered view of a layout: every section and tool exactly once.

    * Sections follow the stored order; user sections are always present.
    * Built-in sections missing from the layout (new in the catalog, or an
      empty layout) are appended at the end in catalog order.
    * Tools that the layout does not place go to their default section.
    * Items keep their ``enabled`` flag, so hidden tools stay listed.
    """
    catalog_keys = [key for key, _buttons in catalog]
    catalog_key_set = set(catalog_keys)
    spec_by_id = {spec.tool_id: spec for _key, buttons in catalog for spec in buttons}

    sections: list[dict[str, object]] = []
    by_key: dict[str, dict[str, object]] = {}
    placed: set[str] = set()

    def add_section(key: str, title: str | None) -> dict[str, object]:
        section: dict[str, object] = {"key": key, "title": title, "items": []}
        sections.append(section)
        by_key[key] = section
        return section

    for entry in layout:
        key = entry.get("key")
        if not isinstance(key, str) or key in by_key:
            continue
        if is_custom_section_key(key):
            title = entry.get("title")
            section = add_section(key, title if isinstance(title, str) else key)
        elif key in catalog_key_set:
            section = add_section(key, None)
        else:
            continue
        for item in entry.get("items", []):
            if not isinstance(item, dict):
                continue
            tool_id = item.get("id")
            if not isinstance(tool_id, str) or tool_id not in spec_by_id or tool_id in placed:
                continue
            placed.add(tool_id)
            section["items"].append({"id": tool_id, "enabled": bool(item.get("enabled", True))})

    for key in catalog_keys:
        if key not in by_key:
            add_section(key, None)
    for key, buttons in catalog:
        for spec in buttons:
            if spec.tool_id not in placed:
                placed.add(spec.tool_id)
                by_key[key]["items"].append({"id": spec.tool_id, "enabled": True})
    return sections


def apply_tool_layout(
    catalog: tuple[tuple[str, tuple[_MenuButton, ...]], ...],
    layout: list[dict[str, object]],
) -> tuple[tuple[str, tuple[_MenuButton, ...]], ...]:
    """Regroup/reorder/hide tools according to a saved layout.

    Section order, tool assignment and per-tool visibility come from the
    layout.  Built-in sections left without visible tools are omitted; user
    sections are kept even when empty so they show up where the user put them.
    """
    if not layout:
        return catalog

    spec_by_id = {spec.tool_id: spec for _key, buttons in catalog for spec in buttons}
    result: list[tuple[str, tuple[_MenuButton, ...]]] = []
    for section in normalize_tool_layout(catalog, layout):
        key = str(section["key"])
        specs = tuple(spec_by_id[str(item["id"])] for item in section["items"] if item["enabled"])
        if specs or is_custom_section_key(key):
            result.append((key, specs))
    return tuple(result)


def build_measure_menu(
    preferences: UserPreferences | None = None,
) -> tuple[tuple[str, tuple[_MenuButton, ...]], ...]:
    """Final toolbar menu: catalog + saved layout + experimental gating."""
    raw = getattr(preferences, "tool_panel_layout_json", "") if preferences is not None else ""
    menu = apply_tool_layout(tool_menu_catalog(), decode_tool_layout(raw))
    return _filter_study_profile(_filter_experimental(menu, preferences), preferences)


def _filter_study_profile(
    menu: tuple[tuple[str, tuple[_MenuButton, ...]], ...],
    preferences: UserPreferences | None = None,
) -> tuple[tuple[str, tuple[_MenuButton, ...]], ...]:
    """Drop groups and buttons the chosen study profile does not use (item 11).

    The legacy menu mirrors :func:`echo_personal_tool.domain.tool_panel_view.panel_view`:
    sections outside the profile go, echocardiography instruments go in every
    non-cardiac profile, and the user's own sections stay untouched.
    """
    from echo_personal_tool.domain.measurement_catalog import (
        CATALOG,
        FLAG_CARDIAC,
        FLAG_ORGAN_ONLY,
        LEGACY_ALIASES,
        SECTION_BY_LEGACY_KEY,
    )
    from echo_personal_tool.domain.study_profiles import study_profile

    profile_id = str(getattr(preferences, "study_profile", "") or "") if preferences is not None else ""
    if not profile_id:
        return menu
    profile = study_profile(profile_id)
    filtered: list[tuple[str, tuple[_MenuButton, ...]]] = []
    for group_key, buttons in menu:
        if is_custom_section_key(group_key):
            filtered.append((group_key, buttons))
            continue
        section_id = SECTION_BY_LEGACY_KEY.get(group_key)
        if section_id is None or not profile.allows(section_id):
            continue
        kept_list: list[_MenuButton] = []
        for button in buttons:
            tool = CATALOG[LEGACY_ALIASES[button.tool_id]]
            if not profile.cardiac and FLAG_CARDIAC in tool.flags:
                continue
            if FLAG_ORGAN_ONLY in tool.flags and profile.tools is None:
                continue
            if not profile.allows_tool(tool.id, section_key=section_id):
                continue
            kept_list.append(button)
        kept = tuple(kept_list)
        if kept:
            filtered.append((group_key, kept))
    return tuple(filtered)


def tool_layout_v3_from_v2(raw: str) -> str:
    """Migrate a stored version-1/2 layout into the version-3 document.

    TP-0 PR-2 (spec §8.3): the version-3 layout is written to its own key
    (``tool_layout_v3_json``) so that an older build still reads its own
    settings after a rollback.  The version-2 layout is only read here, never
    rewritten.  The panel keeps using the version-2 layout until TP-2.
    """
    from echo_personal_tool.domain.tool_layout_v3 import encode_layout, migrate_sections

    return encode_layout(migrate_sections(decode_tool_layout(raw)))


def _mnemonic_safe(text: str) -> str:
    """Keep ``&`` literal in user-typed titles (Qt treats it as a shortcut marker)."""
    return text.replace("&", "&&")


def style_menu_button(button: QPushButton) -> None:
    button.setMinimumHeight(max(_MENU_BUTTON_HEIGHT_PX, control_height(button, padding=10)))
    button.setCursor(Qt.CursorShape.PointingHandCursor)


class MeasuresAccordionSection(QWidget):
    """Clickable section header; items expand downward with animation."""

    clicked = Signal(object)

    def __init__(
        self,
        title_key: str,
        buttons: tuple[_MenuButton, ...],
        emit_handler: Callable[[_MenuButton], Callable[[], None]],
        *,
        title: str | None = None,
        button_registry: list[tuple[QPushButton, _MenuButton]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        """``title_key`` names a built-in section; pass ``title`` for a user section."""
        super().__init__(parent)
        self.setObjectName("measuresSection")
        self._expanded = False
        self._content_height = 0
        self._title_key = title_key
        self._custom_title = title

        # Header with chevron indicator
        header_layout = QHBoxLayout()
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(4)

        self._chevron = QLabel("▶")
        self._chevron.setObjectName("measuresChevron")
        self._chevron.setMinimumWidth(text_width(self._chevron, "\u25b6", padding=6, minimum=10))
        self._chevron.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header_layout.addWidget(self._chevron)

        self._header = QPushButton(_mnemonic_safe(title) if title is not None else tr(title_key))
        self._header.setObjectName("measuresSectionTitle")
        self._header.setFlat(True)
        self._header.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header.clicked.connect(self._on_header_clicked)
        HoverButtonMixin.install(self._header)
        header_layout.addWidget(self._header, 1)

        self._header_container = QWidget()
        self._header_container.setObjectName("measuresSectionHeader")
        self._header_container.setLayout(header_layout)
        self._header_container.setCursor(Qt.CursorShape.PointingHandCursor)
        self._header_container.mousePressEvent = lambda e: self._on_header_clicked()

        self._body = QWidget()
        self._body.setObjectName("measuresSectionBody")
        self._button_specs = list(buttons)
        body_layout = QVBoxLayout(self._body)
        body_layout.setContentsMargins(8, 0, 4, 4)
        body_layout.setSpacing(4)
        for spec in buttons:
            button = QPushButton(spec.label)
            button.setEnabled(spec.enabled)
            style_menu_button(button)
            HoverButtonMixin.install(button)
            if not spec.enabled:
                button.setToolTip(tr("tooltip.a2c_auto_next"))
            if spec.enabled:
                button.clicked.connect(emit_handler(spec))
            body_layout.addWidget(button)
            if button_registry is not None:
                button_registry.append((button, spec))

        self._animation = QPropertyAnimation(self._body, b"maximumHeight", self)
        self._animation.setDuration(_ACCORDION_ANIM_MS)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._header_container)
        layout.addWidget(self._body)
        self._body.setMaximumHeight(0)

    def _set_chevron(self, angle: int) -> None:
        """Update chevron text based on angle."""
        self._chevron.setText("▼" if angle > 45 else "▶")

    def is_expanded(self) -> bool:
        return self._expanded

    def expand(self, *, animated: bool = True) -> None:
        self._content_height = self._body.sizeHint().height()
        self._expanded = True
        self._header.setProperty("expanded", True)
        self._header.style().unpolish(self._header)
        self._header.style().polish(self._header)
        if animated:
            self._animation.stop()
            self._animation.setStartValue(self._body.maximumHeight())
            self._animation.setEndValue(self._content_height)
            self._animation.start()
            self._set_chevron(90)
        else:
            self._body.setMaximumHeight(self._content_height)
            self._set_chevron(90)

    def collapse(self, *, animated: bool = True) -> None:
        self._expanded = False
        self._header.setProperty("expanded", False)
        self._header.style().unpolish(self._header)
        self._header.style().polish(self._header)
        if animated:
            self._animation.stop()
            self._animation.setStartValue(self._body.maximumHeight())
            self._animation.setEndValue(0)
            self._animation.start()
            self._set_chevron(0)
        else:
            self._body.setMaximumHeight(0)
            self._set_chevron(0)

    def contains_button(self, button: QPushButton) -> bool:
        return button in self._body.findChildren(QPushButton)

    def reload_text(self) -> None:
        if self._custom_title is None:
            self._header.setText(tr(self._title_key))
        buttons = self._body.findChildren(QPushButton)
        for i, button in enumerate(buttons):
            if i < len(self._button_specs):
                button.setText(self._button_specs[i].label)

    def _on_header_clicked(self) -> None:
        self.clicked.emit(self)


class MeasuresMenuWidget(QWidget):
    """Grouped measurement actions for the Measures tab."""

    action_requested = Signal(object, str, str, str)
    doppler_mode_changed = Signal(str)

    _NORMAL_STYLE = ""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._preferences = None
        # Explicit Doppler acquisition-mode override ("" = Auto from DICOM).
        # Kept across menu rebuilds so the control never disagrees with the
        # viewer it drives.
        self._doppler_mode_override: str = ""
        self._blink_target: QPushButton | None = None
        self._blink_on = False
        self._blink_timer = QTimer(self)
        self._blink_timer.setInterval(500)
        self._blink_timer.timeout.connect(self._toggle_blink)
        self._build_menu()

    def _build_menu(self) -> None:
        """Build or rebuild the menu with current preferences."""
        # The buttons about to be deleted may be the current blink target:
        # stop the timer first, otherwise _toggle_blink touches a dead
        # C++ object (RuntimeError: ... already deleted).
        self._stop_blink()
        # Clear existing content
        for section in self._sections if hasattr(self, "_sections") else []:
            section.deleteLater()
        self._sections = []
        self._tool_buttons = []

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inner = QWidget()
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        filtered_menu = build_measure_menu(self._preferences)
        custom_titles = custom_section_titles(self._preferences)

        for group_key, buttons in filtered_menu:
            section = MeasuresAccordionSection(
                group_key,
                buttons,
                self._make_handler,
                title=custom_titles.get(group_key, group_key) if is_custom_section_key(group_key) else None,
                button_registry=self._tool_buttons,
                parent=inner,
            )
            section.clicked.connect(self._on_section_clicked)
            self._sections.append(section)
            layout.addWidget(section)

        layout.addStretch(1)
        self._vessel_status_label = QLabel("")
        self._vessel_status_label.setWordWrap(True)
        self._vessel_status_label.setStyleSheet("font-size: 12px;")
        layout.addWidget(self._vessel_status_label)

        preset_row = QWidget()
        preset_layout = QHBoxLayout(preset_row)
        preset_layout.setContentsMargins(8, 0, 8, 0)
        preset_layout.setSpacing(6)
        preset_label = QLabel(tr("menu.vessel_preset"))
        preset_label.setStyleSheet("font-size: 11px;")
        self._vessel_preset_combo = QComboBox()
        self._vessel_preset_combo.addItem(tr("menu.vessel_preset_low"), "low")
        self._vessel_preset_combo.addItem(tr("menu.vessel_preset_normal"), "normal")
        self._vessel_preset_combo.addItem(tr("menu.vessel_preset_high"), "high")
        self._vessel_preset_combo.setCurrentIndex(1)
        self._vessel_preset_combo.setToolTip(tr("menu.vessel_preset_tip"))
        preset_layout.addWidget(preset_label)
        preset_layout.addWidget(self._vessel_preset_combo, stretch=1)
        preset_row.hide()
        layout.addWidget(preset_row)

        # Doppler acquisition mode (Э2): Auto reads the DICOM RegionDataType
        # of the current clip; an explicit CW/PW/TDI wins and is captured by
        # newly placed markers (MP4/JPEG have no DICOM mode to read).
        mode_row = QWidget()
        mode_layout = QHBoxLayout(mode_row)
        mode_layout.setContentsMargins(8, 0, 8, 0)
        mode_layout.setSpacing(6)
        mode_label = QLabel(tr("menu.doppler_mode"))
        mode_label.setStyleSheet("font-size: 11px;")
        self._doppler_mode_combo = QComboBox()
        self._doppler_mode_combo.addItem(tr("menu.doppler_mode_auto"), "")
        self._doppler_mode_combo.addItem("CW", "CW")
        self._doppler_mode_combo.addItem("PW", "PW")
        self._doppler_mode_combo.addItem("TDI", "TDI")
        self._doppler_mode_combo.setToolTip(tr("menu.doppler_mode_tip"))
        index = self._doppler_mode_combo.findData(self._doppler_mode_override)
        self._doppler_mode_combo.blockSignals(True)
        self._doppler_mode_combo.setCurrentIndex(index if index >= 0 else 0)
        self._doppler_mode_combo.blockSignals(False)
        self._doppler_mode_combo.currentIndexChanged.connect(self._on_doppler_mode_index_changed)
        mode_layout.addWidget(mode_label)
        mode_layout.addWidget(self._doppler_mode_combo, stretch=1)
        layout.addWidget(mode_row)
        scroll.setWidget(inner)

        # Clear old layout content if exists, otherwise create new layout
        if hasattr(self, "_outer_layout") and self._outer_layout is not None:
            while self._outer_layout.count():
                item = self._outer_layout.takeAt(0)
                if item.widget():
                    item.widget().deleteLater()
            self._outer_layout.addWidget(scroll)
        else:
            self._outer_layout = QVBoxLayout(self)
            self._outer_layout.setContentsMargins(0, 0, 0, 0)
            self._outer_layout.addWidget(scroll)

    def set_preferences(self, preferences) -> None:
        """Update preferences and rebuild menu."""
        self._preferences = preferences
        self._build_menu()

    def set_doppler_tool_availability(
        self,
        *,
        time_ok: bool,
        vessel_ok: bool = False,
    ) -> None:
        for button, spec in self._tool_buttons:
            if spec.vessel:
                button.setEnabled(vessel_ok)
                continue
            needs_time = bool(
                spec.doppler_interval
                or spec.doppler_trace
                or spec.action == MeasurementAction.DOPPLER_MITRAL_INFLOW
                or spec.action == MeasurementAction.DOPPLER_TRACE
                or spec.action == MeasurementAction.DOPPLER_TRACE_AUTO_REGION
            )
            if not needs_time:
                continue
            button.setEnabled(time_ok)

    def set_vessel_status(self, text: str) -> None:
        self._vessel_status_label.setText(text)

    def vessel_preset(self) -> str:
        return str(self._vessel_preset_combo.currentData() or "normal")

    def _on_doppler_mode_index_changed(self, index: int) -> None:
        mode = str(self._doppler_mode_combo.itemData(index) or "")
        self._doppler_mode_override = mode
        self.doppler_mode_changed.emit(mode)

    def doppler_mode_override(self) -> str:
        return self._doppler_mode_override

    def reset_doppler_mode(self) -> None:
        """Back to Auto (emits, so the viewer follows)."""
        if self._doppler_mode_override == "":
            return
        self._doppler_mode_combo.setCurrentIndex(0)

    def reload_text(self) -> None:
        for section in self._sections:
            section.reload_text()

    def rebuild_with_preferences(self, preferences) -> None:
        """Rebuild menu with new preferences."""
        self._preferences = preferences
        self._build_menu()

    def highlight_action(
        self,
        action: MeasurementAction,
        *,
        view: str = "A4C",
        phase: str = "ED",
    ) -> None:
        self.clear_highlight()
        for button, spec in self._tool_buttons:
            if not spec.enabled or spec.action != action:
                continue
            if action == MeasurementAction.RV_FAC:
                if spec.view == view:
                    self._blink_target = button
                    self._blink_timer.start()
                    self._ensure_section_visible(button)
                    return
                continue
            if spec.view == view and spec.phase == phase:
                self._blink_target = button
                self._blink_timer.start()
                self._ensure_section_visible(button)
                return

    def _stop_blink(self) -> None:
        """Stop the blink timer and drop the target without touching it.

        The target button may already be deleted (menu rebuild, layout
        rebuild) — touching it raises RuntimeError from libshiboken.
        """
        self._blink_timer.stop()
        self._blink_target = None
        self._blink_on = False

    def clear_highlight(self) -> None:
        target = self._blink_target
        self._stop_blink()
        if target is None:
            return
        try:
            target.setStyleSheet(self._NORMAL_STYLE)
        except RuntimeError:
            pass

    def _toggle_blink(self) -> None:
        target = self._blink_target
        if target is None:
            self._blink_timer.stop()
            return
        self._blink_on = not self._blink_on
        try:
            target.setStyleSheet(self._blink_style() if self._blink_on else self._NORMAL_STYLE)
        except RuntimeError:
            # Target widget was destroyed while blinking — drop it silently.
            self._stop_blink()

    @staticmethod
    def _blink_style() -> str:
        """Use an explicit high-contrast foreground for the attention marker."""
        tokens = get_theme_tokens()
        return (
            f"background-color: {tokens['state.attention.bg']}; "
            f"color: {tokens['state.attention.text']}; font-weight: bold;"
        )

    def _ensure_section_visible(self, button: QPushButton) -> None:
        for section in self._sections:
            if section.contains_button(button) and not section.is_expanded():
                for other in self._sections:
                    if other is not section and other.is_expanded():
                        other.collapse()
                section.expand()
                break

    def _on_section_clicked(self, section: MeasuresAccordionSection) -> None:
        if section.is_expanded():
            section.collapse()
            return
        for other in self._sections:
            if other is not section and other.is_expanded():
                other.collapse()
        section.expand()

    def _make_handler(self, spec: _MenuButton) -> Callable[[], None]:
        def emit() -> None:
            self.clear_highlight()
            action = spec.action
            extra = ""
            if spec.doppler_peak:
                action = MeasurementAction.DOPPLER_PEAK
                extra = spec.doppler_peak
            elif spec.doppler_interval:
                action = MeasurementAction.DOPPLER_INTERVAL
                extra = spec.doppler_interval
            elif spec.action == MeasurementAction.DOPPLER_TRACE_AUTO_REGION and spec.doppler_trace:
                action = MeasurementAction.DOPPLER_TRACE_AUTO_REGION
                extra = spec.doppler_trace
            elif spec.doppler_trace:
                action = MeasurementAction.DOPPLER_TRACE
                extra = spec.doppler_trace
            elif spec.caliper_label:
                action = MeasurementAction.CALIPER
                extra = spec.caliper_label
            elif action is None:
                action = MeasurementAction.CALIPER
            self.action_requested.emit(action, spec.view, spec.phase, extra)

        return emit
