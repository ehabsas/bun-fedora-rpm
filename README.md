# bun-fedora-rpm

Automated Fedora RPM packaging for [Bun](https://github.com/oven-sh/bun), targeting Fedora 44/45 and x86_64/aarch64.

## Install

```bash
sudo dnf copr enable ehabsas/bun
sudo dnf install bun
```

To install the LGPL relinking materials (source, object files, and exact relink instructions):

```bash
sudo dnf install bun-relinking
```

COPR: https://copr.fedorainfracloud.org/coprs/ehabsas/bun/

## Release pipeline

> **Publication is currently blocked.** The source-build and relinking-test path is in place, but the gate stays closed until the independent JavaScriptCore modification/relink test passes on all four Fedora 44/45 and x86_64/aarch64 combinations. Do not change `packaging/relinking-status` to `status = "verified"` merely to re-enable publishing.

GitHub Actions resolves upstream Bun releases, generates the RPM changelog from GitHub release and commit history, and packages the pinned Bun source archive plus packaging helpers into **one universal SRPM**. The SRPM carries a `BOOTSTRAP-SHA256SUMS` manifest, whose two architecture digests are copied from GitHub release metadata during SRPM creation. It does not contain an upstream prebuilt Bun executable.

During the COPR build, the SPEC temporarily downloads the matching upstream Bun executable as a build-only bootstrap, verifies its SHA256 against the checksum manifest carried in the SRPM, and uses it to run Bun's own build scripts. COPR does not need to call the GitHub API for this verification. That temporary bootstrap is outside the source tree and is not included in the SRPM, runtime RPM, or relinking subpackage. The installed Bun executable is built from source with JavaScriptCore compiled from the pinned WebKit source.

The GitHub Release contains that single SRPM, the exact SPEC, upstream-derived changelog, build metadata, and SHA256SUMS. After publishing the release, GitHub Actions submits the same SRPM to COPR for Fedora 44/45 on x86_64 and aarch64.

**GitHub Actions stops as soon as COPR accepts the submission.** It does not poll COPR, wait for builds, verify their results, or download binary RPMs. COPR owns all four binary builds and their publication.

If COPR submission fails, retry **Actions → Submit Bun SRPM to COPR** with the existing version. The existing GitHub Release/SRPM are reused; no local rebuild is needed.

## Packaging and LGPL relinking

The COPR SPEC builds Bun with upstream's `release-local` profile, compiling JavaScriptCore from its pinned WebKit source. A separate `bun-relinking` subpackage is designed to carry:

- Bun and WebKit source, with their license notices.
- C/C++ object files, including JavaScriptCore and Bun's JSC bindings.
- Rust `.rlib` archives used by the final link.
- Link response files, compiler commands, and the exact linker/strip commands exported from Bun's build graph.

The SPEC also performs a relinking regression test: it changes a JavaScriptCore source file, recompiles its object, relinks Bun using the supplied response files and commands, runs the resulting binary, then restores and relinks the original source before packaging.

The packaging path is implemented but is **not yet declared compliant**. The publication gate remains blocked until the validation workflow succeeds for all four Fedora 44/45 and x86_64/aarch64 combinations.

Run **Actions → Validate Bun LGPL relinking bundle** to build and test the source RPM in all four target chroots. This workflow does not publish a GitHub Release or submit anything to COPR.

Configure repository secrets: COPR_LOGIN, COPR_TOKEN, COPR_USERNAME, COPR_PROJECT. Never commit credentials.
