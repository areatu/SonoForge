"""Shared playback / freeze diagnostics and small tuning constants.

Re-homed from ``app_controller`` (seams 146-150) so the staying controller code
and the moved playback callbacks / factory leaves can both import them without
the ``controller`` layer importing ``app_controller`` (architecture boundary,
issue 328). The moved spec-ID comment was reworded into a reason, so no spec-ID
tokens remain here.
"""

from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from echo_personal_tool.infrastructure.playback_diagnostics import PlaybackDiagnostics

# Warn about the frame cache when a bulk load takes it this far past its budget.
_CACHE_WARN_BUDGET_FACTOR = 1.5

# Cines with at most this many frames are considered "short": prefetched in
# full (when they fit in the frame cache) so loop wrap-around, rewind, and
# start-from-first-frame never hit an un-cached frame.
_SMALL_CINE_MAX_FRAMES = 60

# Leading-static scan (skipping a frozen prefix when Play is pressed at frame 0):
# a floor between two deferred gen-0 collections (see _deferred_gc_collect).
_LEADING_STATIC_MAX_FRAMES = 16
# Row/column stride for the comparison. Full 720p frames as float32 cost 13.8-14.4 ms on
# the main thread for the whole scan and 11 MB of temporaries per frame; every 4th row and
# column keeps 57k of 2.7M pixels, the mean absolute difference stays unbiased on a static
# prefix, and all the decision does is move the playback start by up to 15 frames.
_LEADING_STATIC_STRIDE = 4
_LEADING_STATIC_DIFF_THRESHOLD = 1.0

# Static UI-safe message for a failed MP4 metadata probe: the raw reader
# exception may carry a path or codec payload, so it is never shown verbatim.
VIDEO_METADATA_FAILURE_MESSAGE = "Video metadata unavailable"

# Freeze diagnostics (set ECHO_FREEZE_DIAG=1 to enable).
_FREEZE_DIAG = os.environ.get("ECHO_FREEZE_DIAG", "0") == "1"
_diag_log = logging.getLogger("echo_freeze_diag")

# Playback diagnostics (set ECHO_PLAYBACK_DIAG=1 to enable).
_playback_diag: PlaybackDiagnostics | None
try:
    from echo_personal_tool.infrastructure.playback_diagnostics import diagnostics as _playback_diag
except ImportError:  # pragma: no cover - exercised only when the dep is unavailable
    _playback_diag = None
