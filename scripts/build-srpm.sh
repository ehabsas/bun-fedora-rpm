#!/usr/bin/env bash
set -Eeuo pipefail

VERSION="${1:?Usage: build-srpm.sh VERSION [RPM_RELEASE]}"
RPM_RELEASE_NUMBER="${2:-1}"
if [[ ! "${RPM_RELEASE_NUMBER}" =~ ^[1-9][0-9]*$ ]]; then
  echo "Invalid RPM release number: ${RPM_RELEASE_NUMBER}" >&2
  exit 2
fi
RPM_DEFINE=(--define "bun_release ${RPM_RELEASE_NUMBER}")
if [[ ! "${VERSION}" =~ ^[0-9]+\.[0-9]+\.[0-9]+([.-][0-9A-Za-z.-]+)?$ ]]; then
  echo "Invalid Bun version: ${VERSION}" >&2
  exit 2
fi

dnf -y install ca-certificates curl rpm-build coreutils findutils python3 tar gzip git jq
TAG="bun-v${VERSION}"
TOPDIR="/work/.rpm-build/srpm/rpmbuild"
mkdir -p "${TOPDIR}"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS} /work/dist
CURL_ARGS=(--fail --silent --show-error --location --retry 3 --header "Accept: application/vnd.github+json")
if [[ -n "${GITHUB_TOKEN:-}" ]]; then
  CURL_ARGS+=(--header "Authorization: Bearer ${GITHUB_TOKEN}")
fi
RELEASE_JSON="$(curl "${CURL_ARGS[@]}" "https://api.github.com/repos/oven-sh/bun/releases/tags/${TAG}")"
: > "${TOPDIR}/SOURCES/BOOTSTRAP-SHA256SUMS"
for ASSET in bun-linux-x64.zip bun-linux-aarch64.zip; do
  ASSET_DIGEST="$(jq -r --arg asset "${ASSET}" '.assets[] | select(.name == $asset) | .digest // empty' <<< "${RELEASE_JSON}" | head -n1)"
  if [[ ! "${ASSET_DIGEST}" =~ ^sha256:[0-9a-fA-F]{64}$ ]]; then
    echo "Missing valid upstream SHA256 for ${ASSET}" >&2
    exit 1
  fi
  printf '%s %s\n' "${ASSET}" "${ASSET_DIGEST#sha256:}" >> "${TOPDIR}/SOURCES/BOOTSTRAP-SHA256SUMS"
done

TAG_REFS="$(git ls-remote https://github.com/oven-sh/bun.git "refs/tags/${TAG}" "refs/tags/${TAG}^{}")"
UPSTREAM_COMMIT="$(awk '$2 ~ /\^\{\}$/ { print $1; exit }' <<< "${TAG_REFS}")"
if [[ -z "${UPSTREAM_COMMIT}" ]]; then
  UPSTREAM_COMMIT="$(awk -v ref="refs/tags/${TAG}" '$2 == ref { print $1; exit }' <<< "${TAG_REFS}")"
fi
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

install -m 0755 /work/scripts/build-relinking-bundle.sh "${TOPDIR}/SOURCES/build-relinking-bundle.sh"
install -m 0644 /work/scripts/export-relinking-command.ts "${TOPDIR}/SOURCES/export-relinking-command.ts"
install -m 0644 /work/README.relinking.md "${TOPDIR}/SOURCES/README.relinking.md"
install -m 0644 /work/scripts/test-relinking-build.py "${TOPDIR}/SOURCES/test-relinking-build.py"

test -s /work/bun.spec
SPEC_FILE="${TOPDIR}/SPECS/bun.spec"
GENERATOR_ARGS=(--version "${VERSION}" --release "${RPM_RELEASE_NUMBER}" --spec /work/bun.spec --output "${SPEC_FILE}")
if [[ -n "${GITHUB_TOKEN:-}" ]]; then
  GENERATOR_ARGS+=(--token "${GITHUB_TOKEN}")
fi
if grep -q "^Version:[[:space:]]*${VERSION}$" /work/bun.spec \
    && [[ "$(awk '/^\* / { print $NF; exit }' /work/bun.spec)" == "${VERSION}-${RPM_RELEASE_NUMBER}" ]]; then
  echo "Using the already-generated SPEC for Bun ${VERSION}."
  install -m 0644 /work/bun.spec "${SPEC_FILE}"
else
  echo "Generating a SPEC/changelog for Bun ${VERSION}."
  python3 /work/scripts/generate-rpm-changelog.py "${GENERATOR_ARGS[@]}"
fi

# Persist the selected RPM Release in the SPEC shipped inside the SRPM.
# COPR rebuilds the source RPM without our command-line --define, so the
# fallback macro itself must carry this exact release number.
python3 - "${SPEC_FILE}" "${RPM_RELEASE_NUMBER}" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
release = sys.argv[2]
text = path.read_text(encoding="utf-8")
pattern = re.compile(r"(?m)^%\\{!\\?bun_release: %global bun_release [0-9]+\\}$")
replacement = "%{!?bun_release: %global bun_release " + release + "}"
updated, count = pattern.subn(lambda _match: replacement, text)
if count != 1:
    raise SystemExit(f"Expected exactly one bun_release fallback macro; found {count}")
path.write_text(updated, encoding="utf-8")
PY
grep -Fqx "%{!?bun_release: %global bun_release ${RPM_RELEASE_NUMBER}}" "${SPEC_FILE}"

# Sanitize every historical changelog entry as well as newly generated ones.
# This protects existing bun.spec history before any RPM query expands macros.
python3 /work/scripts/sanitize-rpm-changelog.py --spec "${SPEC_FILE}"

ACTUAL_VERSION="$(rpm -q --specfile "${SPEC_FILE}" "${RPM_DEFINE[@]}" --qf '%{VERSION}\n' | head -n1)"
RPM_RELEASE="$(rpm -q --specfile "${SPEC_FILE}" "${RPM_DEFINE[@]}" --qf '%{RELEASE}\n' | head -n1)"
RPM_RELEASE_ACTUAL="${RPM_RELEASE%.fc44}"
CHANGELOG_NVR="$(awk '/^\* / { print $NF; exit }' "${SPEC_FILE}")"
[[ "${ACTUAL_VERSION}" == "${VERSION}" ]]
[[ "${RPM_RELEASE_ACTUAL}" == "${RPM_RELEASE_NUMBER}" ]]
[[ "${CHANGELOG_NVR}" == "${VERSION}-${RPM_RELEASE_NUMBER}" ]]

rpmbuild -bs --define "_topdir ${TOPDIR}" "${RPM_DEFINE[@]}" "${SPEC_FILE}"
rpmbuild -bp --nodeps --define "_topdir ${TOPDIR}" "${RPM_DEFINE[@]}" "${SPEC_FILE}"
mapfile -t SRPMS < <(find "${TOPDIR}/SRPMS" -maxdepth 1 -type f -name "bun-${VERSION}-${RPM_RELEASE_NUMBER}*.src.rpm" -size +0c)
if [[ "${#SRPMS[@]}" -ne 1 ]]; then
  echo "Expected exactly one SRPM; found ${#SRPMS[@]}" >&2
  find "${TOPDIR}/SRPMS" -maxdepth 1 -type f -print
  exit 1
fi
rpm -qpl "${SRPMS[0]}" > "${TOPDIR}/srpm-files.txt"
grep -q "bun-${VERSION}-source.tar.gz" "${TOPDIR}/srpm-files.txt"
grep -q "BOOTSTRAP-SHA256SUMS" "${TOPDIR}/srpm-files.txt"
if grep -Eq 'bun-linux-(x64|aarch64)\.zip|bun-bootstrap' "${TOPDIR}/srpm-files.txt"; then
  echo "SRPM must not redistribute a prebuilt Bun bootstrap executable." >&2
  exit 1
fi
install -m 0644 "${SRPMS[0]}" "/work/dist/bun-${VERSION}-${RPM_RELEASE_NUMBER}.fc44.src.rpm"

rpm -qp --changelog "${SRPMS[0]}" > "${TOPDIR}/srpm-changelog.txt"
grep -qE '^\* ' "${TOPDIR}/srpm-changelog.txt"
if grep -qE '%autochangelog|%autorelease' "${TOPDIR}/srpm-changelog.txt"; then
  echo "SRPM contains an unresolved RPM changelog macro." >&2
  exit 1
fi
rpm -qp --qf '%{NAME} %{VERSION} %{RELEASE}\n' "/work/dist/bun-${VERSION}-${RPM_RELEASE_NUMBER}.fc44.src.rpm"
sha256sum "/work/dist/bun-${VERSION}-${RPM_RELEASE_NUMBER}.fc44.src.rpm"
