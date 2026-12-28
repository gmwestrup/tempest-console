# Changelog

All notable changes to Tempest Console are listed here.
Write new notes under **[Unreleased]**. `tools/bump_version.py X.Y.Z` turns them
into the next version's section, and the release uses that section as its notes.

## [Unreleased]

## [1.0.0] - 2026-12-28

First public release.

### Live station console
- Listens to the Tempest hub's local UDP broadcasts (port 50222), so live
  data keeps flowing when the internet is down.
- Dashboard: temperature, feels-like, wind compass updated every 3 seconds,
  pressure with 3-hour trend, rain (rate, today, yesterday, 24 h, month,
  year), humidity and dew point, UV, solar and brightness, lightning, and
  station and hub health.
- Tempest forecast (hourly and 10-day) using a personal access token.
- History graphs from 6 hours to 1 year, with CSV export.
- Monthly and yearly climate summaries, printable.
- Alerts for nearby lightning, high gusts, freezing or hot temperatures and
  heavy rain, as Windows pop-ups and dashboard banners.
- All readings stored in a local SQLite database.

### Lightning
- Lightning counts come from Tempest's validated cloud data when a token is
  set. The local broadcast includes false strikes from electrical
  interference. Earlier raw counts are cleaned up on first run.

### Weather Display replacement for Saratoga-template websites
- Produces `clientraw.txt` (178 fields), `clientrawhour.txt`,
  `clientrawdaily.txt` and `testtags.php` (about 800 tags) in Weather
  Display's formats.
- Draws Weather Display-style 24/48/72-hour, month-to-date and daily GIF
  graphs.
- Writes NOAA monthly reports, the monthly history page and `dailyreport.htm`.
- FTP/FTPS upload on three schedules: live, regular and nightly.
- Imports Weather Display log files and fills gaps from Tempest's cloud
  history.
- `tools/compare_wd.py` compares the app's `clientraw.txt` with Weather
  Display's, field by field.

### Weather networks
- Uploads to Weather Underground (including Rapid Fire), PWSweather, CWOP,
  AWEKAS, Windy, OpenWeatherMap, Weathercloud, MeteoMap and Met Office WOW,
  plus a custom URL for any other network.

### Other
- Template-based "Web Feed" files for any website that takes an uploaded
  text file.
- Windows program (`TempestConsole.exe`) and Docker image for NAS / Linux hosts.
