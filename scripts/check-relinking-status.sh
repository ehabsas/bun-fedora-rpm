#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
STATUS_FILE="${ROOT}/packaging/relinking-status"

if [[ ! -f "${STATUS_FILE}" ]]; then
  echo "LGPL compliance gate: missing ${STATUS_FILE}; refusing to publish." >&2
  exit 1
fi

STATUS="$(sed -nE 's/^[[:space:]]*status[[:space:]]*=[[:space:]]*"([^"]+)"[[:space:]]*$/\1/p' "${STATUS_FILE}")"
if [[ "${STATUS}" != "verified" ]]; then
  echo "LGPL compliance gate: status is '${STATUS:-unset}', not 'verified'." >&2
  echo "Build and test the complete relinking bundle in all four Fedora 44/45 x86_64/aarch64 chroots before producing or submitting an SRPM." >&2
  exit 1
fi
