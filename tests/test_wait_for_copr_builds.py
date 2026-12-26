#!/usr/bin/env python3
"""Regression tests for COPR chroot state handling."""

from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "wait-for-copr-builds.py"
SPEC = importlib.util.spec_from_file_location("wait_for_copr_builds", SCRIPT)
monitor = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(monitor)


class CoprStateTests(unittest.TestCase):
    def test_waiting_state_is_read_from_copr_state_field(self):
        status = monitor.chroot_status({"name": "fedora-44-x86_64", "state": "waiting"})
        self.assertEqual(status, "waiting")
        self.assertFalse(monitor.is_terminal(status))

    def test_running_and_pending_states_are_non_terminal(self):
        for value in ("pending", "starting", "running", "waiting"):
            with self.subTest(value=value):
                self.assertFalse(monitor.is_terminal(value))

    def test_succeeded_state_is_terminal(self):
        self.assertTrue(monitor.is_terminal(monitor.chroot_status({"state": "succeeded"})))

    def test_failed_and_canceled_states_are_terminal(self):
        for value in ("failed", "canceled", "cancelled", "skipped"):
            with self.subTest(value=value):
                self.assertTrue(monitor.is_terminal(value))

    def test_status_field_remains_supported_as_fallback(self):
        self.assertEqual(monitor.chroot_status({"status": "SUCCEEDED"}), "succeeded")

    def test_query_retry_limit_is_enforced_per_chroot(self):
        self.assertFalse(monitor.query_retry_exhausted(7, 8))
        self.assertTrue(monitor.query_retry_exhausted(8, 8))
        self.assertTrue(monitor.query_retry_exhausted(9, 8))

    def test_missing_state_is_empty_and_not_misreported_as_success(self):
        self.assertEqual(monitor.chroot_status({"name": "fedora-44-x86_64"}), "")


if __name__ == "__main__":
    unittest.main()
