# bun-fedora-rpm

Automated Fedora RPM packaging for [Bun](https://github.com/oven-sh/bun), targeting Fedora 44/45 and x86_64/aarch64.

## Install from COPR

```bash
sudo dnf copr enable ehabsas/bun
sudo dnf install bun
```

COPR project: https://copr.fedorainfracloud.org/coprs/ehabsas/bun/

## Fully automated release pipeline

A single **Build and publish Bun RPM** workflow runs the complete release process. It is scheduled every six hours and can also be started manually with an optional Bun version.

1. Resolve the latest stable release from the official upstream GitHub Releases API (or use the manually selected version).
2. Generate the RPM changelog from the actual upstream GitHub release and complete commit history. The generator fails closed if it cannot prove the full commit range or find meaningful user-facing changes.
3. Validate the generated SPEC and changelog, then use that exact SPEC as the input for all build jobs.
4. Build Fedora 44 and 45 RPMs for x86_64 and aarch64. Fedora 44 jobs also produce architecture-specific SRPMs.
5. Submit the x86_64 and aarch64 SRPMs to COPR for their matching Fedora 44/45 chroots.
6. Poll all four COPR chroots until each reaches a terminal state. Any failed, canceled, skipped, or timed-out chroot fails the workflow. A successful state is not enough: the workflow also verifies that each expected Bun RPM is recorded by COPR and its result URL is downloadable.
7. Only after all four COPR results pass, publish the RPMs, SRPMs, generated SPEC, changelog, metadata, and SHA256 checksums as assets of the GitHub Release.
8. Commit the generated `bun.spec` and its changelog to `main` after the release assets have been published successfully.

There is no changelog PR or manual merge gate. The release workflow does not publish partial GitHub Releases when a local build or COPR chroot fails. The same workflow can be rerun manually; completed releases with all expected assets and the matching committed SPEC are skipped unless **force** is selected.

## Build model

This project packages the official prebuilt Bun Linux archive with Fedora's native `rpmbuild`. Bun is not compiled from source. The upstream archive SHA256 digest is checked against GitHub release asset metadata before packaging.

## Upstream-derived RPM changelog

The RPM `%changelog` is generated from GitHub itself, not Bun's blog or static text files:

- GitHub Releases API identifies the selected stable release and publication date.
- GitHub Compare API establishes the merge base with the previous stable release.
- GitHub Commits API is paginated back to that exact merge base.
- User-facing commit subjects are grouped into features/improvements, bug fixes, and performance.
- A new dated entry is prepended while all previous RPM changelog entries are preserved.

No fabricated fallback summaries or silently incomplete commit ranges are accepted.

## COPR setup

Enable these chroots in the COPR project:

- `fedora-44-x86_64`
- `fedora-45-x86_64`
- `fedora-44-aarch64`
- `fedora-45-aarch64`

Configure these GitHub Actions repository secrets:

- `COPR_LOGIN`
- `COPR_TOKEN`
- `COPR_USERNAME`
- `COPR_PROJECT`

Never commit COPR credentials.

## Local build

Run from a Fedora 44 or 45 environment:

```bash
bash scripts/build-rpm.sh 1.5.0 x86_64 45 false
```

Arguments are `VERSION ARCH FEDORA_VERSION MAKE_SRPM`. Set `GITHUB_TOKEN` to avoid the unauthenticated GitHub API rate limit.

## Important notes

- RPM builds package the official upstream binaries; they do not compile Bun.
- Every release contains four binary RPMs and two architecture-specific SRPMs.
- RPM signing is not configured.
