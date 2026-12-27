#!/usr/bin/env python3
"""Build an RPM changelog from the official Bun GitHub release and commit history."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"
REPO = "oven-sh/bun"
PACKAGER = "Ehab El-Gedawy <ehabsas@gmail.com>"
MAX_ITEMS_PER_SECTION = 6
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+(?:[-.][0-9A-Za-z.-]+)?$")
SKIP = re.compile(
    r"^(?:test|tests|ci|build|docs?|chore|refactor|style|format|lint|"
    r"deps?|vendor|bench|benchmark|types|typing|mordant|unsafe|"
    r"remove .*unsafe|replace .*flags|bump webkit)\s*[:(]",
    re.IGNORECASE,
)
INTERNAL = re.compile(
    r"\b(?:test|tests|flaky|benchmark|benchmarks|lint|format|formatter|"
    r"refactor|internal|unsafe|mordant|webkit|compiler internals|"
    r"dead code|unused code|code cleanup|cleanup|CI)\b",
    re.IGNORECASE,
)
USER_FACING = re.compile(
    r"\b(?:fix|fixed|fixes|bug|crash|regression|feature|feat|add|adds|"
    r"added|support|supports|improve|improves|improved|speed|faster|"
    r"performance|allow|allows|prevent|prevents|handle|handles|"
    r"correct|preserve|preserves|reject|rejects|resolve|resolves|"
    r"implement|implements|enable|enables|disable|disables|"
    r"change|changes|update|updates)\b",
    re.IGNORECASE,
)


def api_get(path: str, token: str | None = None):
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "bun-fedora-rpm-changelog",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(f"{API}{path}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:1000]
        raise RuntimeError(f"GitHub API {path} returned HTTP {exc.code}: {detail}") from exc


def release_history(version: str, token: str | None):
    tag = f"bun-v{version}"
    release = api_get(f"/repos/{REPO}/releases/tags/{tag}", token)
    if release.get("draft") or release.get("prerelease"):
        raise RuntimeError(f"{tag} is not a published stable release")
    releases = api_get(f"/repos/{REPO}/releases?per_page=100", token)
    stable = [
        item for item in releases
        if not item.get("draft") and not item.get("prerelease")
        and str(item.get("tag_name", "")).startswith("bun-v")
    ]
    stable.sort(key=lambda item: item.get("published_at") or "", reverse=True)
    index = next((i for i, item in enumerate(stable) if item.get("tag_name") == tag), None)
    if index is None:
        raise RuntimeError(f"Could not locate {tag} in GitHub release history")
    if index + 1 >= len(stable):
        raise RuntimeError(f"No previous stable Bun release found before {tag}")
    previous = stable[index + 1]
    published = release.get("published_at")
    if not published:
        raise RuntimeError(f"GitHub release {tag} has no published_at date")
    release_date = dt.datetime.fromisoformat(published.replace("Z", "+00:00")).date()
    return tag, previous["tag_name"], release_date


def commits_between(previous_tag: str, tag: str, token: str | None):
    compare = api_get(f"/repos/{REPO}/compare/{previous_tag}...{tag}", token)
    if compare.get("status") not in {"ahead", "diverged"}:
        raise RuntimeError(
            f"Unexpected GitHub compare status for {previous_tag}...{tag}: "
            f"{compare.get('status')!r}"
        )
    base = (compare.get("merge_base_commit") or {}).get("sha")
    head = (compare.get("commits") or [{}])[-1].get("sha")
    if not base or not head:
        raise RuntimeError("GitHub compare response did not contain merge-base/head commits")

    # The compare endpoint limits its embedded commit list. Walk the commits
    # endpoint backwards from the release tag until the exact merge base.
    collected = []
    found_base = False
    for page in range(1, 101):
        page_items = api_get(
            f"/repos/{REPO}/commits?sha={tag}&per_page=100&page={page}", token
        )
        if not page_items:
            break
        for item in page_items:
            if item.get("sha") == base:
                found_base = True
                break
            collected.append(item)
        if found_base:
            break
    if not found_base:
        raise RuntimeError(
            f"Could not reach compare merge base {base} while paging {tag}; "
            "refusing to publish an incomplete changelog"
        )
    if not collected:
        raise RuntimeError(f"No commits found between {previous_tag} and {tag}")
    return collected, base


def useful_subject(message: str) -> str | None:
    subject = (message or "").splitlines()[0].strip()
    if not subject or subject.lower().startswith(("merge ", "revert ")):
        return None
    if SKIP.search(subject):
        return None
    # Exclude obvious implementation-only maintenance even when it has a PR.
    if INTERNAL.search(subject) and not re.search(
        r"\b(?:fix|crash|regression|security|vulnerability)\b", subject, re.I
    ):
        return None
    if not USER_FACING.search(subject):
        return None
    subject = re.sub(r"\s+\(#\d+\)$", "", subject).strip()
    subject = re.sub(r"\s+", " ", subject)
    # Commit subjects are untrusted input: escape RPM macro introducers
    # only after applying the display-length limit.
    return subject[:240].replace("%", "%%")


def render_entry(version: str, release_date: dt.date, commits: list[dict], release_number: int = 1) -> str:
    groups = {"Features and improvements": [], "Bug fixes": [], "Performance": []}
    seen = set()
    for commit in commits:  # GitHub commits API returns newest first.
        data = commit.get("commit", {})
        subject = useful_subject(data.get("message", ""))
        if not subject:
            continue
        key = subject.casefold()
        if key in seen:
            continue
        seen.add(key)
        if re.search(r"\b(?:fix|bug|crash|regression|reject|prevent)\b", subject, re.I):
            section = "Bug fixes"
        elif re.search(r"\b(?:perf|performance|faster|speed|optimis|optimis|reduce latency)\b", subject, re.I):
            section = "Performance"
        else:
            section = "Features and improvements"
        sha = commit.get("sha", "")
        short = sha[:7] if sha else ""
        groups[section].append(f"- {subject}" + (f" ({short})" if short else ""))

    # Keep RPM changelogs scannable: retain the six newest useful changes
    # in each category and point readers to the complete upstream release notes.
    for section, bullets in groups.items():
        omitted = max(0, len(bullets) - MAX_ITEMS_PER_SECTION)
        groups[section] = bullets[:MAX_ITEMS_PER_SECTION]
        if omitted:
            groups[section].append(
                f"- {omitted} additional upstream changes omitted; see the release notes."
            )

    meaningful = sum(map(len, groups.values()))
    if meaningful == 0:
        raise RuntimeError(
            f"No confidently user-facing commits could be extracted for Bun {version}; "
            "refusing to create a generic or fabricated changelog entry"
        )
    lines = [f"* {release_date.strftime('%a %b %d %Y')} {PACKAGER} - {version}-{release_number}"]
    for section, bullets in groups.items():
        if bullets:
            lines.append(f"- {section}:")
            lines.extend(f"  {bullet}" for bullet in bullets)
    lines.append(f"- Upstream GitHub release: https://github.com/{REPO}/releases/tag/bun-v{version}")
    return "\n".join(lines)


def update_spec(spec_text: str, version: str, entry: str, release_number: int = 1) -> str:
    if not VERSION_RE.fullmatch(version):
        raise ValueError(f"Invalid Bun version: {version}")
    if spec_text.count("%changelog") != 1:
        raise ValueError("Expected exactly one %changelog section in bun.spec")
    spec_text, count = re.subn(
        r"(?m)^Version:\s+.*$", f"Version:        {version}", spec_text, count=1
    )
    if count != 1:
        raise ValueError("Could not find exactly one Version field in bun.spec")
    release_pattern = re.compile(
        r"(?m)^%\\{!?\\?bun_release: %global bun_release [0-9]+\\}$"
    )
    spec_text, release_count = release_pattern.subn(
        lambda _match: "%{!?bun_release: %global bun_release " + str(release_number) + "}",
        spec_text,
    )
    if release_count != 1:
        raise ValueError(
            f"Expected exactly one bun_release fallback macro in bun.spec; found {release_count}"
        )
    changelog_at = spec_text.index("%changelog") + len("%changelog")
    old = spec_text[changelog_at:].lstrip("\n")
    if re.search(rf"(?m)^\* .* - {re.escape(version)}-{release_number}$", old):
        return spec_text
    old = re.sub(r"(?m)^\s*# Generated at build time.*\n?", "", old)
    new_tail = "\n" + entry + ("\n\n" + old.rstrip() if old.strip() else "") + "\n"
    return spec_text[:changelog_at] + new_tail


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--version", required=True)
    parser.add_argument("--release", type=int, default=1)
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--token", default=None)
    args = parser.parse_args()
    try:
        tag, previous, release_date = release_history(args.version, args.token)
        commits, base = commits_between(previous, tag, args.token)
        if args.release < 1:
            raise ValueError("RPM release number must be a positive integer")
        entry = render_entry(args.version, release_date, commits, args.release)
        original = args.spec.read_text(encoding="utf-8")
        updated = update_spec(original, args.version, entry, args.release)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(updated, encoding="utf-8")
        print(
            f"Updated bun.spec for {tag}: {len(commits)} commits scanned, "
            f"merge base {base}, release date {release_date}."
        )
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"changelog generation failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
