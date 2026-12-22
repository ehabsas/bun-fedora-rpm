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
Release:        1%{?dist}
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

BuildRequires:  clang
BuildRequires:  cmake
BuildRequires:  cpio
BuildRequires:  curl
BuildRequires:  dnf-plugins-core
BuildRequires:  gcc-c++
BuildRequires:  git
BuildRequires:  golang
BuildRequires:  gzip
BuildRequires:  libatomic-static
BuildRequires:  libicu-devel
BuildRequires:  libstdc++-static
BuildRequires:  libtool
BuildRequires:  lld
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
BuildRequires:  llvm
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
# Bun's pinned Rust nightly embeds LLVM 23. Fedora 44 still ships LLVM 22,
# so fetch Fedora 45's native LLVM 23 RPM toolchain and extract it privately.
# This avoids changing the Fedora 44 buildroot or linking against Fedora 45
# runtime libraries. Fedora 45 uses its native LLVM 23 packages.
LLVM_ROOT=/usr
if [[ "$(rpm -E '%{?fedora}')" == "44" ]]; then
    LLVM_RPM_DIR="%{_builddir}/llvm23-rpms"
    LLVM_EXTRACT_DIR="%{_builddir}/llvm23-extract"
    LLVM_BIN_DIR="${LLVM_EXTRACT_DIR}/usr/lib64/llvm23/bin"
    mkdir -p "${LLVM_RPM_DIR}" "${LLVM_EXTRACT_DIR}"

    dnf -y download --releasever=45 --resolve \
        --destdir="${LLVM_RPM_DIR}" clang llvm lld

    shopt -s nullglob
    LLVM_RPMS=("${LLVM_RPM_DIR}"/*.rpm)
    if [[ "${#LLVM_RPMS[@]}" -eq 0 ]]; then
        echo "Failed to download Fedora 45 LLVM 23 RPMs." >&2
        exit 1
    fi
    for llvm_rpm in "${LLVM_RPMS[@]}"; do
        rpm_arch="$(rpm -qp --qf '%{ARCH}' "${llvm_rpm}")"
        rpm_name="$(rpm -qp --qf '%{NAME}' "${llvm_rpm}")"
        if [[ "${rpm_arch}" != "%{_arch}" ]]; then
            continue
        fi
        # Extract only LLVM toolchain packages. --resolve also downloads
        # system dependencies (including glibc); extracting those into this
        # private tree can shadow the Fedora 44 runtime libraries.
        if [[ ! "${rpm_name}" =~ ^(clang|llvm|lld)(-|$) ]]; then
            continue
        fi
        rpm2cpio "${llvm_rpm}" | (
            cd "${LLVM_EXTRACT_DIR}"
            cpio --extract --make-directories --quiet --no-absolute-filenames
        )
    done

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
Release:        1%{?dist}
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

BuildRequires:  clang
BuildRequires:  cmake
BuildRequires:  cpio
BuildRequires:  curl
BuildRequires:  dnf-plugins-core
BuildRequires:  gcc-c++
BuildRequires:  git
BuildRequires:  golang
BuildRequires:  gzip
BuildRequires:  libatomic-static
BuildRequires:  libicu-devel
BuildRequires:  libstdc++-static
BuildRequires:  libtool
BuildRequires:  lld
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
BuildRequires:  llvm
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
# Bun's pinned Rust nightly embeds LLVM 23. Fedora 44 still ships LLVM 22,
# so fetch Fedora 45's native LLVM 23 RPM toolchain and extract it privately.
# This avoids changing the Fedora 44 buildroot or linking against Fedora 45
# runtime libraries. Fedora 45 uses its native LLVM 23 packages.
LLVM_ROOT=/usr
if [[ "$(rpm -E '%{?fedora}')" == "44" ]]; then
    LLVM_RPM_DIR="%{_builddir}/llvm23-rpms"
    LLVM_EXTRACT_DIR="%{_builddir}/llvm23-extract"
    LLVM_BIN_DIR="${LLVM_EXTRACT_DIR}/usr/lib64/llvm23/bin"
    mkdir -p "${LLVM_RPM_DIR}" "${LLVM_EXTRACT_DIR}"

    dnf -y download --releasever=45 --resolve \
        --destdir="${LLVM_RPM_DIR}" clang llvm lld

    shopt -s nullglob
    LLVM_RPMS=("${LLVM_RPM_DIR}"/*.rpm)
    if [[ "${#LLVM_RPMS[@]}" -eq 0 ]]; then
        echo "Failed to download Fedora 45 LLVM 23 RPMs." >&2
        exit 1
    fi
    for llvm_rpm in "${LLVM_RPMS[@]}"; do
        rpm2cpio "${llvm_rpm}" | (
            cd "${LLVM_EXTRACT_DIR}"
            cpio --extract --make-directories --quiet --no-absolute-filenames
        )
    done

    test -x "${LLVM_BIN_DIR}/clang"
    LLVM_ROOT="${LLVM_EXTRACT_DIR}/toolchain"
    mkdir -p "${LLVM_ROOT}/bin" "${LLVM_ROOT}/lib"
    ln -sfn "${LLVM_EXTRACT_DIR}/usr/lib64/clang" "${LLVM_ROOT}/lib/clang"
    for llvm_tool in "${LLVM_BIN_DIR}"/*; do
        [[ -x "${llvm_tool}" ]] || continue
        ln -sfn "${llvm_tool}" "${LLVM_ROOT}/bin/$(basename "${llvm_tool}")"
    done
    export LD_LIBRARY_PATH="${LLVM_EXTRACT_DIR}/usr/lib64/llvm23/lib:${LLVM_EXTRACT_DIR}/usr/lib64:${LD_LIBRARY_PATH:-}"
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
