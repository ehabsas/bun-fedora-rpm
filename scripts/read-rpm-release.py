#!/usr/bin/env python3
"""Read the RPM Release from the first matching SPEC changelog entry."""
from __future__ import annotations
import argparse
import re
from pathlib import Path

def read_release(spec_path: Path, version: str, default: str = "1") -> str:
    text = spec_path.read_text(encoding="utf-8")
    if text.count("%changelog") != 1:
        raise ValueError("SPEC must contain exactly one %changelog section")
    changelog = text.split("%changelog", 1)[1]
    first_entry = next((line for line in changelog.splitlines() if line.startswith("* ")), None)
    if first_entry is None:
        return default
    match = re.search(r" - " + re.escape(version) + r"-([1-9][0-9]*)$", first_entry)
    return match.group(1) if match else default

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--spec", type=Path, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--default", default="1")
    args = parser.parse_args()
    if not re.fullmatch(r"[1-9][0-9]*", args.default):
        parser.error("--default must be a positive integer")
    print(read_release(args.spec, args.version, args.default))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
