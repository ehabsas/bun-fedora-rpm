#!/usr/bin/env python3
"""Regression tests for RPM changelog macro-injection protection."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "scripts" / "sanitize-rpm-changelog.py"
SPEC = importlib.util.spec_from_file_location("sanitize_rpm_changelog", HELPER)
sanitizer = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(sanitizer)


class ChangelogSanitizerTests(unittest.TestCase):
    def test_escapes_untrusted_percent_only_in_changelog(self):
        source = (
            "Name: bun\nVersion: 1.5.0\nRelease: 1%{?dist}\n"
            "%description\n100% safe in description\n"
            "%changelog\n"
            "* Fri Dec 18 2026 Packager - 1.5.0-1\n"
            "- fix: handle %(touch PWNED) in parser\n"
            "- literal 100% complete\n"
            "- already escaped %%{version}\n"
            "- odd percent run %%% stays literal\n"
        )
        result = sanitizer.sanitize_spec_text(source)
        self.assertIn("Release: 1%{?dist}", result)
        self.assertIn("100% safe in description", result)
        self.assertIn("handle %%(touch PWNED)", result)
        self.assertIn("literal 100%% complete", result)
        self.assertIn("already escaped %%{version}", result)
        self.assertIn("odd percent run %%%% stays literal", result)

    def test_sanitizing_is_idempotent(self):
        source = (
            "Name: bun\n%changelog\n"
            "* Fri Dec 18 2026 Packager - 1.5.0-1\n"
            "- literal 100% complete\n"
            "- odd percent run %%%\n"
        )
        once = sanitizer.sanitize_spec_text(source)
        self.assertEqual(sanitizer.sanitize_spec_text(once), once)

    def test_requires_one_changelog_section(self):
        with self.assertRaises(ValueError):
            sanitizer.sanitize_spec_text("Name: bun\n")
        with self.assertRaises(ValueError):
            sanitizer.sanitize_spec_text(
                "Name: bun\n%changelog\n%changelog\n"
            )

    @unittest.skipUnless(shutil.which("rpm"), "rpm is not installed")
    def test_rpm_query_does_not_execute_commit_subject(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            marker = root / "PWNED"
            spec = root / "injection.spec"
            spec.write_text(
                "Name: changelog-safety-test\n"
                "Version: 1\nRelease: 1\n"
                "Summary: RPM changelog injection regression test\n"
                "License: MIT\n"
                "%description\nRegression test\n"
                "%changelog\n"
                "* Fri Dec 18 2026 Packager - 1-1\n"
                "- fix: handle %(touch PWNED) in parser\n",
                encoding="utf-8",
            )
            spec.write_text(
                sanitizer.sanitize_spec_text(spec.read_text(encoding="utf-8")),
                encoding="utf-8",
            )
            result = subprocess.run(
                ["rpm", "-q", "--specfile", str(spec), "--qf", "%{NAME}\\n"],
                cwd=root,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("changelog-safety-test", result.stdout)
            self.assertFalse(marker.exists(), "RPM executed a commit-subject command")


if __name__ == "__main__":
    unittest.main()
