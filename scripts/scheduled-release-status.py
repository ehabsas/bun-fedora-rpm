#!/usr/bin/env python3
"""Evaluate the most recent scheduled release workflow run."""
import argparse
import json
import sys
from datetime import datetime, timezone

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-age-hours", type=float, default=36)
    args = parser.parse_args()
    try:
        payload = json.load(sys.stdin)
        runs = sorted((run for run in payload.get("workflow_runs", []) if run.get("created_at")), key=lambda run: run["created_at"])
        now = datetime.now(timezone.utc)
        if not runs:
            result = {"healthy": False, "reason": "No scheduled release run was found.", "run_id": None, "html_url": None}
        else:
            run = runs[-1]
            created = datetime.fromisoformat(run["created_at"].replace("Z", "+00:00"))
            age_hours = (now - created).total_seconds() / 3600
            status, conclusion = run.get("status", "unknown"), run.get("conclusion")
            common = {"run_id": run.get("id"), "html_url": run.get("html_url"), "age_hours": round(age_hours, 2), "status": status, "conclusion": conclusion}
            if age_hours >= args.max_age_hours:
                result = {**common, "healthy": False, "reason": f"Latest scheduled run is {age_hours:.1f} hours old (limit: {args.max_age_hours:g})."}
            elif status != "completed":
                result = {**common, "healthy": True, "reason": f"Latest scheduled run is still {status}; waiting for completion."}
            elif conclusion == "success":
                result = {**common, "healthy": True, "reason": "Latest scheduled release run completed successfully."}
            else:
                result = {**common, "healthy": False, "reason": f"Latest scheduled run completed with conclusion '{conclusion or 'unknown'}'."}
        print(json.dumps(result, sort_keys=True))
        return 0 if result["healthy"] else 1
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(f"Invalid workflow-runs response: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
