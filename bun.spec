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
BuildRequires:  curl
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
# Fedora 44 ships LLVM 22; Fedora 45 ships LLVM 23. Use the distro toolchain on each target.
export BUN_TOOLCHAIN_LLVM=/usr/bin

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
