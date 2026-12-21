#!/usr/bin/env python3
"""Generate a deterministic RPM changelog from checked-in upstream release notes."""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path


PACKAGER = "Ehab El-Gedawy <ehabsas@gmail.com>"
VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:[-.]([0-9A-Za-z.-]+))?$")
DATE_RE = re.compile(r"^Upstream-Release-Date:\s*(\d{4}-\d{2}-\d{2})\s*$")


def version_key(value: str) -> tuple:
    match = VERSION_RE.fullmatch(value)
    if not match:
        raise ValueError(f"Invalid changelog version filename: {value!r}")
    major, minor, patch = (int(match.group(i)) for i in range(1, 4))
    suffix = match.group(4) or ""
    # Stable releases sort after prereleases of the same numeric version.
    return major, minor, patch, (1, "") if not suffix else (0, suffix)


def read_release(path: Path) -> tuple[dt.date | None, list[str]]:
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    release_date = None
    if lines:
        match = DATE_RE.fullmatch(lines[0])
        if match:
            release_date = dt.date.fromisoformat(match.group(1))
            lines = lines[1:]
            if lines and not lines[0].strip():
                lines = lines[1:]
    return release_date, lines


def rpm_lines(lines: list[str]) -> list[str]:
    # Preserve the upstream note text and its ordering; indent it under the
    # RPM entry instead of interpreting or shortening Markdown content.
    return [f"  {line}" if line else "  " for line in lines]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--changelog-dir", type=Path, default=Path("packaging/changelogs"))
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--release-date", type=dt.date.fromisoformat, default=None)
    args = parser.parse_args()

    version_key(args.version)
    if not args.spec.is_file():
        raise SystemExit(f"SPEC file not found: {args.spec}")

    release_files = sorted(
        args.changelog_dir.glob("*.txt"),
        key=lambda path: version_key(path.stem),
        reverse=True,
    )
    releases = []
    for path in release_files:
        release_version = path.stem
        release_date, notes = read_release(path)
        if release_date is None:
            raise SystemExit(
                f"{path} must start with Upstream-Release-Date: YYYY-MM-DD."
            )
        if version_key(release_version) <= version_key(args.version):
            releases.append((release_version, release_date, notes))

    if not any(item[0] == args.version for item in releases):
        release_date = args.release_date or dt.datetime.now(dt.timezone.utc).date()
        releases.insert(0, (args.version, release_date, []))

    today = dt.datetime.now(dt.timezone.utc).date()
    output = args.spec.read_text(encoding="utf-8")
    if output.count("%changelog") != 1:
        raise SystemExit("Expected exactly one %changelog section in bun.spec.")

    entries: list[str] = []
    for release_version, release_date, notes in releases:
        entry_date = release_date or today
        date_label = entry_date.strftime("%a %b %d %Y")
        entries.extend([
            f"* {date_label} {PACKAGER} - {release_version}-1",
            f"- Update Bun to {release_version}.",
            "- Package the upstream release for Fedora (x86_64 and aarch64).",
        ])
        if notes:
            entries.append("- Upstream release notes:")
            entries.extend(rpm_lines(notes))
        else:
            entries.append(
                f"- Upstream release summary is not available locally; add the complete notes to "
                f"{args.changelog_dir}/{release_version}.txt "
                f"(upstream: https://bun.com/blog/release-notes/bun-v{release_version})."
            )
        entries.append("")

    generated = output[: output.index("%changelog")] + "%changelog\n" + "\n".join(entries).rstrip() + "\n"
    generated = re.sub(
        r"(?m)^Version:\s+.*$",
        f"Version:        {args.version}",
        generated,
        count=1,
    )
    generated = re.sub(
        r"(?m)^Release:\s+.*$",
        "Release:        1%{?dist}",
        generated,
        count=1,
    )

    if not re.search(r"(?m)^Version:\s+" + re.escape(args.version) + r"$", generated):
        raise SystemExit("Failed to set the requested SPEC Version.")
    if not re.search(r"(?m)^Release:\s+1%\{\?dist\}$", generated):
        raise SystemExit("Failed to set the fixed Fedora RPM Release.")
    if "%autochangelog" in generated or "%autorelease" in generated:
        raise SystemExit("Generated SPEC still contains an rpmautospec macro.")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(generated, encoding="utf-8")
    print(f"Generated changelog for {len(releases)} upstream release(s):")
    for release_version, _, _ in releases:
        print(f"  - {release_version}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
