%global debug_package %{nil}

Name:           bun
Version:        1.5.0
Release:        1%{?dist}
Summary:        Fast JavaScript runtime, package manager, bundler and test runner
License:        MIT AND LGPL-2.0-only AND Apache-2.0 AND BSD-2-Clause AND BSD-3-Clause AND IJG AND ISC AND LGPL-2.1-only AND Zlib AND Apache-2.0 WITH LLVM-exception
URL:            https://bun.sh/
Packager:       Ehab El-Gedawy <ehabsas@gmail.com>

ExclusiveArch:  x86_64 aarch64

Source0:        bun-%{version}-source.tar.gz
Source1:        build-relinking-bundle.sh
Source2:        export-relinking-command.ts
Source3:        README.relinking.md
Source4:        test-relinking-build.py

BuildRequires:  clang23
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
BuildRequires:  lld23
BuildRequires:  perl
BuildRequires:  perl-Math-BigInt
BuildRequires:  pkgconf-pkg-config
BuildRequires:  python3
BuildRequires:  sed
BuildRequires:  tar
BuildRequires:  which
BuildRequires:  llvm23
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
install -Dpm0755 %{SOURCE1} scripts/build-relinking-bundle.sh
install -Dpm0644 %{SOURCE2} scripts/export-relinking-command.ts
install -Dpm0644 %{SOURCE3} README.relinking.md
install -Dpm0644 %{SOURCE4} scripts/test-relinking-build.py

%build
set -Eeuo pipefail

# Use the exact Node.js version and checksums pinned by this Bun source tree.
read -r NODE_VERSION NODE_SHA256 NODE_ARCH < <(python3 - <<'PY'
import re
from pathlib import Path

source = Path("scripts/build/ci-images/spec.ts").read_text(encoding="utf-8")
start = source.index("nodejs: {")
end = source.index("\n  },", start)
block = source[start:end]
version = re.search(r'version: "([^"]+)"', block).group(1)
rpm_arch = "%{_arch}"
if rpm_arch == "x86_64":
    key, node_arch = "linux-x64", "x64"
elif rpm_arch == "aarch64":
    key, node_arch = "linux-aarch64", "arm64"
else:
    raise SystemExit(f"Unsupported architecture: {rpm_arch}")
sha = re.search(rf'"{re.escape(key)}": "([0-9a-f]{{64}})"', block).group(1)
print(version, sha, node_arch)
PY
)

NODE_TARBALL="node-v${NODE_VERSION}-linux-${NODE_ARCH}.tar.gz"
NODE_URL="https://nodejs.org/dist/v${NODE_VERSION}/${NODE_TARBALL}"
NODE_TMP="%{_builddir}/${NODE_TARBALL}"
curl --fail --show-error --location --retry 3 "${NODE_URL}" --output "${NODE_TMP}"
printf '%s  %s\n' "${NODE_SHA256}" "${NODE_TMP}" | sha256sum --check -
tar -xzf "${NODE_TMP}" -C "%{_builddir}"
NODE_DIR="%{_builddir}/node-v${NODE_VERSION}-linux-${NODE_ARCH}"

# Bun's build graph asks for a 'bun' command for its fetch CLI. In npm/Node
# mode, this wrapper runs those TypeScript build tools on the pinned Node.js.
NODE_HOME="%{_builddir}/node-home"
WRAPPER_DIR="${NODE_HOME}/.bun/bin"
mkdir -p "${WRAPPER_DIR}"
printf '#!/usr/bin/env bash\nexec "%s" --experimental-strip-types --disable-warning=MODULE_TYPELESS_PACKAGE_JSON "$@"\n' \
    "${NODE_DIR}/bin/node" > "${WRAPPER_DIR}/bun"
chmod 0755 "${WRAPPER_DIR}/bun"
export HOME="${NODE_HOME}"
export PATH="${WRAPPER_DIR}:${NODE_DIR}/bin:${PATH}"

export CARGO_HOME="%{_builddir}/.cargo"
export RUSTUP_HOME="%{_builddir}/.rustup"
mkdir -p "${CARGO_HOME}" "${RUSTUP_HOME}"
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --no-modify-path --profile minimal --default-toolchain none
export PATH="${CARGO_HOME}/bin:${PATH}"
RUST_TOOLCHAIN="$(sed -nE 's/^[[:space:]]*channel[[:space:]]*=[[:space:]]*"([^"]+)".*/\1/p' rust-toolchain.toml)"
test -n "${RUST_TOOLCHAIN}"
rustup toolchain install "${RUST_TOOLCHAIN}" --profile minimal --component rust-src --no-self-update
export RUSTUP_TOOLCHAIN="${RUST_TOOLCHAIN}"

WEBKIT_PIN="$(sed -nE 's/^[[:space:]]*export const WEBKIT_VERSION = "([^"]+)";.*/\1/p' scripts/build/deps/webkit.ts)"
test -n "${WEBKIT_PIN}"
git clone --filter=blob:none --no-checkout https://github.com/oven-sh/WebKit.git vendor/WebKit
git -C vendor/WebKit fetch --tags origin
git -C vendor/WebKit checkout --detach "${WEBKIT_PIN}"

node --experimental-strip-types --disable-warning=MODULE_TYPELESS_PACKAGE_JSON \
    scripts/build.ts --profile=release-local --build-dir=build/release-local --package-manager=npm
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
