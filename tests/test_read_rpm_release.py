#!/usr/bin/env python3
"""Tests for extracting the RPM Release from a SPEC changelog."""
import tempfile
import unittest
from pathlib import Path
from importlib.util import module_from_spec, spec_from_file_location
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "read-rpm-release.py"
SPEC = spec_from_file_location("read_rpm_release", SCRIPT)
MODULE = module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
class ReadRpmReleaseTests(unittest.TestCase):
    def read(self, content, version, default="1"):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bun.spec"
            path.write_text(content, encoding="utf-8")
            return MODULE.read_release(path, version, default)
    def test_reads_release_from_first_changelog_entry(self):
        self.assertEqual(self.read("%changelog\n* Fri Dec 18 2026 Packager - 1.5.0-2\n- Update\n", "1.5.0"), "2")
    def test_uses_default_when_requested_version_differs(self):
        self.assertEqual(self.read("%changelog\n* Fri Dec 18 2026 Packager - 1.5.0-2\n", "1.5.1"), "1")
    def test_does_not_skip_first_entry(self):
        content = "%changelog\n* Fri Dec 18 2026 Packager - 1.5.0-2\n- Update\n* Thu Dec 17 2026 Packager - 1.5.0-1\n"
        self.assertEqual(self.read(content, "1.5.0"), "2")
if __name__ == "__main__":
    unittest.main()
