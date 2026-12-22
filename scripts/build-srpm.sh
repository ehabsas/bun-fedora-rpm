#!/usr/bin/env bash
set -Eeuo pipefail

VERSION="${1:?Usage: build-srpm.sh VERSION}"
if [[ ! "${VERSION}" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.-]+)?$ ]]; then
  echo "Invalid Bun version: ${VERSION}" >&2
  exit 2
fi

dnf -y install ca-certificates curl jq rpm-build coreutils findutils python3 tar gzip unzip
TAG="bun-v${VERSION}"
TOPDIR="/work/.rpm-build/srpm/rpmbuild"
mkdir -p "${TOPDIR}"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS} /work/dist

CURL_ARGS=(--fail --silent --show-error --location --retry 3 --header "Accept: application/vnd.github+json")
if [[ -n "${GITHUB_TOKEN:-}" ]]; then
  CURL_ARGS+=(--header "Authorization: Bearer ${GITHUB_TOKEN}")
fi

RELEASE_JSON="$(curl "${CURL_ARGS[@]}" "https://api.github.com/repos/oven-sh/bun/releases/tags/${TAG}")"
UPSTREAM_COMMIT="$(curl "${CURL_ARGS[@]}" "https://api.github.com/repos/oven-sh/bun/commits/${TAG}" | jq -er '.sha')"
[[ "${UPSTREAM_COMMIT}" =~ ^[0-9a-f]{40}$ ]] || {
  echo "Could not resolve immutable upstream commit for ${TAG}" >&2
  exit 1
}

SOURCE_TMP="$(mktemp)"
SOURCE_DIR="${TOPDIR}/SOURCES/bun-${VERSION}-source"
mkdir -p "${SOURCE_DIR}"
curl --fail --show-error --location --retry 3 \
  "https://codeload.github.com/oven-sh/bun/tar.gz/${UPSTREAM_COMMIT}" \
  --output "${SOURCE_TMP}"
tar -xzf "${SOURCE_TMP}" --strip-components=1 -C "${SOURCE_DIR}"
rm -f "${SOURCE_TMP}"
test -s "${SOURCE_DIR}/LICENSE.md"
printf 'upstream_tag=%s\nupstream_commit=%s\n' "${TAG}" "${UPSTREAM_COMMIT}" > "${SOURCE_DIR}/UPSTREAM-SOURCE.txt"
tar -czf "${TOPDIR}/SOURCES/bun-${VERSION}-source.tar.gz" -C "${TOPDIR}/SOURCES" "bun-${VERSION}-source"
rm -rf "${SOURCE_DIR}"

for UPSTREAM_ARCH in x64 aarch64; do
  ASSET="bun-linux-${UPSTREAM_ARCH}.zip"
  DIGEST="$(jq -r --arg asset "${ASSET}" '.assets[] | select(.name == $asset) | .digest // empty' <<< "${RELEASE_JSON}" | head -n1)"
  if [[ ! "${DIGEST}" =~ ^sha256:[0-9a-fA-F]{64}$ ]]; then
    echo "Missing valid upstream SHA256 for bootstrap asset ${ASSET}" >&2
    exit 1
  fi
  curl --fail --show-error --location --retry 3 \
    "https://github.com/oven-sh/bun/releases/download/${TAG}/${ASSET}" \
    --output "${TOPDIR}/SOURCES/${ASSET}"
  printf '%s  %s\n' "${DIGEST#sha256:}" "${TOPDIR}/SOURCES/${ASSET}" | sha256sum --check -
done

install -m 0755 /work/scripts/build-relinking-bundle.sh "${TOPDIR}/SOURCES/build-relinking-bundle.sh"
install -m 0644 /work/scripts/export-relinking-command.ts "${TOPDIR}/SOURCES/export-relinking-command.ts"
install -m 0644 /work/README.relinking.md "${TOPDIR}/SOURCES/README.relinking.md"
install -m 0644 /work/scripts/test-relinking-build.py "${TOPDIR}/SOURCES/test-relinking-build.py"

test -s /work/bun.spec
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
