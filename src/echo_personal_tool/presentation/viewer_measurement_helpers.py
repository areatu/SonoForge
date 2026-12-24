"""Pure helpers extracted from :class:`ViewerWidget` (spec 474 decomposition).

These functions used to live as private methods of ``ViewerWidget``.  They
touch no viewer state — only measurement/contour values and catalog formatting
— so they live here as module-level functions to keep ``ViewerWidget`` from
growing past its size ceiling.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from echo_personal_tool.domain.measurement_catalog import format_measurement
from echo_personal_tool.domain.models import Contour
from echo_personal_tool.domain.models.linear_measurement import LinearMeasurement
from echo_personal_tool.domain.services.nomenclature import catalog_label
from echo_personal_tool.domain.services.organ_volumes import derived_volumes


def with_measurement_identity(contour: Contour) -> Contour:
    """Give a freshly drawn contour its stable id (item 10 of the 2026-11-06 list).

    A name has to be addressable: the picker that names the polygon right
    after it closes and the report card that renames it later both travel
    by ``measurement_id``, and a document without one could not tell two
    polygons of one frame apart.
    """
    if contour.measurement_id:
        return contour
    from echo_personal_tool.domain.services.doppler_repeats import new_measurement_id

    return replace(contour, measurement_id=new_measurement_id())


def derived_volume_lines(stored: Mapping[Any, LinearMeasurement]) -> list[str]:
    """Volume lines while a caliper is being dragged (issue 558 follow-up).

    The viewer rewrites the results box itself during a drag, from the calipers
    it holds. A volume whose dimensions lie on several clips is therefore back
    only on release, when the regular on-image results are printed again.
    """
    return [
        f"{catalog_label(volume.measurement_id)}: "
        f"{format_measurement(volume.measurement_id, volume.volume_ml, 'mL')} mL"
        for volume in derived_volumes(stored.values())
    ]
