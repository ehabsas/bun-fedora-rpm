# bun-fedora-rpm

Automated Fedora RPM packaging for [Bun](https://github.com/oven-sh/bun), targeting Fedora 44/45 and x86_64/aarch64.

## Build model

This project downloads the official prebuilt Bun Linux archive for the target architecture and packages it with Fedora's native `rpmbuild`. **Bun is not compiled from source and `bun build` is not used.**

The build produces binary RPMs for Fedora 44 and 45. Fedora 44 jobs additionally produce architecture-specific SRPMs for COPR submission. The SRPM contains the official upstream binary archive and license as sources, and COPR performs the Fedora RPM packaging step.

## Automatic changelog

The SPEC keeps the Fedora-style placeholder:

```spec
%changelog
%autochangelog
```

The build script installs `rpmautospec`, runs `rpmautospec generate-changelog` from the checked-out packaging Git repository, and expands the generated entries into a build-only copy of the SPEC before invoking `rpmbuild`. GitHub Actions checks out the repository with `fetch-depth: 0`, because a shallow checkout does not provide the complete commit history needed for changelog generation.

The script verifies the generated SRPM changelog with `rpm -qp --changelog`; it fails if no dated entries are present or if the placeholder remains unresolved. Changelog entries are based on Git commit summaries, authors, and timestamps. Write user-facing commit subjects, and add `[skip changelog]` on a separate commit-message line for commits that should not appear in the package changelog.

## GitHub Actions

- Weekly scheduled build and manual `workflow_dispatch` build.
- Manual input accepts a Bun version such as `1.4.4`; empty input resolves the latest upstream release.
- Native x86_64 and aarch64 runners build Fedora 44 and Fedora 45 RPMs.
- GitHub Releases receive RPMs, SRPMs, SHA256 files, changelog verification output, and build metadata.
- Fedora 44 architecture-specific SRPMs are submitted to the configured COPR project.

## COPR setup

Create a COPR project and enable these chroots where available:

- `fedora-44-x86_64`
- `fedora-45-x86_64`
- `fedora-44-aarch64`
- `fedora-45-aarch64`

Configure these GitHub Actions repository secrets:

| Secret | Description |
|---|---|
| `COPR_LOGIN` | COPR API login |
| `COPR_TOKEN` | COPR API token |
| `COPR_USERNAME` | COPR owner / username |
| `COPR_PROJECT` | Full COPR project reference, including owner (for example `ehabsas/bun`) |

Never commit the COPR token. The workflow writes it to a temporary configuration file with restrictive permissions.

## Install from COPR

Enable the official `ehabsas/bun` COPR repository and install Bun:

```bash
sudo dnf copr enable ehabsas/bun
sudo dnf install bun
```

To refresh and upgrade Bun later:

```bash
sudo dnf upgrade --refresh bun
```

To remove Bun:

```bash
sudo dnf remove bun
```

COPR project: https://copr.fedorainfracloud.org/coprs/ehabsas/bun/

## Local build script

Run from the repository root in a Fedora 44 or 45 environment with Git access to the full checkout:

```bash
bash scripts/build-rpm.sh 1.4.4 x86_64 44 true
```

Arguments are `VERSION ARCH FEDORA_VERSION MAKE_SRPM`. Set `MAKE_SRPM` to `true` to also create and verify an SRPM.

## Important notes

- The build script expects the repository checkout, including `.git`, to be mounted at `/work`.
- The upstream release API must expose a SHA-256 digest for the selected binary archive; the script verifies it before packaging.
- The initial COPR build should be reviewed before broad distribution.
- RPM signing is not configured by this project.
