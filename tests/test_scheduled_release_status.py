import json
import subprocess
import sys
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "scheduled-release-status.py"

def evaluate(run, now="2026-12-30T12:00:00Z"):
    payload = {"workflow_runs": [] if run is None else [run]}
    source = SCRIPT.read_text(encoding="utf-8").replace(
        "datetime.now(timezone.utc)", f"datetime.fromisoformat('{now.replace('Z', '+00:00')}')"
    )
    temp = SCRIPT.with_name("_scheduled_release_status_test.py")
    try:
        temp.write_text(source, encoding="utf-8")
        return subprocess.run([sys.executable, str(temp), "--max-age-hours", "36"],
                              input=json.dumps(payload), text=True, capture_output=True, check=False)
    finally:
        temp.unlink(missing_ok=True)

class ScheduledReleaseStatusTests(unittest.TestCase):
    def record(self, status, conclusion, created="2026-12-30T10:00:00Z"):
        return {"id": 123, "html_url": "https://github.com/example/run/123",
                "created_at": created, "status": status, "conclusion": conclusion}
    def test_recent_success_is_healthy(self):
        result = evaluate(self.record("completed", "success"))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["healthy"])
    def test_recent_failure_is_unhealthy(self):
        result = evaluate(self.record("completed", "failure"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("failure", json.loads(result.stdout)["reason"])
    def test_recent_in_progress_run_is_not_a_false_alarm(self):
        self.assertEqual(evaluate(self.record("in_progress", None)).returncode, 0)
    def test_old_success_is_stale(self):
        result = evaluate(self.record("completed", "success", "2026-12-28T00:00:00Z"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("old", json.loads(result.stdout)["reason"])
    def test_missing_run_is_unhealthy(self):
        self.assertEqual(evaluate(None).returncode, 1)

if __name__ == "__main__":
    unittest.main()
