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
dnf -y install ca-certificates curl git jq unzip rpm-build coreutils findutils rpmautospec
# Trust only the mounted packaging repository inside the build container.
export GIT_CONFIG_COUNT=2
export GIT_CONFIG_KEY_0=safe.directory
export GIT_CONFIG_VALUE_0=/work
export GIT_CONFIG_KEY_1=safe.directory
export GIT_CONFIG_VALUE_1=/work/.git
TAG="bun-v${VERSION}"
ASSET="bun-linux-${UPSTREAM_ARCH}.zip"
RELEASE_API="https://api.github.com/repos/oven-sh/bun/releases/tags/${TAG}"
ASSET_URL="https://github.com/oven-sh/bun/releases/download/${TAG}/${ASSET}"

WORK="/work/.rpm-build/${FEDORA_VERSION}/${ARCH}"
TOPDIR="${WORK}/rpmbuild"
mkdir -p "${TOPDIR}"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
mkdir -p /work/dist

printf 'Fetching upstream release metadata: %s\n' "${TAG}"
RELEASE_JSON="$(curl --fail --silent --show-error --location --retry 3 "${RELEASE_API}")"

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

# Generate the RPM changelog from this packaging repository's Git history.
# Normalize the historical SPEC path in a temporary clone; never rewrite /work.
if [[ ! -e /work/.git || ! -f /work/bun.spec ]]; then
  echo "Expected a Git checkout and bun.spec at /work." >&2
  exit 1
fi

CHANGELOG_TMP="$(mktemp -d "${TMPDIR:-/tmp}/bun-rpmautospec.XXXXXX")"
trap 'rm -rf -- "${CHANGELOG_TMP}"' EXIT

CHANGELOG_REPO="${CHANGELOG_TMP}/repo"
CHANGELOG_FILE="${WORK}/autochangelog.txt"

git clone --no-hardlinks --local /work "${CHANGELOG_REPO}"

FILTER_BRANCH_SQUELCH_WARNING=1 git -C "${CHANGELOG_REPO}" filter-branch \
  --force \
  --tree-filter '
    if [ -f packaging/bun.spec ]; then
      if [ -e bun.spec ]; then
        echo "Cannot normalize history: both packaging/bun.spec and bun.spec exist." >&2
        exit 1
      fi
      mv packaging/bun.spec bun.spec
    fi
  ' -- --all

if [[ ! -f "${CHANGELOG_REPO}/bun.spec" ]]; then
  echo "The temporary Git history does not contain bun.spec." >&2
  exit 1
fi

(
  cd "${CHANGELOG_REPO}"
  rpmautospec --no-pager generate-changelog "${CHANGELOG_REPO}/bun.spec"
) > "${CHANGELOG_FILE}"

if [[ ! -s "${CHANGELOG_FILE}" ]]; then
  echo "rpmautospec generated an empty changelog." >&2
  exit 1
fi

if grep -q 'Uncommitted changes' "${CHANGELOG_FILE}"; then
  echo "Unexpected uncommitted changes in generated RPM changelog." >&2
  exit 1
fi

if ! grep -qE '^\* ' "${CHANGELOG_FILE}"; then
  echo "Generated RPM changelog contains no dated entries." >&2
  exit 1
fi

SPEC_FILE="${TOPDIR}/SPECS/bun.spec"

# Use the current working-tree SPEC, not the historical temporary copy.
cp /work/bun.spec "${SPEC_FILE}"

python3 - "${SPEC_FILE}" "${CHANGELOG_FILE}" "${VERSION}" <<'PY'
from pathlib import Path
import re
import sys

spec_path = Path(sys.argv[1])
changelog_path = Path(sys.argv[2])
version = sys.argv[3]

spec = spec_path.read_text(encoding="utf-8")
changelog = changelog_path.read_text(encoding="utf-8").strip()
changelog = changelog.replace("%{bun_version}", version)

version_pattern = r"(?m)^Version:\s+%\{bun_version\}\s*$"
spec, version_count = re.subn(
    version_pattern,
    f"Version:        {version}",
    spec,
)

if version_count != 1:
    raise SystemExit(
        f"Expected exactly one bun_version Version field, found {version_count}"
    )

placeholder = "%autochangelog"

if spec.count(placeholder) != 1:
    raise SystemExit("Expected exactly one %autochangelog placeholder in SPEC")

if not changelog:
    raise SystemExit("Generated changelog is empty")

spec = spec.replace(placeholder, changelog)

spec_path.write_text(spec, encoding="utf-8")
PY

grep -E '^(Name|Version|Release):' "${SPEC_FILE}"

ACTUAL_VERSION="$(rpm -q --specfile "${SPEC_FILE}" --qf '%{VERSION}\n' | head -n 1)"

if [[ "${ACTUAL_VERSION}" != "${VERSION}" ]]; then
  printf 'SPEC version mismatch.\nExpected: %s\nActual:   %s\n' \
    "${VERSION}" "${ACTUAL_VERSION}" >&2
  exit 1
fi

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
  cp "${SRPMS[0]}" /work/dist/

  # Verify that the source RPM contains expanded changelog entries, not the macro.
  rpm -qp --changelog "${SRPMS[0]}" > "${WORK}/srpm-changelog.txt"
  if ! grep -qE '^\* ' "${WORK}/srpm-changelog.txt"; then
    echo "SRPM changelog verification failed: no dated changelog entries found." >&2
    exit 1
  fi
  if grep -q '%autochangelog' "${WORK}/srpm-changelog.txt"; then
    echo "SRPM changelog verification failed: unresolved %autochangelog remains." >&2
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
    printf 'Changelog: rpmautospec generated from packaging Git history\n'
  } > "metadata-${FEDORA_VERSION}-${ARCH}.txt"
)
