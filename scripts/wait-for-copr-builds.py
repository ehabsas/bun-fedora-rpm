#!/usr/bin/env python3
"""Wait for every COPR chroot and verify Bun RPMs are in public repo metadata."""

from __future__ import annotations

import argparse
import bz2
import gzip
import json
import lzma
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

API = "https://copr.fedorainfracloud.org/api_3"
REPO = "https://download.copr.fedorainfracloud.org/results"
TERMINAL = {"succeeded", "failed", "canceled", "cancelled", "skipped"}


def request_bytes(url: str, *, method: str = "GET", timeout: int = 20):
    request = urllib.request.Request(
        url,
        method=method,
        headers={
            "Accept": "*/*",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
            "User-Agent": "bun-fedora-rpm-ci",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.status, response.read() if method == "GET" else b""


def get_json(path: str):
    _, payload = request_bytes(f"{API}{path}")
    return json.loads(payload)


def get_chroot(build_id: int, chroot: str):
    query = urllib.parse.urlencode({"build_id": build_id, "chrootname": chroot})
    payload = get_json(f"/build-chroot?{query}")
    return payload.get("build_chroot", payload)


def chroot_status(state: dict) -> str:
    """Return COPR's chroot state; the API field is named 'state', not 'status'."""
    value = state.get("state") or state.get("status")
    return str(value or "").strip().lower()


def is_terminal(status: str) -> bool:
    return status in TERMINAL


def query_retry_exhausted(consecutive_errors: int, maximum: int) -> bool:
    return consecutive_errors >= maximum


def get_packages(build_id: int, chroot: str):
    query = urllib.parse.urlencode({"build_id": build_id, "chrootname": chroot})
    payload = get_json(f"/build-chroot/built-packages?{query}")
    return payload.get("packages", [])


def unpack_metadata(href: str, data: bytes):
    if href.endswith(".gz"):
        return gzip.decompress(data)
    if href.endswith(".bz2"):
        return bz2.decompress(data)
    if href.endswith(".xz"):
        return lzma.decompress(data)
    if href.endswith(".zst"):
        try:
            import zstandard
        except ImportError as exc:
            raise RuntimeError("COPR primary metadata uses zstd; install zstandard") from exc
        return zstandard.ZstdDecompressor().decompress(data)
    return data


def public_repo_has_rpm(owner: str, project: str, chroot: str, package_name: str, version: str, release: str, arch: str, build_id: int):
    base = f"{REPO}/{urllib.parse.quote(owner, safe='@')}/{urllib.parse.quote(project)}/{chroot}/"
    cache_buster = f"?build={build_id}&check={int(time.time())}"
    _, repomd_data = request_bytes(base + "repodata/repomd.xml" + cache_buster)
    root = ET.fromstring(repomd_data)
    ns = {"repo": "http://linux.duke.edu/metadata/repo"}
    primary_href = None
    for data in root.findall("repo:data", ns):
        if data.attrib.get("type") == "primary":
            location = data.find("repo:location", ns)
            if location is not None:
                primary_href = location.attrib.get("href")
                break
    if not primary_href:
        raise RuntimeError(f"No primary metadata location in COPR repomd.xml for {chroot}")

    _, primary_data = request_bytes(urllib.parse.urljoin(base, primary_href) + cache_buster)
    primary_xml = unpack_metadata(primary_href, primary_data)
    packages_root = ET.fromstring(primary_xml)
    rpm_ns = {"rpm": "http://linux.duke.edu/metadata/common"}
    for package in packages_root.findall("rpm:package", rpm_ns):
        name = package.findtext("rpm:name", namespaces=rpm_ns)
        arch_name = package.findtext("rpm:arch", namespaces=rpm_ns)
        version_node = package.find("rpm:version", rpm_ns)
        location_node = package.find("rpm:location", rpm_ns)
        if version_node is None or location_node is None:
            continue
        if (
            name == package_name
            and arch_name == arch
            and version_node.attrib.get("ver") == version
            and version_node.attrib.get("rel") == release
        ):
            rpm_url = urllib.parse.urljoin(base, location_node.attrib["href"])
            request_bytes(rpm_url, method="HEAD")
            return rpm_url
    return None


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--x86-build", type=int, required=True)
    parser.add_argument("--arm-build", type=int, required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--release", required=True)
    parser.add_argument("--copr-owner", required=True)
    parser.add_argument("--copr-project", required=True)
    parser.add_argument("--timeout", type=int, default=14400)
    parser.add_argument("--interval", type=int, default=30)
    parser.add_argument("--max-query-errors", type=int, default=8,
                        help="Fail after this many consecutive status-query errors per chroot")
    parser.add_argument("--publish-timeout", type=int, default=1200)
    args = parser.parse_args()

    targets = [
        (args.x86_build, "fedora-44-x86_64", "x86_64"),
        (args.x86_build, "fedora-45-x86_64", "x86_64"),
        (args.arm_build, "fedora-44-aarch64", "aarch64"),
        (args.arm_build, "fedora-45-aarch64", "aarch64"),
    ]
    deadline = time.monotonic() + args.timeout
    last_status = {}
    last_state = {}

    transient_errors = {}
    consecutive_errors = {}
    timed_out_message = None
    while True:
        all_terminal = True
        for build_id, chroot, _ in targets:
            try:
                state = get_chroot(build_id, chroot)
                last_state[chroot] = state
                status = chroot_status(state)
                if not status:
                    raise RuntimeError(
                        f"COPR returned no status for build {build_id}, chroot {chroot}: "
                        f"{json.dumps(state, sort_keys=True)}"
                    )
                transient_errors.pop(chroot, None)
                consecutive_errors[chroot] = 0
                if last_status.get(chroot) != status:
                    print(f"COPR build {build_id} / {chroot}: {status}", flush=True)
                    last_status[chroot] = status
                if not is_terminal(status):
                    all_terminal = False
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError, RuntimeError) as exc:
                all_terminal = False
                message = str(exc)
                consecutive_errors[chroot] = consecutive_errors.get(chroot, 0) + 1
                if transient_errors.get(chroot) != message:
                    print(
                        f"Temporary COPR status-query failure for {chroot}; will retry: {message}",
                        file=sys.stderr,
                        flush=True,
                    )
                    transient_errors[chroot] = message
                if query_retry_exhausted(consecutive_errors[chroot], args.max_query_errors):
                    timed_out_message = (
                        f"Aborting COPR monitoring: {chroot} had "
                        f"{consecutive_errors[chroot]} consecutive status-query errors; "
                        f"last error: {message}"
                    )
                    break

        snapshot = ", ".join(
            f"{chroot}={last_status.get(chroot, 'unknown')}"
            if chroot not in transient_errors else
            f"{chroot}=API-error({consecutive_errors.get(chroot, 0)}/{args.max_query_errors})"
            for _, chroot, _ in targets
        )
        elapsed = int(time.monotonic() - (deadline - args.timeout))
        print(
            f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}] "
            f"COPR monitor heartbeat ({elapsed}s elapsed): {snapshot}",
            flush=True,
        )

        if timed_out_message:
            break
        if all_terminal:
            break
        if time.monotonic() >= deadline:
            pending = [
                f"{chroot}={last_status.get(chroot, 'unknown')}"
                for _, chroot, _ in targets
                if not is_terminal(last_status.get(chroot, ""))
            ]
            timed_out_message = (
                f"Timed out after {args.timeout}s waiting for COPR: {', '.join(pending)}"
            )
            break
        time.sleep(args.interval)

    failures = []
    diagnostic_sections = []
    for build_id, chroot, _ in targets:
        if last_status.get(chroot) != "succeeded":
            status = last_status.get(chroot, "unknown")
            state = last_state.get(chroot, {})
            result_url = state.get("result_url")
            live_log_url = (
                urllib.parse.urljoin(result_url.rstrip("/") + "/", "builder-live.log.gz")
                if result_url else None
            )
            log_urls = [
                ("Build log", state.get("url_build_log")),
                ("Backend log", state.get("url_backend_log")),
                ("Builder live log", live_log_url),
            ]
            section = [f"### {chroot}: {status}"]
            section.append(f"COPR build: https://copr.fedorainfracloud.org/coprs/build/{build_id}")
            if result_url:
                section.append(f"Result directory: {result_url}")
            for label, url in log_urls:
                if not url:
                    continue
                section.append(f"{label}: {url}")
                try:
                    _, raw = request_bytes(url)
                    if raw.startswith(b"\x1f\x8b"):
                        raw = gzip.decompress(raw)
                    elif raw.startswith(b"BZh"):
                        raw = bz2.decompress(raw)
                    elif raw.startswith(b"\xfd7zXZ"):
                        raw = lzma.decompress(raw)
                    log_text = raw.decode("utf-8", errors="replace")
                    lines = log_text.splitlines()
                    needles = ("error:", "error[", "failed", "failure", "aborting", "rpm build errors", "bad exit status", "traceback", "fatal:", "undefined reference", "no such file", "not found", "killed", "out of memory", "segmentation fault", "command failed", "err:")
                    hits = [i for i, line in enumerate(lines) if any(n in line.lower() for n in needles)]
                    selected = set()
                    for index in hits:
                        selected.update(range(max(0, index - 2), min(len(lines), index + 3)))
                    excerpts = [f"{i + 1}: {lines[i]}" for i in sorted(selected)]
                    if excerpts:
                        section.append(f"Detected failure context from {label}:")
                        section.append("<pre>" + "\n".join(excerpts[:100]) + "</pre>")
                    else:
                        section.append(f"No standard error marker found in downloaded {label}; inspect the linked full log.")
                except (urllib.error.URLError, TimeoutError, OSError, EOFError, lzma.LZMAError) as exc:
                    section.append(f"Could not download {label}: {exc}")
            diagnostic_sections.append("\n".join(section))
            urls = ", ".join(url for _, url in log_urls if url) or "no log URL returned"
            failures.append(f"{chroot}={status} (logs: {urls})")
    if timed_out_message:
        failures.append(timed_out_message)
    if failures:
        report = "## COPR build failure diagnosis\n\n" + "\n\n".join(diagnostic_sections) + "\n"
        summary_path = __import__("os").environ.get("GITHUB_STEP_SUMMARY")
        if summary_path:
            with open(summary_path, "a", encoding="utf-8") as summary:
                summary.write(report)
        print(report, file=sys.stderr, flush=True)
        raise RuntimeError("COPR chroot build failure(s): " + "; ".join(failures))

    publish_deadline = time.monotonic() + args.publish_timeout
    verified = set()
    last_errors = {}
    while len(verified) < len(targets):
        for build_id, chroot, arch in targets:
            if chroot in verified:
                continue
            try:
                packages = get_packages(build_id, chroot)
                for package_name in ("bun", "bun-relinking"):
                    built = [
                        item for item in packages
                        if item.get("name") == package_name
                        and item.get("version") == args.version
                        and str(item.get("release", "")).split(".", 1)[0] == args.release
                        and item.get("arch") == arch
                    ]
                    if not built:
                        raise RuntimeError(
                            f"COPR build succeeded but API has no {package_name} "
                            f"{args.version}-{args.release}/{arch} package"
                        )
                    fedora_version = chroot.split("-", 1)[1].split("_", 1)[0]
                    full_rpm_release = f"{args.release}.fc{fedora_version}"
                    rpm_url = public_repo_has_rpm(
                        args.copr_owner, args.copr_project, chroot, package_name,
                        args.version, full_rpm_release, arch, build_id
                    )
                    if not rpm_url:
                        raise RuntimeError(
                            f"{package_name} {args.version}-{args.release}/{arch} "
                            "is not yet present in public repository metadata"
                        )
                    print(f"Published RPM verified: {chroot} {package_name} -> {rpm_url}", flush=True)
                verified.add(chroot)
            except (RuntimeError, urllib.error.URLError, TimeoutError, json.JSONDecodeError, ET.ParseError, OSError) as exc:
                last_errors[chroot] = str(exc)
                print(f"Waiting for COPR publication on {chroot}: {exc}", flush=True)

        if len(verified) == len(targets):
            break
        print(
            f"[{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}] "
            f"Repository publication verification: {len(verified)}/{len(targets)} chroots verified; "
            f"pending={', '.join(ch for _, ch, _ in targets if ch not in verified)}",
            flush=True,
        )
        if time.monotonic() >= publish_deadline:
            pending = "; ".join(
                f"{chroot}: {last_errors.get(chroot, 'not verified')}"
                for _, chroot, _ in targets if chroot not in verified
            )
            raise RuntimeError(
                f"COPR builds succeeded but public repository publication was not verified "
                f"within {args.publish_timeout}s: {pending}"
            )
        time.sleep(args.interval)

    print("All four COPR chroots succeeded; bun and bun-relinking RPMs for the exact release are present in public metadata and downloadable.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (RuntimeError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        print(f"COPR verification failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
