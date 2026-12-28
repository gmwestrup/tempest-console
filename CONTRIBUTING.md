# Contributing

Thanks for taking a look. Tempest Console was built to replace Weather
Display for one real Tempest station and its website, so the most useful
contributions come from other real stations and real websites.

## Most useful things to send

1. **A file your website expects that doesn't match.** If your site reads
   Weather Display's files, run both programs side by side and attach the
   output of `python tools/compare_wd.py <WD clientraw.txt> <ours>`.
   For `testtags.php`, include the tag name, what Weather Display printed and
   what Tempest Console printed.
2. **A weather network that rejects uploads.** Say which network, and
   paste the reply shown on its card in the **Networks** tab. Remove keys
   and passwords first.
3. **Odd data from your station.** A few raw UDP lines help. Run
   `python tools/simulate_hub.py --help` to see the packet layout, or capture
   them with any UDP listener on port 50222.

## Code layout

| Where | What |
|---|---|
| `tempest_console/engine.py` | UDP listener, live state, alerts, forecast |
| `tempest_console/store.py` | SQLite storage (all values metric) |
| `tempest_console/wx.py` | UDP message decoding, derived values, unit conversion |
| `tempest_console/lightning.py` | Validated lightning from the Tempest cloud |
| `tempest_console/services.py` | Weather network uploads |
| `tempest_console/feeds.py` | Template "Web Feed" files + FTP upload |
| `tempest_console/importer.py` | Weather Display log import, Tempest cloud backfill |
| `tempest_console/wd/` | Everything Weather Display-compatible: clientraw, testtags, reports, graphs, publisher |
| `tempest_console/web.py` + `templates/` + `static/` | Dashboard and JSON API |
| `windows/` | Build and helper scripts for Windows |
| `docker/` | Dockerfile and compose file |

See [`docs/HOW_IT_WORKS.md`](docs/HOW_IT_WORKS.md) for how the pieces fit
together.

## Ground rules

- Store **metric** values. Convert to display units only on the way out.
- Never put a real station's IDs, keys, passwords, coordinates, website or
  FTP details into the repository. `tests/test_smoke.py` checks for the
  obvious ones.
- Add or extend a test in `tests/test_smoke.py` for anything you fix.
- Run `python tests/test_smoke.py` (or `python -m pytest tests`) before
  opening a pull request. CI runs it on Python 3.10 and 3.12 and builds the
  Docker image.
- Don't make the app send anything to a network or website the user hasn't
  turned on.
