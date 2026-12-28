# Putting this on GitHub (first time)

This folder is a complete, ready-to-commit repository. All of this is done
with GitHub Desktop and github.com. No command line is needed.

## 1. Add the folder to GitHub Desktop

1. Put the `tempest-console` folder where you keep your repositories.
2. GitHub Desktop → **File → Add local repository…** → choose the folder.
3. It will say *"This directory does not appear to be a Git repository"* →
   click **create a repository** → keep the name `tempest-console`, leave
   *Initialize with README* **unticked** (there already is one), Git ignore
   *None*, License *None* → **Create repository**.
4. In the left panel, check the changed files, type a summary such as
   `Tempest Console v1.0.0`, and click **Commit to main**.

## 2. Publish it

1. Click **Publish repository** (top bar).
2. Name: `tempest-console`. Description: *Weather station console for the
   WeatherFlow Tempest: live dashboard, history, Weather Display-compatible
   website files and weather-network uploads.*
3. Untick **Keep this code private** if you want it public, then
   **Publish repository**.

## 3. One-time settings on github.com

1. Open the repository on github.com → **Settings → Actions → General** →
   *Workflow permissions* → **Read and write permissions** → **Save**.
2. Front page → the ⚙ next to **About**:
   - Topics: `weatherflow`, `tempest`, `weather-station`,
     `weather-display`, `saratoga-weather`, `cwop`, `wunderground`,
     `windows`, `docker`
   - Tick **Releases** and **Packages**.
3. **Settings → General → Social preview** → upload
   `docs/brand/icon-1024.png` (optional).
4. **Settings → Code security → Private vulnerability reporting → Enable**
   (`SECURITY.md` points people there).

## 4. The first release

Publishing pushes `tempest_console/__init__.py` for the first time, which
starts the **Release** workflow for v1.0.0. Watch it under **Actions**.
After about 10 minutes, **Releases** shows v1.0.0 with the Windows, Docker
and source zips.

If it didn't start, go to **Actions → Release → Run workflow**.

After the first Docker image is published, make it public: your profile →
**Packages** → `tempest-console` → **Package settings** → **Change
visibility → Public**.

From then on, follow [RELEASING.md](RELEASING.md) for each new version.
