"""Teichholz ED caliper completion (extracted from MainWindow).

The Teichholz ED handler takes the three ED calipers (IVSd, LVEDd,
LVPWd), computes the Teichholz LV set with the recorded session
biometrics and reports EDV/RWT/LVM in the status bar (the ES handler
owns the linear-measurement push).
"""

from __future__ import annotations

from typing import Any

from echo_personal_tool.application.localization import tr
from echo_personal_tool.domain.measurement_catalog import format_measurement as _fmt


def on_teichholz_ed_complete(w: Any, measurements) -> None:
    """Handle completion of 3 Teichholz ED calipers (МЖП, КДР, ЗСЛЖ)."""
    if len(measurements) < 3:
        return
    ivsd = measurements[0].value_mm
    lvidd = measurements[1].value_mm
    lvpwd = measurements[2].value_mm
    if ivsd is None or lvidd is None or lvpwd is None:
        return
    from echo_personal_tool.domain.calculations.teichholz_mmode import compute_teichholz_from_mmode

    study_uid = w._controller._current_study_uid
    session = w._controller._measurement_session.get(study_uid) if study_uid else None
    height_cm = session.height_cm if session else None
    weight_kg = session.weight_kg if session else None
    result = compute_teichholz_from_mmode(
        ivsd_mm=ivsd,
        lvidd_mm=lvidd,
        lvpwd_mm=lvpwd,
        height_cm=height_cm,
        weight_kg=weight_kg,
    )
    w._show_status(
        f"{tr('mmode.teich_ed_labels.0')}={_fmt('lv.ivsd', ivsd, 'mm')} "
        f"{tr('mmode.teich_ed_labels.1')}={_fmt('lv.lvedd', lvidd, 'mm')} "
        f"{tr('mmode.teich_ed_labels.2')}={_fmt('lv.lvpwd', lvpwd, 'mm')} "
        f"{tr('domain.report.kdo')}={_fmt('lv.edv_teich', result.edv_ml, 'mL')} {tr('strain.unit_ml')}  "
        f"{tr('domain.report.rwt')}={_fmt('lv.rwt', result.rwt or 0.0, '')}  {tr('domain.report.lvm')}={_fmt('lv.mass', result.lvm_g or 0.0, 'g')} g"
    )
