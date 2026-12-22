# bun-fedora-rpm

Automated Fedora RPM packaging for [Bun](https://github.com/oven-sh/bun), targeting Fedora 44/45 and x86_64/aarch64.

## Install
```bash
sudo dnf copr enable ehabsas/bun
sudo dnf install bun
```
COPR: https://copr.fedorainfracloud.org/coprs/ehabsas/bun/

## Release pipeline

GitHub Actions resolves upstream Bun releases, generates the RPM changelog from GitHub release and commit history, downloads and verifies both official Linux binaries (x64 and aarch64), and packages both into **one architecture-independent SRPM**.

The GitHub Release contains that single SRPM, the exact SPEC, upstream-derived changelog, build metadata, and SHA256SUMS. After publishing the release, GitHub Actions submits the same SRPM to COPR for Fedora 44/45 on x86_64 and aarch64.

**GitHub Actions stops as soon as COPR accepts the submission.** It does not poll COPR, wait for builds, verify their results, or download binary RPMs. COPR owns all four binary builds and their publication.

If COPR submission fails, retry **Actions → Submit Bun SRPM to COPR** with the existing version. The existing GitHub Release/SRPM are reused; no local rebuild is needed.

## Packaging model

Bun is packaged from upstream prebuilt binaries, not compiled from source. The SRPM carries both architecture archives and the SPEC selects the matching archive at build time.

Configure repository secrets: COPR_LOGIN, COPR_TOKEN, COPR_USERNAME, COPR_PROJECT. Never commit credentials.
