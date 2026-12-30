#!/usr/bin/env bash
set -Eeuo pipefail
if [[ "$#" -ne 2 ]]; then
  echo "Usage: $0 <release-tag> <asset-file>" >&2
  exit 2
fi
TAG="$1"
ASSET_FILE="$2"
ASSET_NAME="${ASSET_FILE##*/}"
: "${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is required}"
: "${GH_TOKEN:?GH_TOKEN is required}"
[[ -s "${ASSET_FILE}" ]] || { echo "::error::Replacement asset is missing or empty: ${ASSET_FILE}" >&2; exit 1; }
ASSET_ID="$(gh release view "${TAG}" --repo "${GITHUB_REPOSITORY}" --json assets \
  --jq ".assets[] | select(.name == \"${ASSET_NAME}\") | .id" | head -n1)"
if [[ -n "${ASSET_ID}" ]]; then
  echo "Removing existing release asset ${ASSET_NAME} (ID ${ASSET_ID}) before replacement."
  gh api --method DELETE "repos/${GITHUB_REPOSITORY}/releases/assets/${ASSET_ID}"
fi
gh release upload "${TAG}" "${ASSET_FILE}" --repo "${GITHUB_REPOSITORY}"
LOCAL_SIZE="$(stat -c '%s' "${ASSET_FILE}")"
REMOTE_SIZE="$(gh release view "${TAG}" --repo "${GITHUB_REPOSITORY}" --json assets \
  --jq ".assets[] | select(.name == \"${ASSET_NAME}\") | .size" | head -n1)"
if [[ -z "${REMOTE_SIZE}" || "${REMOTE_SIZE}" != "${LOCAL_SIZE}" ]]; then
  echo "::error::Release asset replacement could not be verified (local=${LOCAL_SIZE}, remote=${REMOTE_SIZE:-missing})." >&2
  exit 1
fi
echo "Verified replacement of ${ASSET_NAME} (${REMOTE_SIZE} bytes)."
