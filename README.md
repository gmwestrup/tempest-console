<p align="center">
  <img src="docs/brand/icon-256.png" alt="Tempest Console" width="128">
</p>

<h1 align="center">Tempest Console</h1>

<p align="center">
  <img alt="Version 1.1.0" src="https://img.shields.io/badge/version-1.1.0-4CC2FF">
  <img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-4CC2FF">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-1B2733">
  <img alt="Windows" src="https://img.shields.io/badge/windows-supported-1B2733">
  <img alt="Docker" src="https://img.shields.io/badge/docker-ready-1B2733">
</p>

<p align="center"><b>A focused weather station console for the WeatherFlow Tempest.</b><br>
Live dashboard, history and climate reports, your own weather website, and
uploads to the weather networks, all from one small program that talks
directly to your Tempest hub.</p>

![Live dashboard](docs/images/live.png)

## What it is

Programs like Weather Display have supported almost every weather station
ever made, and their settings grew to match. Tempest Console does the same
jobs for **one** station, the Tempest, and nothing else:

- **Live console.** Temperature, wind (updated every 3 seconds), pressure
  trend, rain, humidity, UV and solar, lightning, station health and the
  Tempest forecast.
- **Records.** Every minute is saved, with graphs from 6 hours to a year,
  monthly and yearly climate summaries, records and CSV export.
- **Your website.** It can produce the same files Weather Display uploads
  (`clientraw.txt`, `testtags.php`, NOAA reports, graphs). Websites built on
  them, such as the popular Saratoga templates, keep working unchanged. It can
  also upload any text file you design from a template.
- **Weather networks.** Weather Underground (including Rapid Fire),
  PWSweather, CWOP, AWEKAS, Windy, OpenWeatherMap, Weathercloud, MeteoMap,
  Met Office WOW, or any other site through a custom URL.
- **Alerts.** Nearby lightning, high gusts, freezing or hot temperatures and
  heavy rain, as Windows pop-ups and dashboard banners, and on your phone
  through the free ntfy app, Discord or Telegram.
- **Weather warnings.** US National Weather Service watches and warnings for
  your location, as a banner and a phone alert.
- **No gaps.** If the PC was off, the missing minutes are filled in from your
  Tempest account automatically, and history is filled back to the day the
  station was registered.

It runs as a Windows program or as a Docker container on a NAS, Raspberry Pi
or other Linux box.

## How it works (short version)

```
 Tempest sensor ──radio──▶ Tempest hub ──UDP broadcast, port 50222──▶ Tempest Console
                                │                                       │  SQLite database (every minute)
                                └──▶ Tempest cloud ◀── forecast,        │  dashboard  http://127.0.0.1:8650
                                                       validated        ├─▶ your website (FTP)
                                                       lightning,       └─▶ weather networks (HTTP / APRS)
                                                       history backfill
```

1. The Tempest hub broadcasts every reading on your home network: wind
   every 3 seconds, everything else every minute. Tempest Console listens
   for those broadcasts, so live data keeps flowing even when your internet
   is down.
2. Each reading is stored in a local database and shown on the dashboard
   straight away.
3. If you add a Tempest **access token**, Tempest Console also uses
   WeatherFlow's cloud. That gives you the forecast and **validated
   lightning**, because the hub's raw lightning includes false strikes from
   electrical interference. It also fills any gaps in your history from
   your Tempest account automatically.
4. On schedules you choose, it builds your website files and FTPs them, and
   sends your readings to each weather network you turn on.

The full explanation is in [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md).

## Screenshots

| History | Climate reports |
|---|---|
| ![History](docs/images/history.png) | ![Reports](docs/images/reports.png) |
| **Website files (Weather Display format)** | **Weather networks** |
| ![Web Feed](docs/images/web-feed.png) | ![Networks](docs/images/networks.png) |

A Weather Display-style graph drawn by Tempest Console for a Saratoga site:

<img src="docs/images/wd-24hour-graph.png" alt="24 hour graph" width="300">

| **Weather warnings banner** | **Phone alerts & automatic history** |
|---|---|
| ![NWS warnings](docs/images/nws-banner.png) | ![Alert settings](docs/images/settings-alerts.png) |

## Getting started

### Windows (easiest)

1. Download `tempest-console-windows-vX.Y.Z.zip` from the
   [latest release](../../releases/latest) and unzip it somewhere permanent,
   for example `C:\Tempest Console`.
2. Right-click **`allow_firewall.bat`** and choose **Run as administrator**
   (once). This lets Windows receive the hub's broadcasts.
3. Run **`TempestConsole.exe`**. Live readings appear within a minute.
4. Optional: run **`start_with_windows.bat`** so it runs in the background
   whenever you sign in.

### Docker / NAS

```bash
docker compose -f docker/docker-compose.yml up -d
```

Then open `http://<host>:8650`. Host networking is required; see
[docker/README.md](docker/README.md).

### First-time settings

Open **Settings** and enter:

- **Station ID and access token** (from tempestwx.com → Settings → Data
  Authorizations). These turn on the forecast and validated lightning, and
  fill in your latitude, longitude and elevation.
- Your **units** (°F/°C, mph/km/h/m/s/knots, inHg/mb, in/mm).

Everything else is optional. Full steps, including building from source,
are in [docs/INSTALL.md](docs/INSTALL.md).

## Moving from Weather Display

Tempest Console can take over everything a Weather Display-based website
relies on. It can also import your Weather Display log files, so reports and
records continue without a gap. Run both side by side, compare the results
with `tools/compare_wd.py`, then switch. See
[docs/WEATHER_DISPLAY.md](docs/WEATHER_DISPLAY.md).

## Documentation

| | |
|---|---|
| [INSTALL.md](docs/INSTALL.md) | Windows, Docker and from-source installation; first-time setup; troubleshooting |
| [HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) | Data flow, storage, schedules, lightning validation, units |
| [WEATHER_DISPLAY.md](docs/WEATHER_DISPLAY.md) | Website files, history import, side-by-side comparison, switch-over |
| [NETWORKS.md](docs/NETWORKS.md) | What each weather network needs and how often it's sent |
| [RELEASING.md](docs/RELEASING.md) | How new versions are released (maintainers) |
| [SECURITY.md](SECURITY.md) | The dashboard has no login. Read this before opening it to your network |

## Project status

Tempest Console was written to replace Weather Display at one real station
running a Saratoga-template website. It's been checked against Weather
Display's own output and against a simulated hub (`tools/simulate_hub.py`).
Other website templates and networks are welcome. See
[CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT for Tempest Console's own code. Bundled and installed third-party
components keep their own licenses; see [NOTICE.md](NOTICE.md). Tempest
Console is an independent project and isn't affiliated with
WeatherFlow-Tempest, Inc. or the authors of Weather Display.
