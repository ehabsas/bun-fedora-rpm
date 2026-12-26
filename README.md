# bun-fedora-rpm

Automated Fedora RPM packaging for [Bun](https://github.com/oven-sh/bun), built from upstream source for Fedora 44 and 45 on **x86_64** and **aarch64**.

The project publishes one architecture-independent source RPM (SRPM). COPR builds the four architecture/distribution-specific binary RPM variants from that same SRPM.

## Install from COPR

Enable the repository and install Bun:

```bash
sudo dnf copr enable ehabsas/bun
sudo dnf install bun
```

Install the separately packaged LGPL relinking materials when needed:

```bash
sudo dnf install bun-relinking
```

Upgrade or remove Bun:

```bash
sudo dnf upgrade --refresh bun
sudo dnf remove bun
```

COPR project: https://copr.fedorainfracloud.org/coprs/ehabsas/bun/

## Build and packaging design

- Bun is built from the pinned upstream source archive using the upstream `release-local` build profile.
- JavaScriptCore is compiled from the pinned WebKit source; the installed executable is not an upstream prebuilt binary.
- The SRPM includes the source archive, packaging helpers, and a `BOOTSTRAP-SHA256SUMS` manifest containing the upstream checksums for both bootstrap architectures.
- During the RPM build, the SPEC downloads the matching upstream Bun executable as a temporary build-only bootstrap, verifies it against the SRPM manifest, and uses it to run Bun's build scripts. The bootstrap is not installed and is not included in the SRPM or relinking subpackage.
- Fedora 44 uses the pinned upstream LLVM 23.1.1 toolchain and a private ICU 70 compatibility library. Fedora 45 uses its system LLVM toolchain. The SPEC checks that Clang and Rust use the expected LLVM major version.
- The same SRPM is submitted to all four COPR chroots: Fedora 44/45 × x86_64/aarch64.

## GitHub Actions release pipeline

The **Fully automated Bun RPM release** workflow:

1. Resolves the requested or latest stable upstream Bun version and checks whether its GitHub Release already exists.
2. Generates and tests the RPM changelog from upstream GitHub release and commit history.
3. Builds one universal SRPM in Fedora 44.
4. Publishes a GitHub Release containing the SRPM, generated SPEC, upstream-derived changelog, build metadata, and SHA256 checksums.
5. Submits that exact SRPM to COPR for all four target chroots.

The workflow checks upstream on an hourly schedule from 04:00 Cairo time onward, when the relinking publication gate changes on `main`, or manually through **Actions → Fully automated Bun RPM release**. Scheduled checks keep retrying until a `COPR-SUCCESS-${RPM_RELEASE}.json` marker confirms all four chroots and the public RPM metadata. A manual run accepts an optional version and a `force` option; a forced rebuild after a successful publication increments the RPM Release number so DNF can see it as an upgrade.

**COPR submission is asynchronous, but it is monitored.** GitHub Actions waits for all four chroots to reach terminal states, retries temporary COPR API/network errors, and then verifies that both `bun` and `bun-relinking` RPMs for the exact version-release are present in public repository metadata and downloadable. Only after all checks pass does it attach `COPR-SUCCESS-${RPM_RELEASE}.json` to the GitHub Release. A failed or interrupted COPR build leaves that marker absent, so the next scheduled run retries rather than treating the GitHub Release as complete.

If submission needs to be retried after a GitHub Release already exists, run **Actions → Submit Bun SRPM to COPR** with that release's version and the RPM release number in its SRPM filename (usually `1`). The workflow reuses the matching SRPM attached to the existing GitHub Release; it does not rebuild Bun.

## LGPL relinking materials and validation

The `bun-relinking` subpackage provides the materials intended to allow relinking after changes to LGPL-covered components, including:

- Bun and WebKit source trees and their license notices.
- C/C++ object files, including JavaScriptCore and Bun's JavaScriptCore bindings.
- Rust archives used by the final link.
- Link response files, compiler commands, and the linker/strip commands exported from Bun's build.

The packaging test modifies a JavaScriptCore source file, recompiles the affected object, relinks Bun using the exported commands and response files, runs the resulting binary, and restores/relinks the original source before packaging.

The publication gate is currently recorded as **verified** in `packaging/relinking-status`, based on validation run [#51363764460](https://github.com/ehabsas/bun-fedora-rpm/actions/runs/51363764460). That run passed the SRPM build and the binary/relinking validation on all four Fedora 44/45 x86_64/aarch64 targets. This is a record of the project's packaging validation; it is not a third-party legal certification.

Run **Actions → Validate Bun LGPL relinking bundle** to execute the complete validation:

- Lint GitHub Actions workflows and check shell/Python syntax.
- Run the changelog regression tests and parse the SPEC.
- Build one SRPM.
- Rebuild the binary and relinking RPMs from that SRPM in all four target chroots, including the JavaScriptCore object rebuild/relink test.

This validation workflow does **not** publish a GitHub Release or submit a build to COPR. It runs on relevant pushes and pull requests, or can be started manually with a Bun version.

The separate **Validate RPM changelog** workflow is retained for an isolated manual changelog/package validation run.

## Repository secrets

Configure these GitHub Actions repository secrets for COPR publishing:

- `COPR_LOGIN`
- `COPR_TOKEN`
- `COPR_USERNAME`
- `COPR_PROJECT`

Never commit COPR credentials or tokens to the repository.
