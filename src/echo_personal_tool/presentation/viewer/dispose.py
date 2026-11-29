"""Owner-scoped viewer teardown (extracted from ViewerWidget).

Disposal must be idempotent and must break the QObject reference cycles
(§7.3): every generation-scoped controller is disposed through its optional
``dispose`` hook, the long-lived transport (not generation-scoped, but it
owns a debounce timer) is disposed explicitly, the loupe key relay cycle
that segfaults on Linux when deleted after GC is removed, the stray timers
are stopped and disconnected (they accumulate against the 50/500-cycle
budget) and no measurement data survives the viewer's life (S2-04).
"""

from __future__ import annotations

from typing import Any


def dispose_viewer_resources(v: Any) -> None:
    """Tear the viewer down: idempotent, breaks QObject cycles (§7.3)."""
    for c in getattr(v, "_all_qh3_controllers", ()):
        dispose = getattr(c, "dispose", None)
        if callable(dispose):
            try:
                dispose()
            except RuntimeError:
                pass
    doppler = getattr(v, "doppler", None)
    if doppler is not None:
        try:
            doppler.dispose()
        except RuntimeError:
            pass
    # The transport is not generation-scoped, so it is not in the
    # controller inventory; it still owns a debounce timer that must stop.
    transport = getattr(v, "transport", None)
    if transport is not None:
        transport.dispose()
    # Break the relay cycle that segfaults on Linux if not deleted before GC
    relay = getattr(v, "_loupe_key_relay", None)
    if relay is not None:
        v._remove_loupe_key_relay()
    # Timers that accumulate if not stopped (50/500-cycle budget)
    import warnings

    for attr in ("_calibration_ok_timer",):
        t = getattr(v, attr, None)
        if t is not None:
            try:
                t.stop()
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore", RuntimeWarning)
                    t.timeout.disconnect()
            except (RuntimeError, TypeError):
                pass
    # S2-04: no measurement data survives beyond tab/viewer life.
    v.clear_undo_redo()
