#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
BUILD_DIR="${ROOT}/build/release-local"
OUTPUT="${1:?Usage: build-relinking-bundle.sh OUTPUT.tar.zst}"

if [[ ! -x "${BUILD_DIR}/bun" || ! -x "${BUILD_DIR}/bun-profile" ]]; then
  echo "Missing release-local Bun binaries; build Bun from source first." >&2
  exit 1
fi
if [[ ! -d "${ROOT}/vendor/WebKit" || ! -d "${BUILD_DIR}/obj" || ! -d "${BUILD_DIR}/rust-target" ]]; then
  echo "Missing WebKit source or relinkable build objects." >&2
  exit 1
fi

WEBKIT_PIN="$(sed -nE 's/^[[:space:]]*export const WEBKIT_VERSION = "([^"]+)";.*/\1/p' "${ROOT}/scripts/build/deps/webkit.ts")"
if [[ -z "${WEBKIT_PIN}" ]]; then
  echo "Could not read Bun's pinned WebKit revision." >&2
  exit 1
fi
WEBKIT_HEAD="$(git -C "${ROOT}/vendor/WebKit" rev-parse HEAD)"
WEBKIT_EXPECTED="$(git -C "${ROOT}/vendor/WebKit" rev-parse "${WEBKIT_PIN}^{commit}")"
if [[ "${WEBKIT_HEAD}" != "${WEBKIT_EXPECTED}" ]]; then
  echo "WebKit checkout does not match Bun's pinned revision ${WEBKIT_PIN}." >&2
  exit 1
fi

OBJECT_COUNT="$(find "${BUILD_DIR}/obj" -type f -name '*.o' | wc -l)"
WEBKIT_OBJECT_COUNT="$(find "${BUILD_DIR}/obj" -type f -name '*.o' \( -path '*WebKit*' -o -path '*JavaScriptCore*' -o -path '*WTF*' -o -path '*bmalloc*' \) | wc -l)"
BINDING_OBJECT_COUNT="$(find "${BUILD_DIR}/obj" -type f -name '*.o' -path '*/src/jsc/bindings/*' | wc -l)"
RLIB_COUNT="$(find "${BUILD_DIR}/rust-target" -type f -name '*.rlib' | wc -l)"

for pair in "all C/C++ objects:${OBJECT_COUNT}" "WebKit objects:${WEBKIT_OBJECT_COUNT}" "Bun JSC binding objects:${BINDING_OBJECT_COUNT}" "Rust archives:${RLIB_COUNT}"; do
  name="${pair%%:*}"
  count="${pair##*:}"
  if [[ ! "${count}" =~ ^[0-9]+$ || "${count}" -eq 0 ]]; then
    echo "Relinking bundle validation failed: no ${name} found." >&2
    exit 1
  fi
done

bun "${ROOT}/scripts/export-relinking-command.ts"

for required in \
  "${BUILD_DIR}/.build-log" \
  "${BUILD_DIR}/compile_commands.json" \
  "${BUILD_DIR}/bun-profile.rsp" \
  "${BUILD_DIR}/relink-command.sh" \
  "${BUILD_DIR}/relinking-manifest.json"; do
  if [[ ! -s "${required}" ]]; then
    echo "Missing relinking metadata: ${required}" >&2
    exit 1
  fi
done

LAZY_RESPONSE="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("lazyResponseFile") or "")' "${BUILD_DIR}/relinking-manifest.json")"
if [[ -n "${LAZY_RESPONSE}" && ! -s "${BUILD_DIR}/${LAZY_RESPONSE}" ]]; then
  echo "Missing lazy response file: ${LAZY_RESPONSE}" >&2
  exit 1
fi

python3 - "${BUILD_DIR}/relinking-manifest.json" "${WEBKIT_PIN}" "${WEBKIT_HEAD}" <<'PY'
import json
import sys
from pathlib import Path

path = Path(sys.argv[1])
data = json.loads(path.read_text(encoding="utf-8"))
data["webkitVersion"] = sys.argv[2]
data["webkitCommit"] = sys.argv[3]
path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
PY

OUTPUT="$(realpath -m "${OUTPUT}")"
mkdir -p "$(dirname -- "${OUTPUT}")"
case "${OUTPUT}" in
  "${ROOT}"/*)
    echo "Bundle output must be outside the source tree." >&2
    exit 2
    ;;
esac

tar --zstd -cf "${OUTPUT}" \
  --exclude='./.git' \
  --exclude='*/.git' \
  --exclude='*/.git/*' \
  --exclude='./node_modules' \
  --exclude='./.cache' \
  -C "${ROOT}" .

test -s "${OUTPUT}"
sha256sum "${OUTPUT}"
echo "Relinking bundle created: ${OUTPUT}"
echo "WebKit: ${WEBKIT_PIN} (${WEBKIT_HEAD})"
echo "Objects: ${OBJECT_COUNT}; WebKit: ${WEBKIT_OBJECT_COUNT}; Bun JSC bindings: ${BINDING_OBJECT_COUNT}; Rust archives: ${RLIB_COUNT}"
