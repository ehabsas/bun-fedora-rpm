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

# Process both rpmautospec features from the same normalized Git history.
# Normalize the historical SPEC path in a temporary clone; never rewrite /work.
if [[ ! -e /work/.git || ! -f /work/bun.spec ]]; then
  echo "Expected a Git checkout and bun.spec at /work." >&2
  exit 1
fi

CHANGELOG_TMP="$(mktemp -d "${TMPDIR:-/tmp}/bun-rpmautospec.XXXXXX")"
trap 'rm -rf -- "${CHANGELOG_TMP}"' EXIT

CHANGELOG_REPO="${CHANGELOG_TMP}/repo"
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

SPEC_FILE="${TOPDIR}/SPECS/bun.spec"

# process-distgit freezes %autorelease and expands %autochangelog together.
rpmautospec process-distgit \
  "${CHANGELOG_REPO}/bun.spec" \
  "${SPEC_FILE}"

if [[ ! -s "${SPEC_FILE}" ]]; then
  echo "rpmautospec did not produce a processed SPEC file." >&2
  exit 1
fi

python3 - "${SPEC_FILE}" "${VERSION}" <<'PY'
from pathlib import Path
import re
import sys

spec_path = Path(sys.argv[1])
version = sys.argv[2]

spec = spec_path.read_text(encoding="utf-8")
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

# rpmautospec preserves the packaging version macro in historical changelog
# entries; resolve it to the upstream version being packaged.
spec = spec.replace("%{bun_version}", version)

if "%autochangelog" in spec:
    raise SystemExit("rpmautospec left an unresolved %autochangelog macro in the processed SPEC")

# process-distgit intentionally keeps the %autorelease invocation and adds
# its generated parametrized macro definition at the top of the SPEC.
if not re.search(r"(?m)^%define autorelease\(", spec):
    raise SystemExit("rpmautospec did not generate the %autorelease macro definition")
if not re.search(r"(?m)^Release:\s+%autorelease\s*$", spec):
    raise SystemExit("Processed SPEC does not use the generated %autorelease macro")

if "## START: Generated by rpmautospec" not in spec:
    raise SystemExit("Processed SPEC is missing the generated changelog")

spec_path.write_text(spec, encoding="utf-8")
PY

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

# rpmautospec may increment %autorelease for commits that do not create a
# changelog entry (for example, merge commits). The latest changelog release
# must therefore not be newer than the calculated RPM release; equality is
# not required.
python3 - "${VERSION}" "${RPM_RELEASE_NUMBER}" "${LATEST_CHANGELOG_NVR}" <<'PY'
import re
import sys

version, rpm_release, changelog_nvr = sys.argv[1:]

if not rpm_release.isdecimal():
    raise SystemExit(f"Invalid RPM release number: {rpm_release!r}")

match = re.fullmatch(re.escape(version) + r"-([0-9]+)", changelog_nvr)
if not match:
    raise SystemExit(
        f"Invalid latest changelog NVR: {changelog_nvr!r}; "
        f"expected {version}-<release>"
    )

changelog_release = int(match.group(1))
rpm_release_number = int(rpm_release)

if changelog_release > rpm_release_number:
    raise SystemExit(
        "Changelog release is newer than RPM release.\n"
        f"RPM Release:       {rpm_release_number}\n"
        f"Changelog Release: {changelog_release}"
    )

print(f"RPM Release:       {rpm_release_number}")
print(f"Changelog Release: {changelog_release}")
print("Release/changelog validation passed.")
PY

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

  # Verify that the source RPM contains the same expanded changelog.
  rpm -qp --changelog "${SRPMS[0]}" > "${WORK}/srpm-changelog.txt"
  if ! grep -qE '^\* ' "${WORK}/srpm-changelog.txt"; then
    echo "SRPM changelog verification failed: no dated changelog entries found." >&2
    exit 1
  fi
  if grep -qE '%autochangelog|%autorelease' "${WORK}/srpm-changelog.txt"; then
    echo "SRPM changelog verification failed: unresolved rpmautospec macro remains." >&2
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
    printf 'Changelog: rpmautospec process-distgit from packaging Git history\n'
  } > "metadata-${FEDORA_VERSION}-${ARCH}.txt"
)
