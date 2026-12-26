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
%global bun_release 1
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
git config --global --add safe.directory '*'

# Bun v1.5.0 pins nightly-2026-11-14 in rust-toolchain.toml.
if ! command -v rustup >/dev/null 2>&1; then
    rustup-init -y --no-modify-path --default-toolchain none
fi
export PATH="${HOME}/.cargo/bin:${PATH}"
export RUSTUP_TOOLCHAIN=nightly-2026-11-14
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
if [[ "$(rpm -E '%{?fedora}')" == "44" ]]; then
    LLVM_VERSION="23.1.1"
    LLVM_BUILD_ARCH=""
    LLVM_SHA256=""
    ICU_DEB_ARCH=""
    ICU_LIB_ARCH=""
    ICU_SHA256=""
    ICU_MIRROR=""

    case "%{_arch}" in
        x86_64)
            LLVM_BUILD_ARCH="X64"
            LLVM_SHA256="832aeb58d105de1cabc7b982dd2c65de0610f7377df48ae8fc2dd8e97420a15c"
            ICU_DEB_ARCH="amd64"
            ICU_LIB_ARCH="x86_64-linux-gnu"
            ICU_SHA256="58a154f6307289813da2276f900498ef536ae7c0522d2cf31a3c3c5cf62dfd9a"
            ICU_MIRROR="https://archive.ubuntu.com/ubuntu"
            ;;
        aarch64)
            LLVM_BUILD_ARCH="ARM64"
            LLVM_SHA256="3fbaaa6a1f147557a4095b9911f8dc2d4c745a11863982f76ee20e248c190a80"
            ICU_DEB_ARCH="arm64"
            ICU_LIB_ARCH="aarch64-linux-gnu"
            ICU_SHA256="ac68372cf4a976e6a206858fd9b28c68e49d37d650b9b8653270038a6e7bc174"
            ICU_MIRROR="https://ports.ubuntu.com/ubuntu-ports"
            ;;
        *)
            echo "Unsupported Fedora 44 architecture: %{_arch}" >&2
            exit 1
            ;;
    esac

    LLVM_ARCHIVE_ROOT="LLVM-${LLVM_VERSION}-Linux-${LLVM_BUILD_ARCH}"
    LLVM_ARCHIVE="%{_builddir}/${LLVM_ARCHIVE_ROOT}.tar.xz"
    LLVM_URL="https://github.com/llvm/llvm-project/releases/download/llvmorg-${LLVM_VERSION}/${LLVM_ARCHIVE_ROOT}.tar.xz"
    curl --fail --show-error --location --retry 3 "${LLVM_URL}" --output "${LLVM_ARCHIVE}"
    printf '%s  %s\n' "${LLVM_SHA256}" "${LLVM_ARCHIVE}" | sha256sum --check -

    # Match upstream's selected LLVM tools and Clang resource directory.
    LLVM_ROOT="%{_builddir}/llvm-${LLVM_VERSION}"
    mkdir -p "${LLVM_ROOT}"
    LLVM_TOOLS=(
        clang-23 clang clang++ clang-cl clang-cpp clang-format clang-tidy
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
    LLVM_MEMBERS+=("${LLVM_ARCHIVE_ROOT}/lib/clang/23")
    tar --extract --xz --file "${LLVM_ARCHIVE}" \
        --directory "${LLVM_ROOT}" --strip-components=1 "${LLVM_MEMBERS[@]}"
    test -x "${LLVM_ROOT}/bin/clang"
    test -x "${LLVM_ROOT}/bin/clang-23"
    test -d "${LLVM_ROOT}/lib/clang/23"

    # Upstream documents that its LLVM 23.1.1 lld/llvm-mt binaries use ICU 70.
    # Keep that compatibility library private to the build; never replace
    # Fedora 44's system ICU libraries.
    ICU_DEB="%{_builddir}/libicu70_70.1-2_${ICU_DEB_ARCH}.deb"
    ICU_URL="${ICU_MIRROR}/pool/main/i/icu/libicu70_70.1-2_${ICU_DEB_ARCH}.deb"
    curl --fail --show-error --location --retry 3 "${ICU_URL}" --output "${ICU_DEB}"
    printf '%s  %s\n' "${ICU_SHA256}" "${ICU_DEB}" | sha256sum --check -
    ICU_ROOT="%{_builddir}/llvm-icu70"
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
    test -e "${ICU_LIB_DIR}/libicuuc.so.70"
    test -e "${ICU_LIB_DIR}/libicui18n.so.70"

    export LD_LIBRARY_PATH="${ICU_LIB_DIR}:${LD_LIBRARY_PATH:-}"
    export PATH="${LLVM_ROOT}/bin:${PATH}"
fi
export BUN_TOOLCHAIN_LLVM="${LLVM_ROOT}"
CLANG_LLVM_MAJOR="$(clang --version | sed -n '1s/.*version \([0-9][0-9]*\).*/\1/p')"
RUST_LLVM_MAJOR="$(rustc --version --verbose | sed -n 's/^LLVM version: \([0-9][0-9]*\).*/\1/p')"
if [[ "${CLANG_LLVM_MAJOR}" != "23" || "${RUST_LLVM_MAJOR}" != "23" ]]; then
    printf 'Bun requires matching LLVM 23 toolchains; clang=%s rustc=%s\n' \
        "${CLANG_LLVM_MAJOR:-unknown}" "${RUST_LLVM_MAJOR:-unknown}" >&2
    exit 1
fi
printf 'Verified matching toolchain majors: clang LLVM %s, rustc LLVM %s\n' \
    "${CLANG_LLVM_MAJOR}" "${RUST_LLVM_MAJOR}"

git clone --filter=blob:none --no-checkout https://github.com/oven-sh/WebKit.git vendor/WebKit
bun run sync-webkit-source
bun run build:release:local
bun scripts/export-relinking-command.ts
python3 scripts/test-relinking-build.py
scripts/build-relinking-bundle.sh "%{_builddir}/bun-relinking-bundle.tar.zst"

%install
install -Dpm0755 build/release-local/bun %{buildroot}%{_bindir}/bun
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
build/release-local/bun -e 'if (1 + 1 !== 2) process.exit(1)'
test -s "%{_builddir}/bun-relinking-bundle.tar.zst"

%files
%dir %{_licensedir}/%{name}
%{_bindir}/bun
%license %{_licensedir}/%{name}/LICENSE.md

%files relinking
%{_datadir}/bun/relinking/bun-%{version}-%{_arch}.tar.zst
%doc %{_docdir}/%{name}-relinking/README.md
%license %{_licensedir}/%{name}-relinking

%changelog
* Fri Dec 18 2026 Ehab El-Gedawy <ehabsas@gmail.com> - 1.5.0-1
- Build Bun and JavaScriptCore from source.
- Ship the application object files and relinking metadata required for LGPL-covered components.
- Test a modified JavaScriptCore object and relink before producing the package.
