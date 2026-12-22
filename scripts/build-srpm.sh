#!/usr/bin/env bash
set -Eeuo pipefail

# The current upstream prebuilt archive cannot satisfy Bun's documented
# LGPL-2 static-linking relink requirement. Fail closed until verified.
"$(dirname "${BASH_SOURCE[0]}")/check-relinking-status.sh"

VERSION="${1:?Usage: build-srpm.sh VERSION}"
if [[ ! "${VERSION}" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.-]+)?$ ]]; then
  echo "Invalid Bun version: ${VERSION}" >&2
  exit 2
fi

dnf -y install ca-certificates curl jq unzip rpm-build coreutils findutils python3
TAG="bun-v${VERSION}"
TOPDIR="/work/.rpm-build/srpm/rpmbuild"
mkdir -p "${TOPDIR}"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS} /work/dist

CURL_ARGS=(--fail --silent --show-error --location --retry 3 --header "Accept: application/vnd.github+json")
if [[ -n "${GITHUB_TOKEN:-}" ]]; then
  CURL_ARGS+=(--header "Authorization: Bearer ${GITHUB_TOKEN}")
fi
RELEASE_JSON="$(curl "${CURL_ARGS[@]}" "https://api.github.com/repos/oven-sh/bun/releases/tags/${TAG}")"

for UPSTREAM_ARCH in x64 aarch64; do
  ASSET="bun-linux-${UPSTREAM_ARCH}.zip"
  DIGEST="$(jq -r --arg asset "${ASSET}" '.assets[] | select(.name == $asset) | .digest // empty' <<< "${RELEASE_JSON}" | head -n1)"
  if [[ ! "${DIGEST}" =~ ^sha256:[0-9a-fA-F]{64}$ ]]; then
    echo "Missing valid upstream SHA256 for ${ASSET}" >&2
    exit 1
  fi
  curl --fail --show-error --location --retry 3     "https://github.com/oven-sh/bun/releases/download/${TAG}/${ASSET}"     --output "${TOPDIR}/SOURCES/${ASSET}"
  printf '%s  %s\n' "${DIGEST#sha256:}" "${TOPDIR}/SOURCES/${ASSET}" | sha256sum --check -
done

curl --fail --show-error --location --retry 3   "https://raw.githubusercontent.com/oven-sh/bun/${TAG}/LICENSE.md"   --output "${TOPDIR}/SOURCES/LICENSE"
test -s /work/bun.spec
test -s /work/scripts/generate-rpm-changelog.py

SPEC_FILE="${TOPDIR}/SPECS/bun.spec"
GENERATOR_ARGS=(--version "${VERSION}" --spec /work/bun.spec --output "${SPEC_FILE}")
if [[ -n "${GITHUB_TOKEN:-}" ]]; then
  GENERATOR_ARGS+=(--token "${GITHUB_TOKEN}")
fi
python3 /work/scripts/generate-rpm-changelog.py "${GENERATOR_ARGS[@]}"

ACTUAL_VERSION="$(rpm -q --specfile "${SPEC_FILE}" --qf '%{VERSION}\n' | head -n1)"
RPM_RELEASE="$(rpm -q --specfile "${SPEC_FILE}" --qf '%{RELEASE}\n' | head -n1)"
RPM_RELEASE_NUMBER="${RPM_RELEASE%.fc44}"
CHANGELOG_NVR="$(awk '/^\* / { print $NF; exit }' "${SPEC_FILE}")"
[[ "${ACTUAL_VERSION}" == "${VERSION}" ]]
[[ "${RPM_RELEASE_NUMBER}" == "1" ]]
[[ "${CHANGELOG_NVR}" == "${VERSION}-1" ]]

rpmbuild -bs --define "_topdir ${TOPDIR}" "${SPEC_FILE}"
# Exercise %prep as well: verify both architecture archives and LICENSE unpack correctly.
rpmbuild -bp --nodeps --define "_topdir ${TOPDIR}" "${SPEC_FILE}"
mapfile -t SRPMS < <(find "${TOPDIR}/SRPMS" -maxdepth 1 -type f -name "bun-${VERSION}-1*.src.rpm" -size +0c)
if [[ "${#SRPMS[@]}" -ne 1 ]]; then
  echo "Expected exactly one SRPM; found ${#SRPMS[@]}" >&2
  find "${TOPDIR}/SRPMS" -maxdepth 1 -type f -print
  exit 1
fi
install -m 0644 "${SRPMS[0]}" "/work/dist/bun-${VERSION}-1.fc44.src.rpm"

rpm -qp --changelog "${SRPMS[0]}" > "${TOPDIR}/srpm-changelog.txt"
grep -qE '^\* ' "${TOPDIR}/srpm-changelog.txt"
if grep -qE '%autochangelog|%autorelease' "${TOPDIR}/srpm-changelog.txt"; then
  echo "SRPM contains an unresolved RPM changelog macro." >&2
  exit 1
fi
rpm -qp --qf '%{NAME} %{VERSION} %{RELEASE}\n' "/work/dist/bun-${VERSION}-1.fc44.src.rpm"
sha256sum "/work/dist/bun-${VERSION}-1.fc44.src.rpm"
