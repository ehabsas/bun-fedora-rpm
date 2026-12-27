%global debug_package %{nil}

%ifarch x86_64
%global bun_bootstrap_arch x64
%else
%ifarch aarch64
%global bun_bootstrap_arch aarch64
%endif
%endif

Name:           bun
Version:        1.5.0
%{!?bun_release: %global bun_release 1}
Release:        %{bun_release}%{?dist}
Summary:        Fast JavaScript runtime, package manager, bundler and test runner
License:        MIT AND LGPL-2.0-only AND Apache-2.0 AND BSD-2-Clause AND BSD-3-Clause AND IJG AND ISC AND LGPL-2.1-only AND Zlib AND Unicode-3.0 AND OpenSSL AND Apache-2.0 WITH LLVM-exception
URL:            https://bun.sh/
Packager:       Ehab El-Gedawy <ehabsas@gmail.com>

ExclusiveArch:  x86_64 aarch64

Source0:        bun-%{version}-source.tar.gz
Source1:        BOOTSTRAP-SHA256SUMS
Source2:        build-relinking-bundle.sh
Source3:        export-relinking-command.ts
Source4:        README.relinking.md
Source5:        test-relinking-build.py

BuildRequires:  cmake
BuildRequires:  curl
BuildRequires:  gcc-c++
BuildRequires:  git
BuildRequires:  golang
BuildRequires:  gzip
BuildRequires:  libatomic-static
BuildRequires:  libicu-devel
BuildRequires:  libstdc++-static
BuildRequires:  libtool
BuildRequires:  perl
BuildRequires:  perl-Math-BigInt
BuildRequires:  pkgconf-pkg-config
BuildRequires:  python3
BuildRequires:  rpm-build
BuildRequires:  rustup
BuildRequires:  sed
BuildRequires:  tar
BuildRequires:  unzip
BuildRequires:  which
BuildRequires:  xz

%if 0%{?fedora} >= 45
BuildRequires:  clang
BuildRequires:  lld
BuildRequires:  llvm
%endif
BuildRequires:  zstd

%description
Bun is a fast all-in-one JavaScript runtime, package manager, bundler,
and test runner. This package builds Bun from its pinned upstream source
with JavaScriptCore built from source.

%package relinking
Summary:        Relinkable object files and source for Bun
Requires:       %{name}%{?_isa} = %{version}-%{release}

%description relinking
This package provides Bun's source tree, JavaScriptCore/WebKit source,
C/C++ object files, Rust archives, and the exact linker response files
and commands needed to relink Bun after modifying LGPL-covered components.

%prep
%setup -q -n bun-%{version}-source
install -Dpm0755 %{SOURCE2} scripts/build-relinking-bundle.sh
install -Dpm0644 %{SOURCE3} scripts/export-relinking-command.ts
install -Dpm0644 %{SOURCE4} README.relinking.md
install -Dpm0644 %{SOURCE5} scripts/test-relinking-build.py

%build
set -Eeuo pipefail

# The source SRPM is intentionally built from a GitHub source archive, so it
# does not contain .git. Bun's Config.getGitRevision() otherwise falls back
# to the literal "unknown" (7 characters), but bun_core::env::GIT_SHA_SHORT
# requires at least 9 characters and const-evaluation aborts the Rust build.
# Use the immutable full commit recorded by build-srpm.sh instead.
mapfile -t UPSTREAM_COMMITS < <(sed -n 's/^upstream_commit=//p' UPSTREAM-SOURCE.txt)
if [[ "${#UPSTREAM_COMMITS[@]}" -ne 1 || ! "${UPSTREAM_COMMITS[0]}" =~ ^[0-9a-f]{40}$ ]]; then
    echo "UPSTREAM-SOURCE.txt must contain exactly one valid 40-character upstream_commit." >&2
    cat UPSTREAM-SOURCE.txt >&2 || true
    exit 1
fi
unset BUILDKITE_COMMIT GITHUB_SHA
export GIT_SHA="${UPSTREAM_COMMITS[0]}"
printf 'Using upstream Bun Git revision: %s\n' "${GIT_SHA}"

# The source checkout is bind-mounted from the GitHub runner; allow Git to inspect it.
# Keep Git's ownership exception local to this RPM build. Never modify the
# invoking user's global Git configuration.
GIT_CONFIG_GLOBAL="$(mktemp "%{_builddir}/bun-gitconfig.XXXXXX")"
export GIT_CONFIG_GLOBAL
trap 'rm -f "${GIT_CONFIG_GLOBAL}"' EXIT
git config --global --add safe.directory "${PWD}"
git config --global --add safe.directory "${PWD}/vendor/WebKit"

# Read the Rust toolchain from this exact upstream source release.
RUST_TOOLCHAIN_CHANNEL="$(sed -nE 's/^[[:space:]]*channel[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' rust-toolchain.toml)"
if [[ ! "${RUST_TOOLCHAIN_CHANNEL}" =~ ^nightly-[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
    echo "Could not resolve a dated Rust nightly from upstream rust-toolchain.toml." >&2
    cat rust-toolchain.toml >&2
    exit 1
fi
if ! command -v rustup >/dev/null 2>&1; then
    rustup-init -y --no-modify-path --default-toolchain none
fi
export PATH="${HOME}/.cargo/bin:${PATH}"
export RUSTUP_TOOLCHAIN="${RUST_TOOLCHAIN_CHANNEL}"
rustup toolchain install "${RUSTUP_TOOLCHAIN}" --profile minimal --component rust-src
cargo --version
rustc --version

TAG="bun-v%{version}"
UPSTREAM_ARCH="%{bun_bootstrap_arch}"
ASSET="bun-linux-${UPSTREAM_ARCH}.zip"
DIGEST="$(awk -v asset="${ASSET}" '$1 == asset { print $2; exit }' "%{SOURCE1}")"
if [[ ! "${DIGEST}" =~ ^[0-9a-fA-F]{64}$ ]]; then
    echo "Missing valid upstream SHA256 for temporary Bun bootstrap ${ASSET}" >&2
    exit 1
fi

BOOTSTRAP_DIR="%{_builddir}/bun-bootstrap"
mkdir -p "${BOOTSTRAP_DIR}"
BOOTSTRAP_ZIP="${BOOTSTRAP_DIR}/${ASSET}"
curl --fail --show-error --location --retry 3 \
    "https://github.com/oven-sh/bun/releases/download/${TAG}/${ASSET}" \
    --output "${BOOTSTRAP_ZIP}"
printf '%s  %s\n' "${DIGEST}" "${BOOTSTRAP_ZIP}" | sha256sum --check -
unzip -q "${BOOTSTRAP_ZIP}" -d "${BOOTSTRAP_DIR}"
BOOTSTRAP_BIN="${BOOTSTRAP_DIR}/bun-linux-${UPSTREAM_ARCH}/bun"
test -x "${BOOTSTRAP_BIN}"
export PATH="$(dirname -- "${BOOTSTRAP_BIN}"):${PATH}"
# Bun upstream CI pins LLVM 23.1.1 and downloads LLVM's official Linux
# release archive instead of taking a distro-provided LLVM build. Fedora 44
# ships LLVM 22, so use the same upstream-pinned toolchain there. This avoids
# importing Fedora 45 binaries that require GLIBC_2.44 (Fedora 44 has 2.43).
LLVM_ROOT=/usr
UPSTREAM_LLVM_VERSION="$(grep -A2 '  llvm: {' scripts/build/ci-images/spec.ts | sed -n 's/.*version: "\([^"]*\)".*/\1/p')"
UPSTREAM_LLVM_MM="$(cut -d. -f1,2 <<< "${UPSTREAM_LLVM_VERSION}")"
if [[ ! "${UPSTREAM_LLVM_VERSION}" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Invalid upstream LLVM version pin: ${UPSTREAM_LLVM_VERSION}" >&2
    exit 1
fi
# Avoid shell %% parameter expansion here: RPM spec parsing consumes %% escapes.
# The major version is used in the official archive binary/resource paths.
LLVM_MAJOR="$(cut -d. -f1 <<< "${UPSTREAM_LLVM_VERSION}")"
if [[ "$(rpm -E '%{?fedora}')" == "44" ]]; then
    LLVM_BUILD_ARCH=""
    ICU_DEB_ARCH=""
    ICU_LIB_ARCH=""
    ICU_MIRROR=""
    LLVM_VERSION=""
    LLVM_SHA256=""
    ICU_NAME=""
    ICU_VERSION=""
    ICU_DIRECTORY=""
    ICU_SHA256=""

    case "%{_arch}" in
        x86_64)
            LLVM_BUILD_ARCH="X64"
            ICU_DEB_ARCH="amd64"
            ICU_LIB_ARCH="x86_64-linux-gnu"
            ICU_MIRROR="https://snapshot.ubuntu.com/ubuntu/20251201T000000Z"
            ICU_FALLBACK_MIRROR="https://archive.ubuntu.com/ubuntu"
            ;;
        aarch64)
            LLVM_BUILD_ARCH="ARM64"
            ICU_DEB_ARCH="arm64"
            ICU_LIB_ARCH="aarch64-linux-gnu"
            ICU_MIRROR="https://snapshot.ubuntu.com/ubuntu-ports/20251201T000000Z"
            ICU_FALLBACK_MIRROR="https://ports.ubuntu.com/ubuntu-ports"
            ;;
        *)
            echo "Unsupported Fedora 44 architecture: %{_arch}" >&2
            exit 1
            ;;
    esac

    mapfile -t UPSTREAM_TOOLCHAIN_PINS < <(python3 - <<'PY'
import pathlib
import re
import sys

source = pathlib.Path("scripts/build/ci-images/spec.ts").read_text(encoding="utf-8")
llvm = re.search(
    r'\bllvm:\s*\{\s*version:\s*"([^"]+)"[\s\S]*?sha256:\s*\{\s*x64:\s*"([0-9a-f]{64})",\s*aarch64:\s*"([0-9a-f]{64})"',
    source,
)
icu = re.search(
    r'\bicu:\s*\{\s*directory:\s*"([^"]+)",\s*name:\s*"([^"]+)",\s*version:\s*"([^"]+)"[\s\S]*?sha256:\s*\{\s*x64:\s*"([0-9a-f]{64})",\s*aarch64:\s*"([0-9a-f]{64})"',
    source,
)
if not llvm or not icu:
    sys.exit("Could not parse LLVM/ICU pins from upstream scripts/build/ci-images/spec.ts")
arch_index = 0 if "%{_arch}" == "x86_64" else 1
for value in (llvm.group(1), llvm.group(2 + arch_index),
              icu.group(1), icu.group(2), icu.group(3), icu.group(4 + arch_index)):
    print(value)
PY
)
    if [[ "${#UPSTREAM_TOOLCHAIN_PINS[@]}" -ne 6 ]]; then
        echo "Expected six upstream LLVM/ICU pin values." >&2
        exit 1
    fi
    LLVM_VERSION="${UPSTREAM_TOOLCHAIN_PINS[0]}"
    [[ "${LLVM_VERSION}" == "${UPSTREAM_LLVM_VERSION}" ]] || { echo "Inconsistent upstream LLVM pin parsing." >&2; exit 1; }
    LLVM_SHA256="${UPSTREAM_TOOLCHAIN_PINS[1]}"
    ICU_DIRECTORY="${UPSTREAM_TOOLCHAIN_PINS[2]}"
    ICU_NAME="${UPSTREAM_TOOLCHAIN_PINS[3]}"
    ICU_VERSION="${UPSTREAM_TOOLCHAIN_PINS[4]}"
    ICU_SHA256="${UPSTREAM_TOOLCHAIN_PINS[5]}"

    LLVM_ARCHIVE_ROOT="LLVM-${LLVM_VERSION}-Linux-${LLVM_BUILD_ARCH}"
    LLVM_ARCHIVE="%{_builddir}/${LLVM_ARCHIVE_ROOT}.tar.xz"
    LLVM_URL="https://github.com/llvm/llvm-project/releases/download/llvmorg-${LLVM_VERSION}/${LLVM_ARCHIVE_ROOT}.tar.xz"
    curl --fail --show-error --location --retry 3 "${LLVM_URL}" --output "${LLVM_ARCHIVE}"
    printf '%s  %s\n' "${LLVM_SHA256}" "${LLVM_ARCHIVE}" | sha256sum --check -

    # Match upstream's selected LLVM tools and Clang resource directory.
    LLVM_ROOT="%{_builddir}/llvm-${LLVM_VERSION}"
    mkdir -p "${LLVM_ROOT}"
    LLVM_TOOLS=(
        "clang-${LLVM_MAJOR}" clang clang++ clang-cl clang-cpp clang-format clang-tidy
        lld ld.lld ld64.lld lld-link wasm-ld
        llvm-ar llvm-ranlib llvm-lib llvm-dlltool
        llvm-objcopy llvm-strip llvm-install-name-tool llvm-bitcode-strip
        llvm-nm llvm-readobj llvm-readelf llvm-objdump llvm-otool llvm-size llvm-strings
        llvm-cxxfilt llvm-undname llvm-symbolizer llvm-addr2line llvm-dwarfdump llvm-config
        llvm-cov llvm-profdata
        dsymutil llvm-lipo llvm-rc llvm-windres llvm-mt llvm-ml llvm-cvtres llvm-pdbutil
    )
    LLVM_MEMBERS=()
    for llvm_tool in "${LLVM_TOOLS[@]}"; do
        LLVM_MEMBERS+=("${LLVM_ARCHIVE_ROOT}/bin/${llvm_tool}")
    done
    LLVM_MEMBERS+=("${LLVM_ARCHIVE_ROOT}/lib/clang/${LLVM_MAJOR}")
    tar --extract --xz --file "${LLVM_ARCHIVE}" \
        --directory "${LLVM_ROOT}" --strip-components=1 "${LLVM_MEMBERS[@]}"
    test -x "${LLVM_ROOT}/bin/clang"
    test -x "${LLVM_ROOT}/bin/clang-${LLVM_MAJOR}"
    test -d "${LLVM_ROOT}/lib/clang/${LLVM_MAJOR}"

    # Upstream documents that its LLVM 23.1.1 lld/llvm-mt binaries use ICU 70.
    # Keep that compatibility library private to the build; never replace
    # Fedora 44's system ICU libraries.
    ICU_DEB="%{_builddir}/${ICU_NAME}_${ICU_VERSION}_${ICU_DEB_ARCH}.deb"
    ICU_URL="${ICU_MIRROR}/pool/main/${ICU_DIRECTORY}/${ICU_NAME}_${ICU_VERSION}_${ICU_DEB_ARCH}.deb"
    if ! curl --fail --show-error --location --retry 3 "${ICU_URL}" --output "${ICU_DEB}"; then
        echo "Pinned Ubuntu snapshot unavailable; trying the official live mirror."
        ICU_URL="${ICU_FALLBACK_MIRROR}/pool/main/${ICU_DIRECTORY}/${ICU_NAME}_${ICU_VERSION}_${ICU_DEB_ARCH}.deb"
        curl --fail --show-error --location --retry 3 "${ICU_URL}" --output "${ICU_DEB}"
    fi
    printf '%s  %s\n' "${ICU_SHA256}" "${ICU_DEB}" | sha256sum --check -
    ICU_MAJOR="${ICU_NAME#libicu}"
    ICU_ROOT="%{_builddir}/llvm-icu${ICU_MAJOR}"
    mkdir -p "${ICU_ROOT}"
    # Ubuntu's archive may use different compression for the data member
    # (for example data.tar.zst rather than data.tar.xz). Detect the actual
    # member instead of assuming one compression format.
    ICU_DATA_MEMBER="$(ar t "${ICU_DEB}" | grep -E '^data[.]tar[.](xz|zst|gz|bz2)$' | head -n 1 || true)"
    if [[ -z "${ICU_DATA_MEMBER}" ]]; then
        echo "Could not find a supported data.tar.* member in ${ICU_DEB}" >&2
        ar t "${ICU_DEB}" >&2
        exit 1
    fi
    case "${ICU_DATA_MEMBER}" in
        data.tar.xz)
            ar p "${ICU_DEB}" "${ICU_DATA_MEMBER}" | tar --extract --xz --file - --directory "${ICU_ROOT}"
            ;;
        data.tar.zst)
            ar p "${ICU_DEB}" "${ICU_DATA_MEMBER}" | tar --extract --zstd --file - --directory "${ICU_ROOT}"
            ;;
        data.tar.gz)
            ar p "${ICU_DEB}" "${ICU_DATA_MEMBER}" | tar --extract --gzip --file - --directory "${ICU_ROOT}"
            ;;
        data.tar.bz2)
            ar p "${ICU_DEB}" "${ICU_DATA_MEMBER}" | tar --extract --bzip2 --file - --directory "${ICU_ROOT}"
            ;;
    esac
    ICU_LIB_DIR="${ICU_ROOT}/usr/lib/${ICU_LIB_ARCH}"

    test -e "${ICU_LIB_DIR}/libicuuc.so.${ICU_MAJOR}"
    test -e "${ICU_LIB_DIR}/libicui18n.so.${ICU_MAJOR}"

    export LD_LIBRARY_PATH="${ICU_LIB_DIR}:${LD_LIBRARY_PATH:-}"
    export PATH="${LLVM_ROOT}/bin:${PATH}"
fi
export BUN_TOOLCHAIN_LLVM="${LLVM_ROOT}"
CLANG_LLVM_MM="$(clang --version | sed -n '1s/.*version \([0-9][0-9]*\.[0-9][0-9]*\).*/\1/p')"
RUST_LLVM_MM="$(rustc --version --verbose | sed -n 's/^LLVM version: \([0-9][0-9]*\.[0-9][0-9]*\).*/\1/p')"
if [[ "${CLANG_LLVM_MM}" != "${UPSTREAM_LLVM_MM}" || "${RUST_LLVM_MM}" != "${UPSTREAM_LLVM_MM}" ]]; then
    printf 'Bun upstream pins LLVM %s; clang=%s rustc=%s\n' \
        "${UPSTREAM_LLVM_MM}" "${CLANG_LLVM_MM:-unknown}" "${RUST_LLVM_MM:-unknown}" >&2
    exit 1
fi
printf 'Verified upstream LLVM pin %s: clang=%s rustc=%s\n' \
    "${UPSTREAM_LLVM_MM}" "${CLANG_LLVM_MM}" "${RUST_LLVM_MM}"

git clone --filter=blob:none --no-checkout https://github.com/oven-sh/WebKit.git vendor/WebKit
bun run sync-webkit-source
bun run build:release:local
bun scripts/export-relinking-command.ts
python3 scripts/test-relinking-build.py
scripts/build-relinking-bundle.sh "%{_builddir}/bun-relinking-bundle.tar.zst"

%install
install -Dpm0755 build/release-local/bun %{buildroot}%{_bindir}/bun
ln -s bun "%{buildroot}%{_bindir}/bunx"

# Ship the completion scripts generated by this exact Bun build.
for completion_shell in bash fish zsh; do
    completion_file="%{_builddir}/bun-${completion_shell}-completion"
    SHELL="${completion_shell}" build/release-local/bun completions "${completion_shell}" > "${completion_file}"
    test -s "${completion_file}"
    case "${completion_shell}" in
        bash)
            install -Dpm0644 "${completion_file}" "%{buildroot}%{_datadir}/bash-completion/completions/bun"
            ;;
        fish)
            install -Dpm0644 "${completion_file}" "%{buildroot}%{_datadir}/fish/vendor_completions.d/bun.fish"
            ;;
        zsh)
            install -Dpm0644 "${completion_file}" "%{buildroot}%{_datadir}/zsh/site-functions/_bun"
            ;;
    esac
done
install -Dpm0644 LICENSE.md %{buildroot}%{_licensedir}/%{name}/LICENSE.md

install -Dpm0644 "%{_builddir}/bun-relinking-bundle.tar.zst" \
    "%{buildroot}%{_datadir}/bun/relinking/bun-%{version}-%{_arch}.tar.zst"
install -Dpm0644 README.relinking.md \
    "%{buildroot}%{_docdir}/%{name}-relinking/README.md"

LICENSE_DIR="%{buildroot}%{_licensedir}/%{name}-relinking"
mkdir -p "${LICENSE_DIR}"
while IFS= read -r -d '' license_file; do
    relative_path="${license_file#./}"
    install -Dpm0644 "${license_file}" "${LICENSE_DIR}/${relative_path}"
done < <(find . -type f \
    ! -path '*/.git/*' \
    \( -iname 'LICENSE' -o -iname 'LICENSE.*' -o -iname 'COPYING*' -o -iname 'NOTICE*' \) \
    -print0)

%check
test "$(build/release-local/bun --version)" = "%{version}"
test -L "%{buildroot}%{_bindir}/bunx"
test -s "%{_builddir}/bun-bash-completion"
test -s "%{_builddir}/bun-fish-completion"
test -s "%{_builddir}/bun-zsh-completion"
build/release-local/bun -e 'if (1 + 1 !== 2) process.exit(1)'
test -s "%{_builddir}/bun-relinking-bundle.tar.zst"

%files
%dir %{_licensedir}/%{name}
%{_bindir}/bun
%{_bindir}/bunx
%{_datadir}/bash-completion/completions/bun
%{_datadir}/fish/vendor_completions.d/bun.fish
%{_datadir}/zsh/site-functions/_bun
%license %{_licensedir}/%{name}/LICENSE.md

%files relinking
%{_datadir}/bun/relinking/bun-%{version}-%{_arch}.tar.zst
%doc %{_docdir}/%{name}-relinking/README.md
%license %{_licensedir}/%{name}-relinking

%changelog
* Fri Dec 18 2026 Ehab El-Gedawy <ehabsas@gmail.com> - 1.5.0-2
- Features and improvements:
  - bundler: close gaps in the overwrite check, and three smaller fixes (d4cd817)
  - AsyncLocalStorage, memory, CommonJS order, and fixes for --aot (4461ea3)
  - dev server: don't resend unchanged modules in a hot update (74c5b57)
  - bake: let import.meta.hot.accept handle assets and source imports (dbe2e57)
  - Support source phase imports in bun build, --aot and the dev server (20acd78)
  - undici: add `interceptors.decompress` and `EnvHttpProxyAgent.compose` to the built-in module (74c166f)
  - Additional upstream changes omitted; see the upstream release notes.
- Bug fixes:
  - Fix data lost at the close of a connection, Bun.write() with a part of a file, and file:// imports in bun build (9749a87)
  - js_printer: fix source map and memory regressions from #50396 (6bb1cde)
  - bundler: fix plugin regressions from #50396 (ec0f14b)
  - zstd: Fix 2-3x larger output with a dictionary at levels 13-22 (6bdc464)
  - Fix happy-dom leaks and realm bugs under bun test --isolate (462b40d)
  - tty: Fix consola and clack text prompts losing typed input (0b3bf48)
  - Additional upstream changes omitted; see the upstream release notes.
- Performance:
  - Parse classes faster and with less stack (f74fee3)
  - Parse classes and print statements a little faster (bec7522)
  - AOT: better support for bundled code, faster starts, smaller --trim (c432405)
  - Leaner AOT builds, and bun check faster with threads (99bb664)
  - Compile the JavaScript printer once: a smaller Bun and faster builds (339f910)
  - Cheaper AOT builds, faster compiled servers and a smaller Bun (096a7a8)
  - Additional upstream changes omitted; see the upstream release notes.
- Upstream GitHub release: https://github.com/oven-sh/bun/releases/tag/bun-v1.5.0

* Fri Dec 18 2026 Ehab El-Gedawy <ehabsas@gmail.com> - 1.5.0-1
- Build Bun and JavaScriptCore from source.
- Ship the application object files and relinking metadata required for LGPL-covered components.
- Test a modified JavaScriptCore object and relink before producing the package.
