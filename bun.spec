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
git config --global --add safe.directory '*'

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
* Fri Dec 18 2026 Ehab El-Gedawy <ehabsas@gmail.com> - 1.5.0-2
- Features and improvements:
  - bundler: close gaps in the overwrite check, and three smaller fixes (d4cd817)
  - AsyncLocalStorage, memory, CommonJS order, and fixes for --aot (4461ea3)
  - dev server: don't resend unchanged modules in a hot update (74c5b57)
  - bake: let import.meta.hot.accept handle assets and source imports (dbe2e57)
  - Support source phase imports in bun build, --aot and the dev server (20acd78)
  - undici: add `interceptors.decompress` and `EnvHttpProxyAgent.compose` to the built-in module (74c166f)
  - install: `bun update <name> -r` rewrites the range of an npm: alias (4349670)
  - compile: default to production, add --development, skip .env and bunfig.toml (88728d4)
  - compile: add --no-compile-runtime and --aot-program-file (f26ea9b)
  - quic: update session ticket handling and add five lsquic patches (5569bb0)
  - Add source phase imports for WebAssembly: `import source`, `import.source()` (543c02a)
  - Take slices, references and typed handles in 28 more exports (dd28a63)
  - Add LIFETIME_BOUND to borrowing string and crypto APIs (83f1258)
  - Handle six inputs that crashed or gave a wrong result (2c7a219)
  - Shrink structs that earlier ownership changes made larger (f53dfc2)
  - Add --hardened-malloc: keep kinds of allocations at different addresses (379e8ce)
  - tls: add pskCallback and pskIdentityHint (adfa89a)
  - malloc: lazy zeroing, out-of-memory recovery and deadlock fixes (5c59d76)
  - Bun.Image: add maxBytes to jpeg(), which fits a JPEG to a size in bytes (408c1ad)
  - process.stdout._handle: add ref(), unref() and hasRef() (f5e8f62)
  - Type the timer, immediate and abort handle pointers (257e8c9)
  - Add zip support: Bun.Archive, node:zlib and bun upgrade (bc97b3a)
  - pm diff: show a carriage return unless it is known to change nothing (d29fabb)
  - ipc: disconnect() delivers a handle that is still queued (5bb9620)
  - pm diff: -w does not hide spacing that changes what runs (ed682e9)
  - Rewrite the --explain report around warnings and fixes (239b506)
  - windows: resolve names with GetAddrInfoW on the work pool (ef59106)
  - AOT: the two changes that the engine pin needs (7ce96de)
  - node:crypto: hash a string given to Hmac#update without a Buffer (342ce8d)
  - Take the pointer-to-reference constructors away from JSC handles (618c254)
  - Give socket handles an owner and a lifetime (6037662)
  - Type the BoringSSL handles and the calls that take them (9f0b413)
  - Fourteen fixes: splitting, async stack frames, macOS sockets and fs.watch, install, stdin, cjs, vm, s3, http, Windows listeners, dns (0a9bbf5)
  - redis: a database that the server refuses rejects connect(), and nothing is written to database 0 (64c9d09)
  - ipc: on macOS a handle waits for room in a full channel (70ea645)
  - Bun.diff: add ignoreCase, ignoreWhitespace and stripTrailingCr, and harden util.diff and bun pm diff (99db7b2)
  - blob: five fixes to Bun.file() reads, Bun.write() and file copies (f19207c)
  - blob: a job that waits is a typed handle, and the IO thread keeps it by key (d372232)
  - ipc: fifteen fixes to re-entry, handles and the lifetime of the channel (476428f)
  - icu: add five ubidi functions (993d430)
  - Add Bun.diff (3eb8a1b)
  - blob: three fixes to how a job waits for a descriptor (74d8f30)
  - Update trusted dependencies (fee33bc)
  - Refuse --aot with --bytecode, and compiler fixes (b116ab7)
  - fs: rmdir calls rmdir again, and two mkdtemp fixes (dc4a34e)
  - sys: correct which syscall wrappers are safe (0dff10a)
  - sys, windows: Win32 wrappers take terminated strings and slices, and return owned handles (13f8c59)
  - bindings: system handles and native addons have owners (5f3f8fe)
  - jsc: event loop keep-alives and VM handle references have owners (bdd1a6a)
  - crypto: BoringSSL handles, thread pool jobs and root certificates have owners (180e171)
  - napi, uv: threadsafe functions, async work and handles are shared, not mutably borrowed (4c3eeb4)
  - Rename unclear items, delete leftovers and correct false comments (7bdc114)
  - timer, jsc, install: timers, strong handles and task counts are released by Drop (87521aa)
  - tar: follow-up fixes for npm mode (3a133b5)
  - spawn, windows: pipes, libuv handles and requests are owned (1ae1ed5)
  - AOT: the text of functions stored as it is, and fixes of plain Bun (9098897)
  - AOT: update the engine; stores in defaults of parameters, paths that stores rule out (741769c)
  - AOT: bun compile, build output, module mocks, fixes and new names (89452d2)
  - Fixes in node:net, node:http, node:http2, node:stream, node:quic, node:worker_threads, node:crypto and Bun.password (675ee5b)
  - X509Certificate, Bun.password and Bun.CryptoHasher: a fifth batch of crypto fixes (5e08ec1)
  - node:crypto, webcrypto: a fourth batch of Node compatibility fixes (01ec085)
  - node:crypto, webcrypto: a third batch of Node compatibility fixes (cee9dd9)
  - node:crypto, webcrypto, tls: more Node compatibility fixes (89fbb78)
  - node:crypto, webcrypto: assorted Node compatibility fixes (bc55d56)
  - fs: add windowsHandle option to file streams (73a2043)
  - css: consolidate the open CSS parser fixes (7942008)
  - bun_core::String can no longer borrow (fixes a source-map name use-after-free) (8a0e49e)
  - Build with Bun 1.4.4, update Node.js to 26.12.1 (1917b1a)
- Bug fixes:
  - Fix data lost at the close of a connection, Bun.write() with a part of a file, and file:// imports in bun build (9749a87)
  - js_printer: fix source map and memory regressions from #50396 (6bb1cde)
  - bundler: fix plugin regressions from #50396 (ec0f14b)
  - zstd: Fix 2-3x larger output with a dictionary at levels 13-22 (6bdc464)
  - Fix happy-dom leaks and realm bugs under bun test --isolate (462b40d)
  - tty: Fix consola and clack text prompts losing typed input (0b3bf48)
  - js_parser: fix folding and dead code regressions from #50396 (e1a1659)
  - Fix the build: include limits.h in loop.c (420020c)
  - Fix connection timeouts on busy servers: drop the 50 ms accept limit (070881a)
  - Fix regressions in the parser and the bundler (084c01e)
  - bundler: fix source map and metafile bugs from #50396 (4d4fe1f)
  - bundler: fix --no-bundle speed and memory regressions (417f370)
  - js_parser: fix CommonJS, await and comment regressions in bundles (400deb1)
  - js_parser: fix macro, --define and --drop regressions from #50396 (88074c3)
  - js_parser: fix decorator metadata import regressions from #50396 (25eab9d)
  - bundler: fix var hoisting and async bytecode chunks (53a60af)
  - bundler: fix wrong output from #50396 (a69416d)
  - bundler: fix chunk order and export regressions (348aff1)
  - js_parser: fix `this` of functions imported from a file with "var module" (4cec363)
  - Fix `delete` of a variable in a bundle that starts with "use strict" (ff4c857)
  - js_parser: fix a SyntaxError from require() in dead code (5cf842c)
  - bun test: fix --isolate sometimes keeping a finished file in memory (7520137)
  - bundler: fix the default import of "bun" in cjs and iife output (1e1b217)
  - resolver: fix regressions from #50396 (c091784)
  - js_parser: fix block function, JSX and --changed regressions (afed630)
  - js_parser: fix inlining regressions from #50396 (3c614b7)
  - css: fix regressions from #50396 (a673d6a)
  - Fix a crash in Error.captureStackTrace inside async functions (b0d1662)
  - js_parser: fix which removed code makes a file CommonJS (b3abc93)
  - Fix `delete` of a constant and a private name after a number in minified output (7b369c8)
  - js_parser: fix `await++` on a variable named await in cjs and iife bundles (2ceecf4)
  - Fix the "too little stack" panic in Bun.build({ dts: true }) (b0169db)
  - Fix crash when loading axios or follow-redirects after Babel has run (ad6e524)
  - Fix bundler plugin, dev server and HTTP/3 bugs (93c11ed)
  - Five breaking changes and seven bug fixes for Bun 1.5 (4b56a6d)
  - Fix regressions in the parser, bun test's stack traces and --aot under Rosetta (e4c5b09)
  - Fix the Windows build (4981b65)
  - bake: fix development server regressions from #50396 (5801014)
  - js_printer: fix regressions from #50396 (fffaf3b)
  - bundler: fix external export star order and minified enum keys (cb9ded0)
  - Fix crashes and mocks with --aot, and node-fetch's compress option (a1b386d)
  - sys: fix crashes under PRoot (Termux), remove rustix (0764190)
  - bun check: fix false errors and stale incremental results (fa489ee)
  - fmt: fix line endings in repeated CSS declarations and in TOML (1344db1)
  - fetch: fix redirect and Alt-Svc bugs of HTTP/3 (c11bfdf)
  - bun bake: fix useId(), getStaticPaths and edits to data functions of React pages (b4903e8)
  - Fix three crashes in N-API, HTTP/3 and --hot (3dd8430)
  - bun check: reuse saved results in another checkout, and fix four false errors (97f65bc)
  - Fix five crashes: test discovery, resolver, bun:jsc, --no-bundle, N-API (390ff3d)
  - Fix three lifetime bugs in N-API, EventEmitter and node:crypto (82f591e)
  - streams: fix what arrayBuffer(), bytes() and text() answer for string and invalid chunks (7a1fb17)
  - Bun.serve: fix idleTimeout: 0 and content-length: 0 over HTTP/3 (98404e6)
  - Bun.write: reject when a direct stream caught the error of its flush() (2c21b10)
  - Fix 43 more mordant findings (ab8007b)
  - Fix a race in transpile jobs, the markdown copy and a flaky cluster test (bbc10a2)
  - cron: fix lost jobs and the this value of scheduled() (ad7cf4d)
  - Bun.Image: fix the placeholder of thin images and after resize() (cda477b)
  - Bun.serve: fix duplicate Content-Type and Content-Length of a 204 (5031162)
  - bun check: fix errors about declarations that share a name (0652902)
  - Fix four bugs in markdown, the dev server, cluster and bun test --isolate (5229734)
  - bun check: fix false errors, and don't check files twice (3786cb6)
  - bun check: fix a crash on a computed key of an invalid type (a3a0123)
  - aot: fix front-end rewrites that changed what a program does (daa0f7e)
  - aot: fix modules that an executable fails to load (ed52768)
  - aot: fix aborts and a wrong binding in direct eval (14ee338)
  - aot: fix broken source text from Function.prototype.toString() (ba308b8)
  - aot: fix five compiler crashes on valid programs (a17abd0)
  - release: bring back the Notify Sentry job, and fix it (aa7a9a7)
  - malloc: fix a missed remote free and remaining regressions (71d6998)
  - malloc: fix idle CPU use and memory that is not reused or returned (fdefac4)
  - windows: fix a crash with VPN clients that hook SetFileCompletionNotificationModes (8fb87df)
  - malloc: fix regressions from the new allocator (3dd184c)
  - Fix the build (b05d24e)
  - aot: keep exports that a program reads, fix --obfuscate regressions (a2ad925)
  - bun check: smaller, faster with threads, and fixes for a crash and a hang (707db32)
  - Fix bun bake --help, and @ in plugin namespaces under --aot (6d3f350)
  - bun test: fix two regressions since 1.4.5 (supertest with done, a lost error) (15acd4b)
  - Fix operator new with a small alignment returning null to system libraries on macOS (81c4a35)
  - Fix follow-ups to #46528 in HTTP, socket, fetch and build code (3996a5a)
  - css: fix color math, fallbacks and declaration order (047bee0)
  - css: fix color-mix() hues outside 0..360 and color-scheme parsing (9586a7a)
  - Worker: fix the build, remove the loop kind argument that #49991 deleted (87cb532)
  - Add Windows regression tests for a Bun.file() read that is the only pending work (a1dabbf)
  - install: fix a panic when an optional peer reaches a package first (0dda94d)
  - windows: fix hangs when connecting to a busy named pipe (f6320c2)
  - fmt: wake the thread that takes files; fix two AOT log tests (5f4f49c)
  - windows: fix spawning packaged apps by their full path (a949686)
  - AOT and bun check: fix module loading, test runs and errors that depend on threads (eb0ed8a)
  - install: write the strings of the lockfile in one pass, and fix the id of a prerelease download (84bca40)
  - install: fix a panic on a $name override in a migration (f713c23)
  - aot: fix builds that never end or overflow the stack while built-ins are resolved (e192713)
  - Fix wrong answers of --aot builds, node:http and left-out code (80c1473)
  - redis: throw for URL credentials that do not decode to UTF-8, fix the pipelining flag and the scheme error (bfda778)
  - Bun.diff.parsePatch: fix a throw for commit messages with a line of = or * (2c2fca0)
  - Bun.diff: fix hangs, aborts and wrong patches, and use less memory (dac8e3b)
  - redis: fix lost and corrupted arguments, add increx() (08763cd)
  - paths: fix Windows regressions from the path type (622c311)
  - threading: fix lost wake-ups in the futex Condition (4ba1e77)
  - Crash reports: signed return addresses of compiled code; update WebKit (bd0219e)
  - postgres: the handshake and the request pipeline are enums without JS types, with 9 bug fixes (7bc51bb)
  - image: fix the build by passing the Vec to create_buffer (bff47c9)
  - webview, cli, event loop, crash handler: statics are owned or written once (7f52d04)
  - bundler, dev server: fix plugin resolution, module identity and dropped directives (85351f6)
  - dns, event loop, threading, quic: fix three use-after-frees between threads; initialize lsquic once (b48179a)
  - http2: streams are borrowed from the parser; fix use-after-frees when a Duplex write re-enters (d4796b2)
  - AOT: frames of built-ins, options, crash reports, files that throw, bound functions of node:fs (9dfd5e3)
  - bun check: fix named-file globals, add --no-follow-imports (6e9db87)
  - css: fix layer ordering bugs left after #47797 (cd40cef)
  - crash handler: take the signature off a saved return address on arm64 (129f3c7)
  - Fix the debug build: include FunctionCodeBlock.h in BunPlugin.cpp (d70e177)
  - Fix false alarms in the scan behind `compile-trim-capabilities.test.ts` (377e942)
  - Fix the build of bun_bundler with the test_support feature (e64b59d)
  - crash handler: give `CrashReason` the lifetime of its panic message (60ca742)
  - Replace HdrHistogram with safe Rust and fix `node:perf_hooks` histograms (99ee03e)
  - Fix use-after-free of `BuildMessage.position.file`: real lifetimes for `Source`, `Path`, `ImportRecord` and resolve results (98a4365)
  - bunx: fix the .bin link of a native dependency in more cases (5734941)
  - release: fix the Homebrew job and a flaky Docker download (b6a5ece)
- Performance:
  - Parse classes faster and with less stack (f74fee3)
  - Parse classes and print statements a little faster (bec7522)
  - AOT: better support for bundled code, faster starts, smaller --trim (c432405)
  - Leaner AOT builds, and bun check faster with threads (99bb664)
  - Compile the JavaScript printer once: a smaller Bun and faster builds (339f910)
  - Cheaper AOT builds, faster compiled servers and a smaller Bun (096a7a8)
  - sourcemap: write mappings and columns faster (5cd9e20)
  - Faster low levels and streams for zlib, Brotli and zstd; keep the async context in zlib callbacks (39b4945)
  - Faster zlib, Brotli and zstd; remove the second inflater (9952656)
  - Decode short Latin-1 text, and text that is not, faster (d2aab8f)
- Upstream GitHub release: https://github.com/oven-sh/bun/releases/tag/bun-v1.5.0

* Fri Dec 18 2026 Ehab El-Gedawy <ehabsas@gmail.com> - 1.5.0-1
- Build Bun and JavaScriptCore from source.
- Ship the application object files and relinking metadata required for LGPL-covered components.
- Test a modified JavaScriptCore object and relink before producing the package.
