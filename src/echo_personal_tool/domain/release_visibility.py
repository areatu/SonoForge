"""Release surface visibility for experimental research features.

The 0.4.3 release surface keeps the experimental research tools and study
profiles hidden: the myocardial deformation (strain) tools, the semi-automatic
on-frame carotid IMT editor and the fetal biometry tools, plus the paediatric
and fetal study profiles. The code stays in the tree (and in source builds);
only the shipped interface does not offer it. Manual IMT calipers remain.
"""

from __future__ import annotations

# Kept as exported sets so layout, profile, and catalog callers share one gate.
HIDDEN_TOOL_IDS: frozenset[str] = frozenset(
    {
        # Myocardial deformation tracking: LV views/run, LA and RV strain traces.
        "ste.view_a4c",
        "ste.view_a2c",
        "ste.view_a3c",
        "ste.run",
        "la.strain",
        "rv.gls",
        # Semi-automatic on-frame carotid IMT editor (manual calipers stay).
        "cca.imt_semiauto",
        # Fetal biometry tools of the hidden fetal study profile.
        "fetal.ao_root",
        "fetal.pa",
        "fetal.lv_dia",
        "fetal.rv_dia",
    }
)
HIDDEN_PROFILE_IDS: frozenset[str] = frozenset(
    {
        "builtin.pediatric_echo",
        "builtin.fetal_echo",
    }
)
