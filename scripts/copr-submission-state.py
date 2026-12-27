#!/usr/bin/env python3
"""Create and validate durable, fail-closed COPR submission state."""
from __future__ import annotations
import argparse, json, re, sys
from datetime import datetime, timezone
from pathlib import Path

VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(?:[.-][0-9A-Za-z.-]+)?$")
BUILD_ID_RE = re.compile(r"^[0-9]+$")

def validate_identity(version: str, rpm_release: str) -> None:
    if not VERSION_RE.fullmatch(version):
        raise ValueError(f"Version must be canonical without a leading 'v': {version!r}")
    if not re.fullmatch(r"[1-9][0-9]*", rpm_release):
        raise ValueError(f"RPM release must be a positive canonical integer: {rpm_release!r}")

def load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read valid state JSON from {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"State file must contain a JSON object: {path}")
    return data

def validate_submission(data: dict, version: str, rpm_release: str) -> str:
    if data.get("version") != version or str(data.get("rpm_release")) != rpm_release:
        raise ValueError("Submission state does not match the requested version and RPM release")
    build_id = data.get("copr_build_id")
    if not isinstance(build_id, (str, int)) or not BUILD_ID_RE.fullmatch(str(build_id)):
        raise ValueError(
            "An unresolved COPR submission claim exists "
            f"(status={data.get('status', 'legacy/unknown')!r}, run_id={data.get('run_id', 'unknown')}); "
            "refusing to submit again. Inspect COPR for this SRPM, then resolve the claim manually."
        )
    if data.get("status") == "failed":
        raise ValueError(
            f"COPR build {build_id} for {version}-{rpm_release} previously reached terminal failure; "
            "this SRPM must never be resubmitted. Build a new SRPM with an incremented RPM release."
        )
    if data.get("status") not in (None, "submitted"):
        raise ValueError(f"Unexpected submission state {data.get('status')!r} for a recorded build ID")
    return str(build_id)

def validate_claim(data: dict, version: str, rpm_release: str) -> str:
    """Validate a durable claim recovered after a release-asset upload race."""
    validate_identity(version, rpm_release)
    if data.get("version") != version or str(data.get("rpm_release")) != rpm_release:
        raise ValueError("COPR claim does not match the requested version and RPM release")
    status = data.get("status")
    if status == "preflight":
        return status
    if status == "submitted":
        validate_submission(data, version, rpm_release)
        return status
    raise ValueError(
        f"Existing COPR claim has non-resumable status {status!r}; "
        "refusing to submit or reuse this SRPM."
    )


def validate_success(data: dict, version: str, rpm_release: str) -> str:
    build_id = validate_submission({**data, "status": "submitted"}, version, rpm_release)
    if not data.get("verified_at"):
        raise ValueError("COPR success marker is missing verified_at")
    return build_id

def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)

def create_claim(args: argparse.Namespace) -> None:
    validate_identity(args.version, args.rpm_release)
    write_json(args.output, {
        "version": args.version, "rpm_release": args.rpm_release,
        "status": "preflight", "run_id": args.run_id, "run_attempt": args.run_attempt,
        "claimed_at": datetime.now(timezone.utc).isoformat(),
    })


def mark_submitting(args: argparse.Namespace) -> None:
    validate_identity(args.version, args.rpm_release)
    data = load_json(args.input)
    if data.get("version") != args.version or str(data.get("rpm_release")) != args.rpm_release:
        raise ValueError("Refusing to update a preflight claim for a different version or RPM release")
    if data.get("status") != "preflight":
        raise ValueError(f"Expected a preflight claim, found {data.get('status')!r}")
    data.update(status="submitting", submitting_at=datetime.now(timezone.utc).isoformat())
    write_json(args.input, data)

def mark_submitted(args: argparse.Namespace) -> None:
    validate_identity(args.version, args.rpm_release)
    if not BUILD_ID_RE.fullmatch(args.build_id):
        raise ValueError(f"Invalid COPR build ID: {args.build_id!r}")
    data = load_json(args.input)
    if data.get("version") != args.version or str(data.get("rpm_release")) != args.rpm_release:
        raise ValueError("Refusing to update a claim for a different version or RPM release")
    if data.get("status") != "submitting":
        raise ValueError(f"Expected a submitting claim, found {data.get('status')!r}")
    data.update(status="submitted", copr_build_id=args.build_id,
                submitted_at=datetime.now(timezone.utc).isoformat())
    write_json(args.input, data)

def mark_failed(args: argparse.Namespace) -> None:
    validate_identity(args.version, args.rpm_release)
    data = load_json(args.input)
    if data.get("version") != args.version or str(data.get("rpm_release")) != args.rpm_release:
        raise ValueError("Refusing to mark a claim for a different version or RPM release")
    if data.get("status") != "submitted" or str(data.get("copr_build_id")) != args.build_id:
        raise ValueError("Refusing to mark a different or non-submitted COPR build as failed")
    try:
        states = json.loads(args.states)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid COPR chroot states JSON: {exc}") from exc
    if not isinstance(states, dict) or not states:
        raise ValueError("COPR failure requires a non-empty chroot state map")
    terminal = {"succeeded", "failed", "canceled", "cancelled", "skipped"}
    if not all(str(value).lower() in terminal for value in states.values()):
        raise ValueError("Cannot mark COPR build failed until every chroot is terminal")
    if all(str(value).lower() == "succeeded" for value in states.values()):
        raise ValueError("Cannot mark a fully successful COPR build as failed")
    data.update(status="failed", chroot_states=states,
                failed_at=datetime.now(timezone.utc).isoformat())
    write_json(args.input, data)

def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("validate-input")
    p.add_argument("--version", required=True); p.add_argument("--rpm-release", required=True)
    p = sub.add_parser("create-claim")
    p.add_argument("--version", required=True); p.add_argument("--rpm-release", required=True)
    p.add_argument("--run-id", required=True); p.add_argument("--run-attempt", required=True)
    p.add_argument("--output", type=Path, required=True)
    p = sub.add_parser("mark-submitting")
    p.add_argument("--version", required=True); p.add_argument("--rpm-release", required=True)
    p.add_argument("--input", type=Path, required=True)
    p = sub.add_parser("mark-submitted")
    p.add_argument("--version", required=True); p.add_argument("--rpm-release", required=True)
    p.add_argument("--build-id", required=True); p.add_argument("--input", type=Path, required=True)
    p = sub.add_parser("mark-failed")
    p.add_argument("--version", required=True); p.add_argument("--rpm-release", required=True)
    p.add_argument("--build-id", required=True); p.add_argument("--states", required=True)
    p.add_argument("--input", type=Path, required=True)
    p = sub.add_parser("read-submission")
    p.add_argument("--version", required=True); p.add_argument("--rpm-release", required=True)
    p.add_argument("--input", type=Path, required=True)
    p = sub.add_parser("validate-claim")
    p.add_argument("--version", required=True); p.add_argument("--rpm-release", required=True)
    p.add_argument("--input", type=Path, required=True)
    p = sub.add_parser("validate-success")
    p.add_argument("--version", required=True); p.add_argument("--rpm-release", required=True)
    p.add_argument("--input", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "validate-input":
            validate_identity(args.version, args.rpm_release)
        elif args.command == "create-claim":
            create_claim(args)
        elif args.command == "mark-submitting":
            mark_submitting(args)
        elif args.command == "mark-submitted":
            mark_submitted(args)
        elif args.command == "mark-failed":
            mark_failed(args)
        elif args.command == "read-submission":
            validate_identity(args.version, args.rpm_release)
            print(validate_submission(load_json(args.input), args.version, args.rpm_release))
        elif args.command == "validate-claim":
            print(validate_claim(load_json(args.input), args.version, args.rpm_release))
        elif args.command == "validate-success":
            validate_identity(args.version, args.rpm_release)
            print(validate_success(load_json(args.input), args.version, args.rpm_release))
    except (OSError, ValueError) as exc:
        print(f"COPR submission state error: {exc}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
