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
- Source RPM builds require network access: the build fetches the pinned Rust nightly, temporary Bun bootstrap, and (on Fedora 44) the pinned LLVM/ICU archives, in addition to normal build dependencies. This pipeline is designed for network-enabled COPR builders; it is not currently an offline build recipe for Fedora's official build infrastructure.
- The same SRPM is submitted to all four COPR chroots: Fedora 44/45 × x86_64/aarch64.

## GitHub Actions release pipeline

The **Fully automated Bun RPM release** workflow:

1. Resolves the requested or latest stable upstream Bun version and checks whether its GitHub Release already exists.
2. Generates and tests the RPM changelog from upstream GitHub release and commit history.
3. Builds one universal SRPM in Fedora 44.
4. Publishes a GitHub Release containing the SRPM, generated SPEC, upstream-derived changelog, build metadata, and SHA256 checksums.
5. Submits that exact SRPM to COPR for all four target chroots.

The workflow checks upstream hourly from 04:00 Cairo time onward, when the relinking publication gate changes on `main`, or manually through **Actions → Fully automated Bun RPM release**. Scheduled checks skip a release only when `COPR-SUCCESS-<release>.json` confirms all four chroots and public RPM metadata. If a previous submission has a durable COPR build ID, the next run resumes monitoring that same build without rebuilding or resubmitting the SRPM. A manual run accepts an optional version and a `force` option; `force` creates a fresh SRPM and increments the RPM Release whenever an SRPM for that upstream version already exists.

**COPR submission is asynchronous, but it is monitored.** GitHub Actions waits for all four chroots to reach terminal states, retries temporary COPR API/network errors within the monitor, and then verifies that both `bun` and `bun-relinking` RPMs for the exact version-release are present in public repository metadata and downloadable. Only after all checks pass does it attach `COPR-SUCCESS-<release>.json` to the GitHub Release. If monitoring is interrupted, a later scheduled run resumes only when the durable submission record contains the existing COPR build ID. A terminal COPR failure is recorded and permanently blocks reuse of that SRPM; a new attempt requires `force` and a newly built SRPM with a higher RPM Release. If the submission state is missing or ambiguous, automation fails closed and requires manual reconciliation.

The reusable **Submit Bun SRPM to COPR** workflow is not manually dispatchable. COPR submission is intentionally initiated only by the release resolver, which enforces the release identity and duplicate-submission safeguards.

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
