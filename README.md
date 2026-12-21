# bun-fedora-rpm

Automated Fedora RPM packaging for [Bun](https://github.com/oven-sh/bun), targeting Fedora 44/45 and x86_64/aarch64.

## Install from COPR

```bash
sudo dnf copr enable ehabsas/bun
sudo dnf install bun
```

COPR project: https://copr.fedorainfracloud.org/coprs/ehabsas/bun/

## Fully automated release pipeline

A single **Build and publish Bun RPM** workflow runs the local build and GitHub Release stages. COPR publication is a separate reusable workflow and can be retried independently.

1. Resolve the latest stable upstream release from GitHub (or use the manually selected version).
2. If the GitHub Release tag already exists, skip the build entirely. Existing releases are never rebuilt implicitly; use the explicit **force** option only when a rebuild is intended.
3. Generate the RPM changelog from the actual upstream GitHub release and complete commit history, then validate the SPEC and changelog.
4. Build Fedora 44 and 45 RPMs for x86_64 and aarch64. Fedora 44 jobs also produce architecture-specific SRPMs.
5. Verify all expected local RPM/SRPM files, generate SHA256 checksums, and publish the GitHub Release immediately. COPR status does not gate GitHub publication.
6. Commit the generated `bun.spec` to `main`.
7. Only after GitHub publication succeeds, invoke **Publish Bun release to COPR**. It downloads the SRPMs from the GitHub Release, submits both architectures, monitors all four chroots, and verifies public repository metadata and RPM downloads.

If COPR fails, the GitHub Release and its assets remain published. Retry COPR only by running **Actions → Publish Bun release to COPR → Run workflow** with the existing version. This retry downloads the already-published SRPMs; it does not rebuild Bun or recreate the GitHub Release.

A release that already exists is not rebuilt automatically, even if a previous COPR attempt failed. A missing SRPM in an existing release is reported as an error instead of silently starting another build.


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
