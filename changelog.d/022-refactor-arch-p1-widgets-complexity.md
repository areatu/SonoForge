- `refactor(arch)`: аудит P1 / C3–C5 — `MainWindow` и `ViewerWidget` сведены к фасадам над фичевыми mixin-методами (740/421 строк), пять целевых функций снижены до CC ≤ 15; Qt-стабы активируются воспроизводимо, presentation mypy ratchet 664 → 598.

## Summary

Implements the P1/C3–C5 slice of the 2026-12-06 audit: `MainWindow` and
`ViewerWidget` become small facades over feature mixins, and the five audited
high-complexity functions are decomposed with named helpers and guard clauses.
Qt stub activation in CI is made reproducible.

## Changes

- Moved 311 `MainWindow` methods into 13 feature mixins and 351 `ViewerWidget`
  methods into 8 mixins, retaining the original method sets, Qt overrides,
  compatibility exports, and known monkeypatch seams.
- Reduced `main_window.py` to 740 lines / 43 direct methods and
  `viewer_widget.py` to 421 lines / 8 direct methods; refreshed the class-size
  baseline and added explicit facade-size/direct-method assertions.
- Reduced all five C5 targets to CC ≤ 15: Samsung tick calibration, phase
  timeline construction, temporal fusion, presenter live overlays, and window
  keyboard dispatch. No D/F blocks remain in the changed implementation files.
- Annotated all new mixin functions and added them to strict mypy coverage.
  The presentation ratchet decreases from 664 to 598 errors.
- Added `scripts/activate_pyside6_stubs.py` and wired it into lint CI and the
  reproducible typecheck matrix. It activates the stubs bundled with the pinned
  PySide6/shiboken6 wheels instead of relying on local `py.typed` files or a
  separately versioned stub package.
- Added activation tests and strengthened the class-size regression test.
- Fixed the changelog-fragment format caught by the documentation hygiene gate.
- Fixed non-native `QFileDialog` Russian localization: captions are reapplied
  after Qt's show-time retranslation, which otherwise changed «Выбрать» to
  «Открыть». The GUI regression test explicitly simulates that overwrite.
- Removed a broad-except ratchet regression in the Samsung fallback refactor
  and replaced a new type-ignore with an explicit typed call boundary.
- Refreshed the function-length, ID-reference, type-ignore, and untested-module
  ratchets after the extraction, and registered the two Samsung fallback
  diagnostic operations with the safe support-log projection allowlist.
- Added facade/mixin composition regressions so every extracted feature module
  remains explicitly covered by the public widget classes.

## Validation

- Focused C5, architecture, class-size, mypy-ratchet, and stub-activation tests:
  195 passed, 1 skipped.
- Strict mypy: 743 source files, no issues.
- Presentation ratchet: 598 errors within the refreshed 598 ceiling.
- Ruff, formatting, `py_compile`, class-size ratchet, and `git diff --check`: pass.
- AST inventory comparison: no original `MainWindow` or `ViewerWidget` methods
  lost.

Full Qt/presentation tests could not run in the isolated environment because
system libraries `libGL.so.1`, `libEGL.so.1`, `libxkbcommon.so.0`, and
`libdbus-1.so.3` are unavailable. CI remains the authoritative GUI gate.
