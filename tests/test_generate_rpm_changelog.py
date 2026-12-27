#!/usr/bin/env python3
"""Tests for GitHub-derived RPM changelog generation."""

from __future__ import annotations

import datetime as dt
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "scripts" / "generate-rpm-changelog.py"
SPEC = importlib.util.spec_from_file_location("generate_rpm_changelog", GENERATOR)
changelog = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(changelog)


class ChangelogTests(unittest.TestCase):
    def test_commit_filter_excludes_internal_work(self):
        self.assertIsNone(changelog.useful_subject("test: fix flaky fetch test (#123)"))
        self.assertIsNone(changelog.useful_subject("mordant: remove unsafe pointer (#123)"))
        self.assertEqual(
            changelog.useful_subject("Bun.serve: fix duplicate content headers (#123)"),
            "Bun.serve: fix duplicate content headers",
        )

    def test_commit_subject_escapes_rpm_macro_injection(self):
        subject = changelog.useful_subject(
            "fix: handle %(touch PWNED) in parser"
        )
        self.assertEqual(subject, "fix: handle %%(touch PWNED) in parser")

    def test_commit_subject_is_truncated_before_percent_escaping(self):
        subject = changelog.useful_subject("fix: " + ("x" * 234) + "%")
        self.assertEqual(len(subject), 241)
        self.assertTrue(subject.endswith("%%"))

    def test_render_uses_github_commit_messages_and_groups(self):
        commits = [
            {"sha": "abcdef012345", "commit": {"message": "Bun.serve: fix duplicate headers (#2)"}},
            {"sha": "123456789abc", "commit": {"message": "Add support for URLPattern search params (#1)"}},
            {"sha": "fedcba987654", "commit": {"message": "test: add regression coverage (#3)"}},
            {"sha": "aabbccddeeff", "commit": {"message": "Speed up package resolution (#4)"}},
        ]
        entry = changelog.render_entry("1.5.0", dt.date(2026, 12, 18), commits)
        self.assertIn("Fri Dec 18 2026", entry)
        self.assertIn("Features and improvements", entry)
        self.assertIn("Bug fixes", entry)
        self.assertIn("Performance", entry)
        self.assertIn("Bun.serve: fix duplicate headers", entry)
        self.assertNotIn("regression coverage", entry)

    def test_updates_spec_and_preserves_previous_changelog(self):
        source = (
            "Name: bun\nVersion: %{bun_version}\n"
            "%{!?bun_release: %global bun_release 1}\n"
            "Release: %{bun_release}%{?dist}\n"
            "%description\nBun\n%changelog\n"
            "* Mon Dec 14 2026 Packager - 1.4.5-1\n- Previous entry\n"
        )
        entry = "* Fri Dec 18 2026 Packager - 1.5.0-1\n- New upstream changes"
        result = changelog.update_spec(source, "1.5.0", entry)
        self.assertIn("Version:        1.5.0", result)
        self.assertLess(result.index("1.5.0-1"), result.index("1.4.5-1"))
        self.assertIn("- Previous entry", result)
        self.assertEqual(changelog.update_spec(result, "1.5.0", entry), result)
        self.assertIn("%{!?bun_release: %global bun_release 1}", result)
        release_two = "* Fri Dec 18 2026 Packager - 1.5.0-2\n- Rebuilt packaging fixes"
        result_existing = changelog.update_spec(result, "1.5.0", release_two, 2)
        self.assertIn("%{!?bun_release: %global bun_release 2}", result_existing)
        self.assertIn("Release: %{bun_release}%{?dist}", result_existing)
        result_two = changelog.update_spec(source, "1.5.0", release_two, 2)
        self.assertIn("1.5.0-2", result_two)
        self.assertEqual(
            changelog.update_spec(result_two, "1.5.0", release_two, 2),
            result_two,
        )

    def test_render_limits_each_changelog_category(self):
        commits = [
            {"sha": f"{index:040x}", "commit": {"message": f"Add support for API feature {index}"}}
            for index in range(10)
        ]
        entry = changelog.render_entry("1.5.0", dt.date(2026, 12, 18), commits)
        self.assertIn("4 additional upstream changes omitted", entry)
        self.assertIn("API feature 0", entry)
        self.assertIn("API feature 5", entry)
        self.assertNotIn("API feature 6", entry)

    def test_fails_if_no_user_facing_changes(self):
        with self.assertRaises(RuntimeError):
            changelog.render_entry(
                "1.5.0",
                dt.date(2026, 12, 18),
                [{"commit": {"message": "test: update fixtures"}}],
            )

    def test_missing_changelog_section_is_rejected(self):
        with self.assertRaises(ValueError):
            changelog.update_spec("Name: bun\n", "1.5.0", "entry")


if __name__ == "__main__":
    unittest.main()
