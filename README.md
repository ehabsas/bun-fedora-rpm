# bun-fedora-rpm

Automated Fedora RPM packaging for [Bun](https://github.com/oven-sh/bun), targeting Fedora 44/45 and x86_64/aarch64.

## Build model

This project packages the official prebuilt Bun Linux archive with Fedora's native `rpmbuild`. Bun is not compiled from source. Fedora 44 and 45 binary RPMs are built for x86_64 and aarch64; Fedora 44 jobs also produce architecture-specific SRPMs for COPR.

## Upstream-derived RPM changelog

The RPM `%changelog` is generated from GitHub itself, not hand-maintained release-note files:

1. GitHub Releases API identifies the selected stable release, its publication date, and the previous stable release.
2. GitHub Compare API establishes the exact merge base for the two release tags.
3. The GitHub Commits API is paginated from the new release tag back to that merge base. The generator fails if it cannot reach the merge base, so a partial history is never presented as complete.
4. Commit subjects are filtered conservatively to omit obvious test, CI, documentation, formatting, refactoring, and internal-only work. Remaining user-facing changes are grouped into features/improvements, bug fixes, and performance.
5. The new dated RPM entry is prepended to `bun.spec`; earlier entries are retained. Duplicate versions are not added twice.

No static changelog text files, blog scraping, or invented fallback summaries are used. The source is the upstream GitHub repository's release and commit history. If the commit history does not provide enough confidently user-facing changes, generation fails and the update PR is not opened.

The scheduled/manual **Update Bun RPM changelog from upstream GitHub** workflow creates or updates a pull request for the `bun.spec` change. It does not push directly to `main`. The RPM build also generates a temporary SPEC from the same GitHub data and validates its version/changelog before building.

## GitHub Actions

- The changelog updater checks upstream every six hours and can be run manually for a specific version.
- The release workflow builds Fedora 44/45 RPMs for x86_64/aarch64.
- GitHub Releases receive RPMs, SRPMs, SHA256 checksums, and build metadata.
- Fedora 44 architecture-specific SRPMs are submitted to the configured COPR project.

## COPR setup

Enable these chroots where available:

- `fedora-44-x86_64`
- `fedora-45-x86_64`
- `fedora-44-aarch64`
- `fedora-45-aarch64`

Configure repository secrets: `COPR_LOGIN`, `COPR_TOKEN`, `COPR_USERNAME`, and `COPR_PROJECT`. Never commit COPR credentials.

## Install from COPR

```bash
sudo dnf copr enable ehabsas/bun
sudo dnf install bun
```

COPR project: https://copr.fedorainfracloud.org/coprs/ehabsas/bun/

## Local build

Run from a Fedora 44 or 45 environment:

```bash
bash scripts/build-rpm.sh 1.5.0 x86_64 45 false
```

Arguments are `VERSION ARCH FEDORA_VERSION MAKE_SRPM`. The generator needs network access to the GitHub API; set `GITHUB_TOKEN` to avoid the unauthenticated API rate limit.

## Important notes

- RPM builds package the official upstream binaries; they do not compile Bun.
- Upstream archive SHA256 digests are checked against GitHub release asset metadata.
- RPM signing is not configured.
