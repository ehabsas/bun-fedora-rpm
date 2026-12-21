#!/usr/bin/env python3
"""Wait for every COPR chroot and verify its Bun RPM result is downloadable."""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


API = "https://copr.fedorainfracloud.org/api_3"
TERMINAL = {"succeeded", "failed", "canceled", "cancelled", "skipped"}
SUCCESS = "succeeded"


def get_json(path: str):
    request = urllib.request.Request(
        f"{API}{path}",
        headers={"Accept": "application/json", "User-Agent": "bun-fedora-rpm-ci"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise RuntimeError(f"COPR API request failed for {path}: {exc}") from exc


def get_chroot(build_id: int, chroot: str):
    query = urllib.parse.urlencode({"build_id": build_id, "chrootname": chroot})
    payload = get_json(f"/build-chroot?{query}")
    return payload.get("build_chroot", payload)


def get_packages(build_id: int, chroot: str):
    query = urllib.parse.urlencode({"build_id": build_id, "chrootname": chroot})
    payload = get_json(f"/build-chroot/built-packages?{query}")
    return payload.get("packages", [])


def verify_result_url(url: str):
    request = urllib.request.Request(
        url,
        method="HEAD",
        headers={"User-Agent": "bun-fedora-rpm-ci"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return 200 <= response.status < 300
    except urllib.error.HTTPError as exc:
        if exc.code in {405, 501}:
            # Some result servers do not implement HEAD; verify with a tiny GET.
            request = urllib.request.Request(
                url, headers={"Range": "bytes=0-0", "User-Agent": "bun-fedora-rpm-ci"}
            )
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    return 200 <= response.status < 300
            except Exception:
                return False
        return False
    except (urllib.error.URLError, TimeoutError):
        return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--x86-build", type=int, required=True)
    parser.add_argument("--arm-build", type=int, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--timeout", type=int, default=14400)
    parser.add_argument("--interval", type=int, default=30)
    args = parser.parse_args()

    targets = [
        (args.x86_build, "fedora-44-x86_64", "x86_64"),
        (args.x86_build, "fedora-45-x86_64", "x86_64"),
        (args.arm_build, "fedora-44-aarch64", "aarch64"),
        (args.arm_build, "fedora-45-aarch64", "aarch64"),
    ]
    deadline = time.monotonic() + args.timeout
    last_status = {}

    while True:
        all_terminal = True
        for build_id, chroot, arch in targets:
            state = get_chroot(build_id, chroot)
            status = str(state.get("status", "")).lower()
            if not status:
                raise RuntimeError(
                    f"COPR returned no status for build {build_id}, chroot {chroot}: "
                    f"{json.dumps(state, sort_keys=True)}"
                )
            if last_status.get(chroot) != status:
                print(f"COPR build {build_id} / {chroot}: {status}", flush=True)
                last_status[chroot] = status
            if status not in TERMINAL:
                all_terminal = False

        if all_terminal:
            break
        if time.monotonic() >= deadline:
            pending = [
                f"{chroot}={last_status.get(chroot, 'unknown')}"
                for _, chroot, _ in targets
                if last_status.get(chroot) not in TERMINAL
            ]
            raise RuntimeError(
                f"Timed out after {args.timeout}s waiting for COPR: {', '.join(pending)}"
            )
        time.sleep(args.interval)

    failures = [
        f"{chroot}={last_status[chroot]}"
        for _, chroot, _ in targets
        if last_status[chroot] != SUCCESS
    ]
    if failures:
        raise RuntimeError("COPR chroot build failure(s): " + ", ".join(failures))

    for build_id, chroot, arch in targets:
        state = get_chroot(build_id, chroot)
        packages = get_packages(build_id, chroot)
        bun_packages = [
            item for item in packages
            if item.get("name") == "bun"
            and item.get("version") == args.version
            and item.get("arch") == arch
        ]
        if not bun_packages:
            raise RuntimeError(
                f"COPR reports success but no Bun {args.version} {arch} RPM "
                f"was recorded for {chroot}: {json.dumps(packages, sort_keys=True)}"
            )

        result_url = state.get("result_url")
        if not result_url:
            raise RuntimeError(f"COPR did not provide result_url for {chroot}")
        for package in bun_packages:
            filename = (
                f"{package['name']}-{package['version']}-{package['release']}."
                f"{package['arch']}.rpm"
            )
            url = urllib.parse.urljoin(result_url.rstrip("/") + "/", filename)
            if not verify_result_url(url):
                raise RuntimeError(f"COPR built RPM is not downloadable: {url}")
            print(f"Verified COPR RPM: {chroot} -> {url}", flush=True)

    print("All four COPR chroots succeeded and their Bun RPMs are downloadable.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RuntimeError as exc:
        print(f"COPR verification failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
