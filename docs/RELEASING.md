# Releasing a new version

Releases are automatic. You change the version, push, and GitHub builds
everything.

## Every release, in three steps

1. **Describe the change.** Add your notes under `## [Unreleased]` in
   `CHANGELOG.md`.
2. **Bump the version.** In GitHub Desktop choose *Repository → Open in
   Command Prompt* and run:
   ```
   python tools/bump_version.py 1.0.1
   ```
   This sets the version in `tempest_console/__init__.py` (the one place it
   lives), updates the README badge, and turns your `[Unreleased]` notes
   into a dated `## [1.0.1]` section.
3. **Commit to `main` and push** (GitHub Desktop: *Commit to main*, then
   *Push origin*).

Wait about 10 minutes, then check **Actions** (*Release*, then *Publish
Docker image*, should turn green) and **Releases** on the repository's
front page.

## What happens automatically

| When | Workflow | Result |
|---|---|---|
| Every push and pull request | **CI** | Compiles and tests on Python 3.10 and 3.12, checks the workflow and compose files, test-builds the Docker image |
| Version changed in `tempest_console/__init__.py` | **Release** | Tests → builds `TempestConsole.exe` on Windows → makes `tempest-console-windows-vX.Y.Z.zip`, `tempest-console-docker-vX.Y.Z.zip`, `tempest-console-github-vX.Y.Z.zip` → creates release and tag `vX.Y.Z` with the changelog section as notes |
| New tag `vX.Y.Z` (started by Release) | **Publish Docker image** | `ghcr.io/<owner>/tempest-console:X.Y.Z` and `:X.Y` (amd64 + arm64) |
| Push to `main` | **Publish Docker image** | `ghcr.io/<owner>/tempest-console:latest` |

Each zip's file name carries the version; the folder inside is always just
`tempest-console`. If a release for that version already exists, Release
does nothing, so ordinary pushes never create duplicates.

## One-time settings on GitHub

- **Settings → Actions → General → Workflow permissions → Read and write
  permissions.**
- After the first Docker publish: your profile → **Packages** →
  `tempest-console` → **Package settings** → **Change visibility →
  Public**, so a NAS can pull it without logging in.

## Fixing a release

- **Re-run:** *Actions → Release → Run workflow* builds the release for the
  current version if it doesn't exist yet.
- **Redo a broken release:** delete the release *and* its tag (Releases →
  the release → *Delete*; Code → Tags → delete `vX.Y.Z`), then run the
  workflow again.
- **"is not X.Y.Z"**: `__version__` in `tempest_console/__init__.py` must
  look like `1.2.3`. Use `tools/bump_version.py`.
- **403 when creating the release**: fix *Workflow permissions* (above).
- **Release exists but no versioned Docker image**: *Actions → Publish
  Docker image → Run workflow*, and pick the tag `vX.Y.Z` under *Use
  workflow from*.
