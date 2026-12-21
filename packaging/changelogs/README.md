# Upstream release notes

Add one plain-text file per Bun release as `VERSION.txt`, for example
`1.5.0.txt`.

Each file must begin with the upstream publication date, followed by a blank
line and the complete upstream release notes:

```text
Upstream-Release-Date: 2026-12-18

Paste the complete upstream release notes here without shortening them.
```

Keep the upstream note content and its original order intact. The RPM
changelog generator adds the Fedora packaging entry under Ehab El-Gedawy and
then embeds the release notes. Files are sorted by semantic version, newest
first. Do not use Git commit history or rpmautospec to create package
changelogs.

For Bun 1.5.0, the canonical upstream release notes are:
https://bun.com/blog/release-notes/bun-v1.5.0
