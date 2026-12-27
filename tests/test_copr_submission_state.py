#!/usr/bin/env python3
"""Regression tests for fail-closed COPR submission state."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "copr-submission-state.py"


class CoprSubmissionStateTests(unittest.TestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), *args],
            text=True, capture_output=True, check=False,
        )

    def test_failed_build_is_permanently_rejected_for_resubmission(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "submission.json"
            state.write_text(json.dumps({
                "version": "1.5.0",
                "rpm_release": "1",
                "status": "submitted",
                "copr_build_id": "12345",
            }), encoding="utf-8")
            result = self.run_cli(
                "mark-failed", "--version", "1.5.0", "--rpm-release", "1",
                "--build-id", "12345",
                "--states", json.dumps({"fedora-44-x86_64": "failed",
                                        "fedora-45-x86_64": "succeeded"}),
                "--input", str(state),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            saved = json.loads(state.read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "failed")
            self.assertEqual(saved["chroot_states"]["fedora-44-x86_64"], "failed")

            retry = self.run_cli(
                "read-submission", "--version", "1.5.0", "--rpm-release", "1",
                "--input", str(state),
            )
            self.assertNotEqual(retry.returncode, 0)
            self.assertIn("must never be resubmitted", retry.stderr)
            self.assertIn("incremented RPM release", retry.stderr)

    def test_active_submission_can_still_be_resumed(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "submission.json"
            state.write_text(json.dumps({
                "version": "1.5.0",
                "rpm_release": "2",
                "status": "submitted",
                "copr_build_id": "67890",
            }), encoding="utf-8")
            result = self.run_cli(
                "read-submission", "--version", "1.5.0", "--rpm-release", "2",
                "--input", str(state),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "67890")

    def test_preflight_claim_can_transition_to_submitting(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "submission.json"
            created = self.run_cli(
                "create-claim", "--version", "1.5.0", "--rpm-release", "3",
                "--run-id", "42", "--run-attempt", "1", "--output", str(state),
            )
            self.assertEqual(created.returncode, 0, created.stderr)
            self.assertEqual(json.loads(state.read_text())["status"], "preflight")
            transition = self.run_cli(
                "mark-submitting", "--version", "1.5.0", "--rpm-release", "3",
                "--input", str(state),
            )
            self.assertEqual(transition.returncode, 0, transition.stderr)
            self.assertEqual(json.loads(state.read_text())["status"], "submitting")

    def test_validate_claim_accepts_matching_preflight_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "submission.json"
            state.write_text(json.dumps({
                "version": "1.5.0", "rpm_release": "3", "status": "preflight",
            }), encoding="utf-8")
            result = self.run_cli(
                "validate-claim", "--version", "1.5.0", "--rpm-release", "3",
                "--input", str(state),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "preflight")

    def test_validate_claim_accepts_matching_submitted_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "submission.json"
            state.write_text(json.dumps({
                "version": "1.5.0", "rpm_release": "3",
                "status": "submitted", "copr_build_id": "67890",
            }), encoding="utf-8")
            result = self.run_cli(
                "validate-claim", "--version", "1.5.0", "--rpm-release", "3",
                "--input", str(state),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout.strip(), "submitted")

    def test_validate_claim_rejects_mismatched_identity_and_ambiguous_state(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "submission.json"
            state.write_text(json.dumps({
                "version": "1.5.0", "rpm_release": "3", "status": "submitting",
            }), encoding="utf-8")
            result = self.run_cli(
                "validate-claim", "--version", "1.5.0", "--rpm-release", "3",
                "--input", str(state),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("non-resumable status", result.stderr)
            result = self.run_cli(
                "validate-claim", "--version", "1.5.0", "--rpm-release", "4",
                "--input", str(state),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("does not match", result.stderr)

    def test_mark_submitting_rejects_submitted_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "submission.json"
            state.write_text(json.dumps({
                "version": "1.5.0", "rpm_release": "3",
                "status": "submitted", "copr_build_id": "67890",
            }), encoding="utf-8")
            result = self.run_cli(
                "mark-submitting", "--version", "1.5.0", "--rpm-release", "3",
                "--input", str(state),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Expected a preflight claim", result.stderr)

    def test_mark_failed_rejects_nonterminal_chroots(self):
        with tempfile.TemporaryDirectory() as directory:
            state = Path(directory) / "submission.json"
            state.write_text(json.dumps({
                "version": "1.5.0",
                "rpm_release": "1",
                "status": "submitted",
                "copr_build_id": "12345",
            }), encoding="utf-8")
            result = self.run_cli(
                "mark-failed", "--version", "1.5.0", "--rpm-release", "1",
                "--build-id", "12345",
                "--states", json.dumps({"fedora-44-x86_64": "running"}),
                "--input", str(state),
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("every chroot is terminal", result.stderr)


if __name__ == "__main__":
    unittest.main()
