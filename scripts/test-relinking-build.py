#!/usr/bin/env python3
"""Exercise a real JavaScriptCore object rebuild and relink from Bun's graph."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path


def run(command: list[str], *, cwd: Path) -> None:
    subprocess.run(command, cwd=cwd, check=True)


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    build = root / "build" / "release-local"
    manifest_path = build / "relinking-manifest.json"
    commands_path = build / "compile_commands.json"
    response_path = build / "bun-profile.rsp"
    lazy_response_path = build / "bun-profile.lazy.rsp"

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    original_root = Path(manifest["sourceRoot"])
    original_build = Path(manifest["buildDir"])
    compile_commands = json.loads(commands_path.read_text(encoding="utf-8"))
    response_text = response_path.read_text(encoding="utf-8")
    if lazy_response_path.exists():
        response_text += lazy_response_path.read_text(encoding="utf-8")

    selected = None
    for entry in compile_commands:
        source_path = Path(entry["file"])
        try:
            relative_source = source_path.relative_to(original_root)
        except ValueError:
            continue
        if not str(relative_source).startswith("vendor/WebKit/Source/JavaScriptCore/"):
            continue
        if source_path.suffix != ".cpp" or not entry.get("output"):
            continue
        output_path = Path(entry["output"])
        if output_path.is_absolute():
            try:
                relative_output = output_path.relative_to(original_build)
            except ValueError:
                continue
        else:
            relative_output = output_path
        if relative_output.as_posix() not in response_text:
            continue
        selected = (relative_source, relative_output, entry["arguments"])
        break

    if selected is None:
        raise RuntimeError("No JavaScriptCore C++ object referenced by Bun's final link response files")

    relative_source, relative_output, original_arguments = selected
    source = root / relative_source
    object_file = build / relative_output
    if not source.is_file() or not object_file.is_file():
        raise RuntimeError(f"Missing selected source/object pair: {source} / {object_file}")

    arguments = [
        argument.replace(str(original_build), str(build)).replace(str(original_root), str(root))
        for argument in original_arguments
    ]
    relink_script = build / "relink-command.sh"
    executable = build / "bun"

    def compile_object() -> None:
        run(arguments, cwd=build)
        if not object_file.is_file():
            raise RuntimeError(f"Compiler did not recreate {object_file}")

    def relink_and_smoke() -> None:
        run([str(relink_script)], cwd=root)
        run([str(executable), "--version"], cwd=root)
        run([str(executable), "-e", "if (1 + 1 !== 2) process.exit(1)"], cwd=root)

    original = source.read_bytes()
    original_object_hash = hashlib.sha256(object_file.read_bytes()).hexdigest()
    marker = (
        b"\nextern \"C\" __attribute__((used)) "
        b"int bun_fedora_lgpl_relink_validation_marker() { return 0x4a53434c; }\n"
    )
    try:
        source.write_bytes(original + marker)
        compile_object()
        modified_object_hash = hashlib.sha256(object_file.read_bytes()).hexdigest()
        if modified_object_hash == original_object_hash:
            raise RuntimeError("Modified JavaScriptCore source did not change its object file")
        relink_and_smoke()
        print(f"Modified and relinked JavaScriptCore object: {relative_source} -> {relative_output}")
    finally:
        source.write_bytes(original)
        compile_object()
        restored_object_hash = hashlib.sha256(object_file.read_bytes()).hexdigest()
        if restored_object_hash != original_object_hash:
            raise RuntimeError("Restoring JavaScriptCore source did not restore the original object")
        relink_and_smoke()

    print("JavaScriptCore object rebuild, Bun relink, and runtime smoke tests passed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"Relinking validation failed: {error}", file=sys.stderr)
        raise
