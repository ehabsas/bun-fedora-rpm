#!/usr/bin/env bash
set -Eeuo pipefail

VERSION="${1:?Usage: build-rpm.sh VERSION ARCH FEDORA_VERSION MAKE_SRPM}"
ARCH="${2:?Missing target architecture}"
FEDORA_VERSION="${3:?Missing Fedora version}"
MAKE_SRPM="${4:-false}"

case "${ARCH}" in
  x86_64) UPSTREAM_ARCH="x64" ;;
  aarch64) UPSTREAM_ARCH="aarch64" ;;
  *) echo "Unsupported architecture: ${ARCH}" >&2; exit 2 ;;
esac

case "${FEDORA_VERSION}" in
  44|45) ;;
  *) echo "Unsupported Fedora version: ${FEDORA_VERSION}" >&2; exit 2 ;;
esac

if [[ "${MAKE_SRPM}" != "true" && "${MAKE_SRPM}" != "false" ]]; then
  echo "MAKE_SRPM must be true or false" >&2
  exit 2
fi

# Install the Fedora-native RPM build dependencies.
dnf -y install ca-certificates curl jq unzip rpm-build coreutils findutils python3
TAG="bun-v${VERSION}"
ASSET="bun-linux-${UPSTREAM_ARCH}.zip"
RELEASE_API="https://api.github.com/repos/oven-sh/bun/releases/tags/${TAG}"
ASSET_URL="https://github.com/oven-sh/bun/releases/download/${TAG}/${ASSET}"

WORK="/work/.rpm-build/${FEDORA_VERSION}/${ARCH}"
TOPDIR="${WORK}/rpmbuild"
mkdir -p "${TOPDIR}"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
mkdir -p /work/dist

printf 'Fetching upstream release metadata: %s\n' "${TAG}"
API_CURL_ARGS=(
  --fail
  --silent
  --show-error
  --location
  --retry 3
  --header "Accept: application/vnd.github+json"
  --header "X-GitHub-Api-Version: 2022-11-28"
)

# Use the workflow token when available to avoid GitHub's much lower
# unauthenticated API rate limit. Local builds may still run without a token.
if [[ -n "${GITHUB_TOKEN:-}" ]]; then
  API_CURL_ARGS+=(--header "Authorization: Bearer ${GITHUB_TOKEN}")
fi

RELEASE_JSON="$(curl "${API_CURL_ARGS[@]}" "${RELEASE_API}")"

EXPECTED_DIGEST="$(
  jq -r --arg asset "${ASSET}" \
    '.assets[] | select(.name == $asset) | .digest // empty' \
    <<< "${RELEASE_JSON}" | head -n1
)"

if [[ ! "${EXPECTED_DIGEST}" =~ ^sha256:[0-9a-fA-F]{64}$ ]]; then
  echo "GitHub release API did not provide a valid SHA-256 digest for ${ASSET}" >&2
  exit 1
fi

curl --fail --show-error --location --retry 3 \
  "${ASSET_URL}" --output "${TOPDIR}/SOURCES/${ASSET}"
printf '%s  %s\n' "${EXPECTED_DIGEST#sha256:}" \
  "${TOPDIR}/SOURCES/${ASSET}" | sha256sum --check -

# License from the exact upstream release tag.
curl --fail --show-error --location --retry 3 \
  "https://raw.githubusercontent.com/oven-sh/bun/${TAG}/LICENSE.md" \
  --output "${TOPDIR}/SOURCES/LICENSE"

test -s "${TOPDIR}/SOURCES/LICENSE"

# Fetch the actual upstream GitHub release/commit history and render its changelog.
# The generator fails closed if it cannot prove a complete commit range or extract
# meaningful user-facing changes.
if [[ ! -f /work/bun.spec || ! -f /work/scripts/generate-rpm-changelog.py ]]; then
  echo "Expected bun.spec and scripts/generate-rpm-changelog.py at /work." >&2
  exit 1
fi

SPEC_FILE="${TOPDIR}/SPECS/bun.spec"
GENERATOR_ARGS=(
  --version "${VERSION}"
  --spec /work/bun.spec
  --output "${SPEC_FILE}"
)
if [[ -n "${GITHUB_TOKEN:-}" ]]; then
  GENERATOR_ARGS+=(--token "${GITHUB_TOKEN}")
fi
python3 /work/scripts/generate-rpm-changelog.py "${GENERATOR_ARGS[@]}"

if [[ ! -s "${SPEC_FILE}" ]]; then
  echo "Changelog generator did not produce a processed SPEC file." >&2
  exit 1
fi

printf '%s\n' '=== Processed RPM fields ==='
grep -E '^(Name|Version|Release):' "${SPEC_FILE}"

ACTUAL_VERSION="$(rpm -q --specfile "${SPEC_FILE}" --qf '%{VERSION}\n' | head -n 1)"
RPM_RELEASE="$(rpm -q --specfile "${SPEC_FILE}" --qf '%{RELEASE}\n' | head -n 1)"
RPM_RELEASE_NUMBER="${RPM_RELEASE%.fc${FEDORA_VERSION}}"
LATEST_CHANGELOG_NVR="$(
  awk '/^\* / { print $NF; exit }' "${SPEC_FILE}"
)"

if [[ "${ACTUAL_VERSION}" != "${VERSION}" ]]; then
  printf 'SPEC version mismatch.\nExpected: %s\nActual:   %s\n' \
    "${VERSION}" "${ACTUAL_VERSION}" >&2
  exit 1
fi

# The generator uses Release 1 for every upstream version and writes the
# matching <version>-1 changelog header. Verify both before rpmbuild.
if [[ "${RPM_RELEASE_NUMBER}" != "1" || "${LATEST_CHANGELOG_NVR}" != "${VERSION}-1" ]]; then
  printf 'RPM release/changelog mismatch.\nRPM Release: %s\nChangelog NVR: %s\n' \
    "${RPM_RELEASE_NUMBER}" "${LATEST_CHANGELOG_NVR}" >&2
  exit 1
fi
echo "Release/changelog validation passed."

RPM_DEFINES=(
  --define "_topdir ${TOPDIR}"
)

echo "Building Fedora ${FEDORA_VERSION} ${ARCH} RPM from official binary archive"
rpmbuild -bb "${RPM_DEFINES[@]}" "${SPEC_FILE}"

mapfile -t RPMS < <(find "${TOPDIR}/RPMS/${ARCH}" -maxdepth 1 -type f -name 'bun-*.rpm')
if [[ "${#RPMS[@]}" -ne 1 ]]; then
  echo "Expected one binary RPM, found ${#RPMS[@]}" >&2
  find "${TOPDIR}/RPMS" -maxdepth 3 -type f -print
  exit 1
fi
cp "${RPMS[0]}" /work/dist/

if [[ "${MAKE_SRPM}" == "true" ]]; then
  echo "Building source RPM for COPR"
  rpmbuild -bs "${RPM_DEFINES[@]}" "${SPEC_FILE}"
  mapfile -t SRPMS < <(find "${TOPDIR}/SRPMS" -maxdepth 1 -type f -name 'bun-*.src.rpm')
  if [[ "${#SRPMS[@]}" -ne 1 ]]; then
    echo "Expected one source RPM, found ${#SRPMS[@]}" >&2
    find "${TOPDIR}/SRPMS" -maxdepth 1 -type f -print
    exit 1
  fi
  cp "${SRPMS[0]}" "/work/dist/bun-${VERSION}-1.${ARCH}.src.rpm"

  # Verify that the source RPM contains the same expanded changelog.
  rpm -qp --changelog "${SRPMS[0]}" > "${WORK}/srpm-changelog.txt"
  if ! grep -qE '^\* ' "${WORK}/srpm-changelog.txt"; then
    echo "SRPM changelog verification failed: no dated changelog entries found." >&2
    exit 1
  fi
  if grep -qE '%autochangelog|%autorelease' "${WORK}/srpm-changelog.txt"; then
    echo "SRPM changelog verification failed: unresolved RPM changelog macro remains." >&2
    exit 1
  fi
  cp "${WORK}/srpm-changelog.txt" "/work/dist/changelog-${FEDORA_VERSION}-${ARCH}.txt"
fi

(
  cd /work/dist
  sha256sum "$(basename "${RPMS[0]}")" > "SHA256-${FEDORA_VERSION}-${ARCH}.txt"
  {
    printf 'Bun version: %s\n' "${VERSION}"
    printf 'Upstream tag: %s\n' "${TAG}"
    printf 'Fedora build environment: %s\n' "${FEDORA_VERSION}"
    printf 'Architecture: %s\n' "${ARCH}"
    printf 'Upstream binary archive: %s\n' "${ASSET}"
    printf 'Upstream SHA256: %s\n' "${EXPECTED_DIGEST#sha256:}"
    printf 'Build method: rpmbuild; upstream binary repackaging; no bun build\n'
    printf 'Changelog: GitHub Releases + Compare/Commits API\n'
  } > "metadata-${FEDORA_VERSION}-${ARCH}.txt"
)
