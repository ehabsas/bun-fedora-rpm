#!/usr/bin/env python3
"""Regression tests for the Bun RPM changelog generator."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "scripts" / "generate-rpm-changelog.py"


class ChangelogGeneratorTests(unittest.TestCase):
    def run_generator(self, root: Path, version: str) -> str:
        spec = root / "bun.spec"
        notes = root / "packaging" / "changelogs"
        output = root / "out" / "bun.spec"
        result = subprocess.run(
            [
                sys.executable,
                str(GENERATOR),
                "--version",
                version,
                "--release-date",
                "2026-12-21",
                "--spec",
                str(spec),
                "--changelog-dir",
                str(notes),
                "--output",
                str(output),
            ],
            check=True,
            text=True,
            capture_output=True,
        )
        return output.read_text(encoding="utf-8")

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "packaging" / "changelogs").mkdir(parents=True)
        (self.root / "bun.spec").write_text(
            "Name: bun\nVersion: %{bun_version}\nRelease: %autorelease\n"
            "%description\nBun\n%changelog\n%autochangelog\n",
            encoding="utf-8",
        )
        (self.root / "packaging" / "changelogs" / "1.5.0.txt").write_text(
            "Upstream-Release-Date: 2026-12-18\n\n"
            "Bun 1.5 upstream note\n- Preserved upstream bullet\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_versions_are_newest_first_and_notes_are_preserved(self) -> None:
        (self.root / "packaging" / "changelogs" / "1.6.0.txt").write_text(
            "Upstream-Release-Date: 2026-12-20\n\n"
            "Bun 1.6 upstream note\n- New feature\n",
            encoding="utf-8",
        )
        generated = self.run_generator(self.root, "1.6.0")
        self.assertIn("Version:        1.6.0", generated)
        self.assertIn("Release:        1%{?dist}", generated)
        self.assertNotIn("%autorelease", generated)
        self.assertNotIn("%autochangelog", generated)
        self.assertLess(generated.index("- 1.6.0-1"), generated.index("- 1.5.0-1"))
        self.assertIn("  - New feature", generated)
        self.assertIn("  - Preserved upstream bullet", generated)
        self.assertIn("Ehab El-Gedawy <ehabsas@gmail.com>", generated)

    def test_missing_notes_are_explicit(self) -> None:
        generated = self.run_generator(self.root, "1.7.0")
        self.assertIn("1.7.0-1", generated)
        self.assertIn("summary is not available locally", generated)
        self.assertIn("bun-v1.7.0", generated)

    def test_invalid_version_is_rejected(self) -> None:
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_generator(self.root, "latest")


if __name__ == "__main__":
    unittest.main()
