#!/usr/bin/env python3
"""Regression tests for COPR chroot state handling."""

from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "wait-for-copr-builds.py"
STATE_SCRIPT = ROOT / "scripts" / "copr-submission-state.py"
STATE_SPEC = importlib.util.spec_from_file_location("copr_submission_state", STATE_SCRIPT)
submission_state = importlib.util.module_from_spec(STATE_SPEC)
assert STATE_SPEC.loader is not None
STATE_SPEC.loader.exec_module(submission_state)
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


class CoprSubmissionStateTests(unittest.TestCase):
    def test_canonical_version_and_release(self):
        submission_state.validate_identity("1.5.0", "1")
        for version in ("v1.5.0", "1.5", "latest", "../1.5.0"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                submission_state.validate_identity(version, "1")
        for release in ("0", "01", "-1", "1.0"):
            with self.subTest(release=release), self.assertRaises(ValueError):
                submission_state.validate_identity("1.5.0", release)

    def test_unresolved_claim_fails_closed(self):
        claim = {"version": "1.5.0", "rpm_release": "1", "status": "submitting", "run_id": "123"}
        with self.assertRaisesRegex(ValueError, "refusing to submit again"):
            submission_state.validate_submission(claim, "1.5.0", "1")

    def test_submitted_claim_and_legacy_state_resume(self):
        states = (
            {"version": "1.5.0", "rpm_release": "1", "status": "submitted", "copr_build_id": "98765"},
            {"version": "1.5.0", "rpm_release": "1", "copr_build_id": "98765"},
        )
        for state in states:
            with self.subTest(state=state):
                self.assertEqual(submission_state.validate_submission(state, "1.5.0", "1"), "98765")

    def test_mismatched_release_is_rejected(self):
        state = {"version": "1.5.0", "rpm_release": "2", "copr_build_id": "98765"}
        with self.assertRaisesRegex(ValueError, "does not match"):
            submission_state.validate_submission(state, "1.5.0", "1")

    def test_success_marker_must_be_verified(self):
        marker = {"version": "1.5.0", "rpm_release": "1", "copr_build_id": "98765"}
        with self.assertRaisesRegex(ValueError, "verified_at"):
            submission_state.validate_success(marker, "1.5.0", "1")
        marker["verified_at"] = "2026-12-27T00:00:00Z"
        self.assertEqual(submission_state.validate_success(marker, "1.5.0", "1"), "98765")

    def test_mark_submitted_updates_matching_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "claim.json"
            path.write_text(json.dumps({"version": "1.5.0", "rpm_release": "1", "status": "submitting"}), encoding="utf-8")
            args = type("Args", (), {"version": "1.5.0", "rpm_release": "1", "build_id": "98765", "input": path})()
            submission_state.mark_submitted(args)
            saved = submission_state.load_json(path)
            self.assertEqual(saved["status"], "submitted")
            self.assertEqual(saved["copr_build_id"], "98765")
            self.assertTrue(saved["submitted_at"])

    def test_mark_submitted_rejects_wrong_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "claim.json"
            path.write_text(json.dumps({"version": "1.5.0", "rpm_release": "2", "status": "submitting"}), encoding="utf-8")
            args = type("Args", (), {"version": "1.5.0", "rpm_release": "1", "build_id": "98765", "input": path})()
            with self.assertRaisesRegex(ValueError, "different version"):
                submission_state.mark_submitted(args)


if __name__ == "__main__":
    unittest.main()
