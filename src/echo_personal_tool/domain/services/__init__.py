"""Domain services, with compatibility exports loaded only when requested.

Reading report-layout defaults during startup must not import the segmentation
stack (numpy/scipy) before the first window can be painted.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from echo_personal_tool.domain.services.segmentation_service import (
        logits_to_mask,
        mask_to_contour,
        papillary_mask_cleanup,
        prepare_tensor,
        smooth_contour,
    )

__all__ = [
    "logits_to_mask",
    "mask_to_contour",
    "papillary_mask_cleanup",
    "prepare_tensor",
    "smooth_contour",
]


def __getattr__(name: str) -> Any:
    if name not in __all__:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from echo_personal_tool.domain.services import segmentation_service

    value = getattr(segmentation_service, name)
    globals()[name] = value
    return value
