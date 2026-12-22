# bun-fedora-rpm

Automated Fedora RPM packaging for [Bun](https://github.com/oven-sh/bun), targeting Fedora 44/45 and x86_64/aarch64.

## Install

```bash
sudo dnf copr enable ehabsas/bun
sudo dnf install bun
```

COPR: https://copr.fedorainfracloud.org/coprs/ehabsas/bun/

## Release pipeline

> **Publication is currently blocked.** The repository is being migrated from upstream prebuilt binaries to a source build that creates a relinking bundle. The gate stays closed until an independent JavaScriptCore modification/relink test passes on both x86_64 and aarch64. Do not change `packaging/relinking-status` to `verified` merely to re-enable publishing.

GitHub Actions resolves upstream Bun releases, generates the RPM changelog from GitHub release and commit history, downloads the pinned Bun source archive plus checksum-verified bootstrap archives for x64 and aarch64, and packages them into **one universal SRPM**. The bootstrap binaries are build tools only; they are not installed as the packaged Bun executable.

The GitHub Release contains that single SRPM, the exact SPEC, upstream-derived changelog, build metadata, and SHA256SUMS. After publishing the release, GitHub Actions submits the same SRPM to COPR for Fedora 44/45 on x86_64 and aarch64.

**GitHub Actions stops as soon as COPR accepts the submission.** It does not poll COPR, wait for builds, verify their results, or download binary RPMs. COPR owns all four binary builds and their publication.

If COPR submission fails, retry **Actions → Submit Bun SRPM to COPR** with the existing version. The existing GitHub Release/SRPM are reused; no local rebuild is needed.

## Packaging and LGPL relinking

The COPR SPEC builds Bun with upstream's `release-local` profile, compiling JavaScriptCore from the WebKit source revision pinned by that Bun release. A separate `bun-relinking` subpackage is designed to carry:

- Bun and WebKit source, with their license notices.
- C/C++ object files, including JavaScriptCore and Bun's JSC bindings.
- Rust `.rlib` archives used by the final link.
- Link response files, compiler commands, and the exact linker/strip commands exported from Bun's build graph.

The source build and bundle-generation path has been implemented, but it is **not yet declared compliant**. The publication gate remains blocked until the bundle has been extracted, a JavaScriptCore source change has been compiled into replacement objects, the supplied link command has successfully relinked Bun, and the resulting binary passes runtime checks on both supported architectures.

Configure repository secrets: COPR_LOGIN, COPR_TOKEN, COPR_USERNAME, COPR_PROJECT. Never commit credentials.
