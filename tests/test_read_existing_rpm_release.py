#!/usr/bin/env python3
"""Regression tests for release asset RPM-release resolution."""
import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "read-existing-rpm-release.py"
SPEC = importlib.util.spec_from_file_location("read_existing_rpm_release", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ExistingRpmReleaseTests(unittest.TestCase):
    def test_uses_highest_release_from_srpm_and_all_state_markers(self):
        assets = [
            "bun-1.5.0-1.fc44.src.rpm", "bun-1.5.0-2.fc44.src.rpm",
            "COPR-SUBMITTED-4.json", "COPR-SUCCESS-3.json",
            "COPR-FAILED-5.json", "bun-1.5.1-99.fc44.src.rpm",
        ]
        self.assertEqual(MODULE.highest_release("1.5.0", assets), "5")

    def test_ignores_malformed_or_unrelated_assets(self):
        assets = [
            "bun-1.5.0-0.fc44.src.rpm", "bun-1.5.0-2.fc45.src.rpm",
            "COPR-SUBMITTED-0.json", "COPR-SUCCESS-7.txt",
            "bun-1.5.1-9.fc44.src.rpm",
        ]
        self.assertEqual(MODULE.highest_release("1.5.0", assets), "")

    def test_returns_empty_when_no_prior_release_exists(self):
        self.assertEqual(MODULE.highest_release("1.5.0", ["BUILDINFO", "bun.spec"]), "")

    def test_rejects_noncanonical_version(self):
        with self.assertRaises(ValueError):
            MODULE.highest_release("v1.5.0", [])


if __name__ == "__main__":
    unittest.main()
