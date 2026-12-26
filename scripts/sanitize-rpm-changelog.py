#!/usr/bin/env python3
"""Escape RPM macro introducers in historical changelog entries."""

from __future__ import annotations

import argparse
import re
from pathlib import Path


CHANGELOG_MARKER = re.compile(r"(?m)^%changelog[ \t]*\r?$")


def sanitize_spec_text(spec_text: str) -> str:
    """Escape literal percent signs only inside %changelog, idempotently."""
    marker = CHANGELOG_MARKER.search(spec_text)
    if marker is None:
        raise ValueError("Expected exactly one %changelog section")
    if CHANGELOG_MARKER.search(spec_text, marker.end()) is not None:
        raise ValueError("Expected exactly one %changelog section")

    before = spec_text[: marker.end()]
    changelog = spec_text[marker.end() :]
    # Preserve already escaped %% sequences, while escaping every untrusted
    # percent that RPM would otherwise interpret as a macro or expression.
    changelog = re.sub(\n        r"%+",\n        lambda match: match.group(0) if len(match.group(0)) % 2 == 0 else match.group(0) + "%",\n        changelog,\n    )
    return before + changelog


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", required=True, type=Path)
    args = parser.parse_args()

    original = args.spec.read_text(encoding="utf-8")
    sanitized = sanitize_spec_text(original)
    if sanitized != original:
        args.spec.write_text(sanitized, encoding="utf-8")
        print(f"Sanitized historical RPM changelog in {args.spec}")
    else:
        print(f"RPM changelog is already sanitized in {args.spec}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
