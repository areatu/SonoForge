"""Global UI scale multiplier (Э4 / D-26).

Two different problems, two different mechanisms:

* **OS scaling** (Windows 125 / 150 / 200 %) — Qt 6 already lives in
  device-independent pixels and multiplies geometry, styles and painting by
  the screen's ``devicePixelRatio`` (Per-Monitor DPI Aware V2 on Windows).
  Our job is to not fall out of that model; building a second scale on top
  of Qt is exactly what the Telegram Desktop counter-example warns about.
* **A large 4K screen at 100 %** — the OS does not scale anything, so the
  interface is physically small and the user needs an explicit multiplier.
  Qt's supported mechanism is ``QT_SCALE_FACTOR``, which must be set before
  ``QApplication`` is created.  It is applied verbatim (the rounding policy
  does not apply to it, verified in the sandbox), so a 25 % step gives a
  fractional ``devicePixelRatio`` that Qt renders exactly.

The multiplier is therefore applied once, as an environment variable, and
everything else keeps working in logical pixels.

Because the variable is inherited by every child process, the module also owns
its *provenance*: a value we wrote is marked with
:data:`UI_SCALE_OWN_ENV_VAR`, so a switch back to Auto can remove it — while a
``QT_SCALE_FACTOR`` that the user set by hand is never touched.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import MutableMapping

    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QScreen

# The Auto marker, the allowed 25 % steps and their normalisation are part of the
# application settings contract (S2-03, #307). They are defined in the contract
# module, not in the Qt-free facade: the facade loads this adapter lazily, so an
# import of the facade from here would close a cycle (#328). Re-exported for
# existing callers.
from echo_personal_tool.application.preferences_contract import UI_SCALE_AUTO
from echo_personal_tool.application.preferences_contract import UI_SCALE_CHOICES as UI_SCALE_CHOICES
from echo_personal_tool.application.preferences_contract import normalize_ui_scale as normalize_ui_scale
from echo_personal_tool.infrastructure.safe_diagnostics import log_boundary_failure

logger = logging.getLogger(__name__)

SCALE_STEP_PERCENT = 25
MIN_UI_SCALE_PERCENT = 100
MAX_UI_SCALE_PERCENT = 250

UI_SCALE_ENV_VAR = "QT_SCALE_FACTOR"

#: Companion marker of a multiplier *we* wrote.  ``QT_SCALE_FACTOR`` is
#: inherited by the restarted process, and Auto/100 % deliberately never touch a
#: variable that a user may have set by hand — so without the marker the previous
#: run's value leaked into the next one (150 % → restart → Auto still saw 1.5).
#: A variable is ours only when this marker says so *and* it carries the value we
#: wrote: the marker cannot travel through a third-party launcher that sets
#: ``QT_SCALE_FACTOR`` itself, so the pair is checked instead of the marker alone.
UI_SCALE_OWN_ENV_VAR = "SONOFORGE_UI_SCALE"

#: A 4K-class screen at 100 % is the case the one-time hint exists for.
HINT_MIN_PHYSICAL_WIDTH = 3600
HINT_SUGGESTED_PERCENT = 150
_HINT_SETTINGS_KEY = "ui_scale_hint_shown"


def scale_factor_value(percent: int) -> float | None:
    """Environment value for ``percent``; ``None`` for Auto."""
    percent = normalize_ui_scale(percent)
    if percent == UI_SCALE_AUTO or percent == 100:
        # 100 % is the same as "do not scale": leave the environment alone so
        # an externally set QT_SCALE_FACTOR keeps working.  A variable *we* wrote
        # is removed by :func:`apply_ui_scale_environment`.
        return None
    return percent / 100.0


def format_scale_factor(percent: int) -> str:
    """``150`` → ``"1.5"`` (the value written to the environment)."""
    value = percent / 100.0
    return f"{value:g}"


def owns_scale_variable(environ: MutableMapping[str, str] | None = None) -> bool:
    """True when ``QT_SCALE_FACTOR`` in *environ* was written by us.

    Two conditions, both required: our marker ``SONOFORGE_UI_SCALE`` is present
    and the multiplier carries the value we wrote along with it.  A marker left
    alone (or inherited through a shell that the user has since edited, e.g.
    ``QT_SCALE_FACTOR=2`` by hand) therefore never turns a foreign value into
    ours and the "Auto never overrides the user" rule stays intact.
    """
    target = os.environ if environ is None else environ
    if target.get(UI_SCALE_OWN_ENV_VAR) != "1":
        return False
    value = target.get(UI_SCALE_ENV_VAR)
    if value is None:
        return False
    try:
        return float(value) > 0.0
    except ValueError:
        return False


def apply_ui_scale_environment(
    percent: int,
    *,
    environ: MutableMapping[str, str] | None = None,
) -> str | None:
    """Write ``QT_SCALE_FACTOR`` for the multiplier *before* ``QApplication``.

    Returns the value written, or ``None`` when the variable was left alone
    (Auto/100 %).  Auto never clears a variable whose origin is unknown — a user
    may launch the app with ``QT_SCALE_FACTOR`` set deliberately.  A variable
    that *we* wrote is removed instead: otherwise it is inherited by the
    restarted process and one run keeps the multiplier of the run before it.
    """
    target = os.environ if environ is None else environ
    if scale_factor_value(percent) is None:
        if owns_scale_variable(target):
            target.pop(UI_SCALE_ENV_VAR, None)
            target.pop(UI_SCALE_OWN_ENV_VAR, None)
        return None
    text = format_scale_factor(normalize_ui_scale(percent))
    target[UI_SCALE_ENV_VAR] = text
    target[UI_SCALE_OWN_ENV_VAR] = "1"
    return text


def configure_high_dpi_rounding() -> None:
    """Pin Qt's rounding policy explicitly (must run before ``QApplication``).

    ``PassThrough`` is Qt 6's default and the right choice here: fractional
    125/150 % OS scales are honoured exactly and Qt renders at the fractional
    ``devicePixelRatio``.  Rounding to whole factors would either shrink or
    overshoot the user's OS setting.  Pinned by a test so a future change to
    the default cannot silently alter every window geometry.
    """
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)


def physical_screen_width(screen: QScreen) -> int:
    """Screen width in physical pixels (logical size × devicePixelRatio)."""
    try:
        return int(round(screen.geometry().width() * screen.devicePixelRatio()))
    except Exception as exc:  # noqa: BLE001 - a probe must never break startup
        log_boundary_failure(logger, "ui_scale.screen_width", exc, code="unavailable", level=logging.DEBUG)
        return 0


def should_suggest_scale(screen: QScreen | None, percent: int) -> bool:
    """True when a one-time "try 150 %" hint is worth showing.

    Heuristic: the screen is 4K-class **in physical pixels** while the OS (and
    the multiplier) report 100 %, i.e. everything is drawn at 1:1.  A 27-inch
    4K monitor at 100 % is exactly this case; a 3440×1440 ultrawide at 100 %
    has comfortable physical size and is below the threshold.
    """
    if screen is None or normalize_ui_scale(percent) != UI_SCALE_AUTO:
        return False
    if screen.devicePixelRatio() > 1.0:
        return False
    return physical_screen_width(screen) >= HINT_MIN_PHYSICAL_WIDTH


def _settings_store() -> QSettings:
    from echo_personal_tool.infrastructure.user_preferences import _settings_store as store

    return store()


def ui_scale_hint_shown() -> bool:
    store = _settings_store()
    value = store.value(_HINT_SETTINGS_KEY, False)
    if isinstance(value, str):
        return value.lower() in ("true", "1", "yes")
    return bool(value)


def mark_ui_scale_hint_shown() -> None:
    store = _settings_store()
    store.setValue(_HINT_SETTINGS_KEY, True)
    store.sync()


def restart_environment(
    percent: int,
    *,
    environ: MutableMapping[str, str] | None = None,
) -> dict[str, str]:
    """Environment for the restart of the application at *percent*.

    The restarted process re-reads the multiplier from the saved preferences and
    calls :func:`apply_ui_scale_environment` again, so whatever we leave here is
    the starting point for that call.  The rule is the same one, applied one
    process earlier: a variable we wrote is replaced by the value of the new
    setting (and removed when the new setting is Auto/100 %), a variable whose
    origin is unknown is inherited untouched.

    This matters because ``QProcess`` starts the child with our own environment:
    with a plain inheritance the 150 % of the previous run survived into the next
    launch, where Auto neither overwrote nor cleared it — the interface stayed
    150 % for exactly one run after the user went back to Auto.
    """
    source = os.environ if environ is None else environ
    child = dict(source)
    if owns_scale_variable(source):
        child.pop(UI_SCALE_ENV_VAR, None)
        child.pop(UI_SCALE_OWN_ENV_VAR, None)
    apply_ui_scale_environment(percent, environ=child)
    # Never hand a marker to the child without the value it describes: a marker
    # with a foreign value would let Auto delete a variable the user owns.
    if UI_SCALE_ENV_VAR not in child:
        child.pop(UI_SCALE_OWN_ENV_VAR, None)
    return child


def restart_command() -> tuple[str, list[str]]:
    """Command that starts a fresh copy of this application."""
    args = [arg for arg in sys.argv[1:] if arg not in ("--version", "-V")]
    if getattr(sys, "frozen", False):
        return sys.executable, args
    return sys.executable, ["-m", "echo_personal_tool", *args]


def _saved_ui_scale_percent() -> int:
    """The multiplier the next run reads from the saved preferences."""
    try:
        from echo_personal_tool.infrastructure.user_preferences import load_user_preferences

        return normalize_ui_scale(getattr(load_user_preferences(), "ui_scale_percent", UI_SCALE_AUTO))
    except Exception as exc:  # noqa: BLE001 - a restart must not fail on a probe
        log_boundary_failure(logger, "ui_scale.restart", exc, code="unavailable", level=logging.DEBUG)
        return UI_SCALE_AUTO


def _start_detached(program: str, args: list[str], environment: dict[str, str]) -> bool:
    """Run *program* detached with *environment*; split out so tests can watch it."""
    from PySide6.QtCore import QProcess, QProcessEnvironment

    process = QProcess()
    process.setProgram(program)
    process.setArguments(args)
    child = QProcessEnvironment()
    for key, value in environment.items():
        child.insert(key, value)
    process.setProcessEnvironment(child)
    return bool(process.startDetached())


def restart_application() -> bool:
    """Start a detached copy of the application; the caller quits the current one.

    The child gets an explicit environment (:func:`restart_environment`) built
    from the *saved* multiplier instead of a blind copy of the current one, so a
    change to Auto does not drag the previous run's ``QT_SCALE_FACTOR`` along.
    """
    program, args = restart_command()
    try:
        return _start_detached(program, args, restart_environment(_saved_ui_scale_percent()))
    except Exception as exc:  # noqa: BLE001 - restart is best-effort, the setting is already saved
        log_boundary_failure(logger, "ui_scale.restart", exc, code="failed", level=logging.WARNING)
        return False
