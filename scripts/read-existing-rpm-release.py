#!/usr/bin/env python3
"""Read the highest RPM release identity already present in a GitHub Release."""
from __future__ import annotations
import argparse
import re
import sys


def highest_release(version: str, asset_names: list[str]) -> str:
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[.-][0-9A-Za-z.-]+)?", version):
        raise ValueError(f"Invalid Bun version: {version!r}")
    patterns = (
        re.compile(rf"^bun-{re.escape(version)}-([1-9][0-9]*)\.fc44\.src\.rpm$"),
        re.compile(r"^COPR-(?:SUBMITTED|SUCCESS|FAILED)-([1-9][0-9]*)\.json$"),
    )
    releases = []
    for name in asset_names:
        for pattern in patterns:
            match = pattern.fullmatch(name)
            if match:
                releases.append(int(match.group(1)))
                break
    return str(max(releases)) if releases else ""


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    try:
        print(highest_release(args.version, sys.stdin.read().splitlines()))
    except ValueError as exc:
        print(f"RPM release resolver error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
