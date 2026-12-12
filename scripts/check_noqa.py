#!/usr/bin/env python3
"""Per-file/per-code noqa ratchet. --fix can only lower an existing baseline.

Tokenization excludes strings/docstrings; blanket and file-wide suppressions
have separate buckets so neither can replace a narrow suppression unnoticed.
To deliberately authorize growth, review an explicit baseline edit in a PR.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import tokenize
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIRECTIVE = re.compile(r"#\s*(?:(ruff|flake8):\s*)?noqa\b(?::\s*([A-Z]+\d+(?:[ ,]+[A-Z]+\d+)*))?", re.I)


def scan_source(root: Path) -> dict[str, dict[str, int]]:
    """Count actual comment directives, failing closed on invalid Python."""
    result = {}
    for path in sorted(root.rglob("*.py")):
        counts: Counter[str] = Counter()
        source = path.read_text(encoding="utf-8")
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type != tokenize.COMMENT:
                continue
            match = DIRECTIVE.search(token.string)
            if match is None:
                continue
            scope = "file:" if match[1] else "line:"
            codes = re.findall(r"[A-Z]+\d+", match[2].upper()) if match[2] else ["ALL"]
            counts.update(scope + code for code in set(codes))
        if counts:
            result[path.relative_to(root).as_posix()] = dict(sorted(counts.items()))
    return result


def find_violations(current: dict, baseline: dict) -> list[str]:
    """No file/code bucket may grow, even if another file has shrunk."""
    return [
        f"{name}: {code} grew from {baseline.get(name, {}).get(code, 0)} to {count}"
        for name, codes in sorted(current.items())
        for code, count in sorted(codes.items())
        if count > baseline.get(name, {}).get(code, 0)
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "src")
    parser.add_argument("--baseline", type=Path, default=ROOT / "scripts/noqa_baseline.json")
    parser.add_argument("--fix", action="store_true")
    args = parser.parse_args(argv)
    try:
        current = scan_source(args.source)
        payload = json.loads(args.baseline.read_text(encoding="utf-8"))
        if payload["version"] != 1:
            raise ValueError("unsupported noqa baseline version")
        violations = find_violations(current, payload["files"])
        if violations:
            sys.stderr.write("noqa ratchet failed:\n" + "\n".join(violations) + "\n")
            return 1
        if args.fix:
            args.baseline.write_text(
                json.dumps({"version": 1, "files": current}, indent=2) + "\n", encoding="utf-8"
            )
    except (OSError, ValueError, KeyError, tokenize.TokenError, IndentationError) as exc:
        sys.stderr.write(f"noqa ratchet: {exc}\n")
        return 2
    sys.stdout.write(f"noqa ratchet passed: {sum(sum(c.values()) for c in current.values())} code suppressions\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
