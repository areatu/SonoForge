"""Evaluate the calculator registry over a set of resolved inputs (Э11)."""

from __future__ import annotations

from collections.abc import Mapping
from math import isfinite

from echo_personal_tool.domain.calculators.models import (
    SOURCE_MANUAL,
    CalculationsSnapshot,
    CalculatorResult,
    CalcWarning,
    InputValue,
    OutputValue,
)
from echo_personal_tool.domain.calculators.registry import (
    CALCULATORS,
    CalculatorSpec,
    all_input_ids,
    input_spec,
)
from echo_personal_tool.domain.models.result_provenance import (
    BSA_SOURCE_DERIVED,
    BSA_SOURCE_MANUAL,
    BSA_SOURCE_MISSING,
    BsaBasis,
)

#: Relative disagreement between AVA (VTI) and AVA (Vmax) that is worth a
#: warning: the Vmax form ignores the flow-profile shape, a large gap usually
#: means LVOT and AV signals come from different beats or rhythms.
AVA_DIVERGENCE_THRESHOLD = 0.25


def is_out_of_range(input_id: str, value: float | None) -> bool:
    spec = input_spec(input_id)
    if spec is None or value is None:
        return False
    low, high = spec.plausible
    return not isfinite(value) or value < low or value > high


def _evaluate_calculator(spec: CalculatorSpec, inputs: Mapping[str, InputValue]) -> CalculatorResult:
    values: dict[str, float] = {
        input_id: float(item.value)
        for input_id, item in inputs.items()
        if item.available and item.value is not None and isfinite(item.value)
    }
    outputs: list[OutputValue] = []
    for output in spec.outputs:
        value: float | None = None
        dependencies_met = (
            any(dependency in values for dependency in output.requires)
            if output.subset_requires
            else all(dependency in values for dependency in output.requires)
        )
        if dependencies_met:
            value = output.compute(values)
        if value is not None and not isfinite(value):
            value = None
        if value is not None:
            values[output.id] = value
            missing: tuple[str, ...] = ()
        else:
            missing = tuple(item for item in spec.input_closure(output.id) if item not in values)
        outputs.append(
            OutputValue(
                id=output.id,
                label=output.label,
                value=value,
                unit=output.unit,
                decimals=output.decimals,
                formula=output.formula,
                missing=missing,
            )
        )

    warnings: list[CalcWarning] = []
    for input_id in spec.input_ids:
        item = inputs.get(input_id)
        if item is not None and item.available and is_out_of_range(input_id, item.value):
            warnings.append(CalcWarning("out_of_range", input_id=input_id, value=item.value))
    for dvi_id in ("dvi_vti", "dvi_vmax"):
        dvi = values.get(dvi_id)
        if dvi is not None and dvi > 1.0:
            warnings.append(CalcWarning("dvi_above_one", input_id=dvi_id, value=dvi))
            break
    ava_vti = values.get("ava_vti")
    ava_vmax = values.get("ava_vmax")
    if ava_vti is not None and ava_vmax is not None:
        gap = abs(ava_vti - ava_vmax) / max(ava_vti, ava_vmax)
        if gap > AVA_DIVERGENCE_THRESHOLD:
            warnings.append(CalcWarning("ava_methods_diverge", value=gap))
    for rf_id in ("rf_mr", "rf_ar"):
        rf = values.get(rf_id)
        if rf is not None and rf > 100.0:
            # AR: RVol larger than the whole LVOT stroke volume — the PISA
            # radius/Va, the jet VTI or the LVOT inputs are inconsistent.
            warnings.append(CalcWarning("rf_above_100", input_id=rf_id, value=rf))
    if spec.id == "teichholz":
        lvedd, lvesd = values.get("lvedd"), values.get("lvesd")
        if lvedd is not None and lvesd is not None and lvesd >= lvedd:
            # Systolic diameter not smaller than the diastolic one: labels or
            # phases swapped — EF/FS/SV are left empty rather than negative.
            warnings.append(CalcWarning("lvesd_not_below_lvedd", input_id="lvesd", value=lvesd))
    return CalculatorResult(calculator_id=spec.id, outputs=tuple(outputs), warnings=tuple(warnings))


def evaluate(inputs: Mapping[str, InputValue], *, standalone: bool = False) -> CalculationsSnapshot:
    """Run every registered calculator; missing inputs leave outputs empty."""
    ordered = tuple(
        inputs[input_id] if input_id in inputs else InputValue(input_id, None) for input_id in all_input_ids()
    )
    results = tuple(_evaluate_calculator(spec, inputs) for spec in CALCULATORS)
    return CalculationsSnapshot(
        inputs=ordered,
        results=results,
        standalone=standalone,
        bsa_basis=_bsa_basis(inputs),
    )


def _bsa_basis(inputs: Mapping[str, InputValue]) -> BsaBasis:
    """Record which BSA the calculators used and where it came from (QH-1b.2)."""
    bsa = inputs.get("bsa")
    height = inputs.get("height")
    weight = inputs.get("weight")
    if bsa is None or not bsa.available or bsa.value is None:
        return BsaBasis(
            None,
            BSA_SOURCE_MISSING,
            height.value if height is not None and height.available else None,
            weight.value if weight is not None and weight.available else None,
        )
    source = BSA_SOURCE_MANUAL if bsa.source == SOURCE_MANUAL else BSA_SOURCE_DERIVED
    return BsaBasis(
        float(bsa.value),
        source,
        height.value if height is not None and height.available else None,
        weight.value if weight is not None and weight.available else None,
    )
