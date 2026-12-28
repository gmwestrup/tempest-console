# How Tempest Console works

## The big picture

```mermaid
flowchart LR
    S[Tempest sensor] -- radio --> H[Tempest hub]
    H -- "UDP broadcast<br/>port 50222" --> E
    H -- internet --> C[(Tempest cloud)]
    C -- "forecast · validated lightning<br/>· history backfill" --> E

    subgraph TC[Tempest Console]
      E[Engine<br/>listener + live state] --> DB[(weather.db<br/>SQLite)]
      E --> UI[Dashboard<br/>:8650]
      DB --> UI
      DB --> WD[Weather Display<br/>file builder]
      DB --> F[Web Feed<br/>templates]
      E --> N[Network<br/>uploader]
    end

    WD -- FTP/FTPS --> W[Your website]
    F -- FTP/FTPS --> W
    N -- "HTTP / APRS" --> NET[Weather Underground, CWOP,<br/>Windy, AWEKAS, ...]
```

Tempest Console is one Python program with a small built-in web server. The
"app window" is that web page shown in a desktop window (pywebview). The
Docker edition is the same program without the window.

## 1. Getting the readings

The Tempest hub broadcasts JSON messages on the local network to UDP port
**50222**:

| Message | How often | Contains |
|---|---|---|
| `rapid_wind` | every 3 s | instant wind speed and direction (drives the compass) |
| `obs_st` | every minute | everything: wind lull/avg/gust, pressure, temperature, humidity, light, UV, solar, rain in the last minute, lightning count and distance, battery |
| `evt_precip` | when rain starts | timestamp |
| `evt_strike` | per lightning strike | distance, energy |
| `device_status` / `hub_status` | every minute | signal strength, voltage, firmware, sensor faults |

The engine (`engine.py`) listens for these. `wx.py` turns them into named
values, and every `obs_st` minute is written to the database. Because this
data never leaves your network, live readings continue when the internet is
down. Only the forecast and cloud-validated lightning pause.

## 2. Storing them

Everything goes into `weather.db` (SQLite) **in metric units**: °C, m/s,
hPa, mm and km. Units are only converted for display, reports and uploads,
so changing units never affects stored data.

| Table | Holds |
|---|---|
| `obs` | one row per minute: the full `obs_st` reading |
| `strikes` | individual lightning strikes |
| `events` | rain starts, alerts, lightning, upload errors (the Events tab) |
| `daily` | a cached summary per finished day (highs/lows with times, totals, averages) so records over many years stay fast |

## 3. Turning readings into weather

Several values aren't measured directly but worked out (`wx.py`,
`wd/calc.py`):

- **Sea-level pressure.** The sensor reports station pressure, which is
  adjusted using your elevation.
- **Dew point, heat index, wind chill, feels-like, humidex, apparent
  temperature, wet bulb, cloud base.** These use the standard formulas
  (NWS, Environment Canada, Australian BoM).
- **Rain rate.** Rain in the last 10 minutes, scaled to an hourly rate.
- **Pressure trend.** The change over 3 hours: more than ±1 hPa is
  Rising or Falling.
- **Daily, monthly and yearly rain.** Added up from the per-minute rain.
  Days run from local midnight.
- **Sun and moon.** Sunrise/sunset, twilight, solar elevation and
  theoretical clear-sky radiation are computed from latitude and longitude.
  With the optional `ephem` package, moon rise/set, phases and equinoxes
  are exact.

## 4. Lightning: why the cloud is used

The hub's local lightning data is the sensor's **raw** output, which
includes false strikes from electrical interference (furnace igniters,
appliances, LED drivers). WeatherFlow checks every strike on its servers
and drops the false ones before the Tempest app shows them.

When a token is set and *Lightning data* is *Tempest cloud*,
`lightning.py`:

- every **2 minutes** reads the station's validated strike counts (last 1 h
  and 3 h) and the last strike's time and distance. A new strike is logged
  and can raise an alert.
- every **10 minutes** replaces the last 3 hours of strike counts in the
  database with the cloud's validated ones.
- once, on first run, does the same clean-up for everything already
  recorded.

Raw `evt_strike` messages are then ignored.

## 5. The dashboard

`web.py` serves the page and a JSON API. The page gets live updates as a
stream (Server-Sent Events): a new minute, a wind sample, a strike, an
alert. History graphs, reports and the Events list are read from the
database when you open their tab.

## 6. Outputs and their schedules

| Output | Module | Schedule |
|---|---|---|
| Forecast refresh | `engine.py` | every 15 min (5+ allowed) |
| Weather Display live file `clientraw.txt` | `wd/publisher.py` | every 15–60 s |
| Weather Display regular files: `testtags.php`, `clientrawhour/daily.txt`, 24/48/72-hour and month graphs, NOAA report, `dailyreport.htm` | `wd/publisher.py` | every 5 min or more |
| Weather Display daily files: yesterday's `YYYYMMDD.gif`, `<Month><Year>.htm`, the month's NOAA report | `wd/publisher.py` | a couple of minutes after midnight |
| Web Feed templates | `feeds.py` | each feed's own interval, 5 min or more |
| Weather networks | `services.py` | each network's own interval (see [NETWORKS.md](NETWORKS.md)) |
| Database housekeeping | `engine.py` | hourly (only if *Keep history* is set) |

Every website file is also saved locally in the data folder's `website\`
folder, whether or not uploading is on. The Web Feed panel links to each
one, so you can see exactly what was or would be sent.

Weather-network uploads are skipped when the latest reading is more than
10 minutes old. If the station goes quiet, the networks don't keep receiving
its last reading.

## 7. Weather Display compatibility

The `wd/` package recreates Weather Display's output files, field for
field:

- `clientraw.py`: `clientraw.txt` (178 fields), `clientrawhour.txt` (674)
  and `clientrawdaily.txt` (443), with Weather Display's number formats and
  its units (knots, °C, hPa, mm).
- `testtags.py`: fills a Weather Display `testtags.txt` template (the
  Saratoga one is bundled) by replacing each `%tag%`. Each tag is formatted
  the way Weather Display formats it, using a reference copy of real
  output (`wd_tag_samples.json`). Tags with no data source on a Tempest
  (snow depth, downloaded almanacs, fire-weather index, eclipses) keep a
  fixed value.
- `reports.py`: NOAA monthly summaries and the monthly "Averages and
  Extremes" pages.
- `graphs.py`: Weather Display-style GIF graphs.

Details and the switch-over procedure are in
[WEATHER_DISPLAY.md](WEATHER_DISPLAY.md).

## 8. History import

`importer.py` can load:

- **Weather Display logs** (`MYYYYlg.txt` with `MYYYYvantagelog.txt` for
  solar/UV). Rain per minute is worked out from the change in the daily
  total, and sea-level pressure is converted back to station pressure.
- **Tempest cloud history**, one day per request, which replaces those
  minutes with WeatherFlow's quality-checked data.

A Weather Display import only adds minutes that aren't already stored
(a reading within 30 seconds counts as the same minute), so re-running it
never counts rain twice. A Tempest cloud import replaces those minutes with
the cloud's data.

### Automatic sync

`cloudsync.py` runs when **Automatically fill history** is on and the station
ID and token are set:

- **Catch-up**, every 15 minutes: looks for gaps longer than 5 minutes in the
  last 7 days (including from the newest reading to now) and fetches only
  those minutes from the Tempest cloud.
- **Backfill**: works backwards one day at a time, a few seconds apart, from
  the oldest stored reading to the day the station was registered (or the
  "keep history" limit). Its progress is saved, so it picks up where it left
  off after a restart.

## 9. Phone alerts and NWS warnings

Every alert goes through one place in `engine.py`. From there it becomes a
dashboard banner, a Windows pop-up and, if turned on, a phone message
(`push.py`):

- **ntfy**: posted as JSON to the ntfy server (ntfy.sh or your own) on your
  topic, with a priority that matches the alert.
- **Webhook**: Discord and Telegram URLs are recognized and get the format
  they expect; any other URL gets a JSON POST with title, body, category and
  time.

`nws.py` asks `api.weather.gov` every 5 minutes for active alerts at the
station's latitude/longitude. Test, cancelled and expired messages are
dropped. Warnings at or above the chosen severity become alerts (once each,
remembered across restarts); the rest only appear in the banner and the
Events tab.

## 10. Files in the repository

```
tempest_console/
  main.py          start-up: config, engine, schedulers, web server, window
  engine.py        UDP listener, live snapshot, alerts, forecast
  store.py         SQLite access
  wx.py            message decoding, derived values, units
  lightning.py     validated lightning from the cloud
  services.py      weather network uploads
  feeds.py         template Web Feeds + FTP
  importer.py      Weather Display / Tempest cloud history import
  web.py           dashboard API
  templates/, static/   the dashboard page (Chart.js bundled)
  wd/              Weather Display-compatible files (see above)
tools/
  simulate_hub.py  fake Tempest hub for testing without a station
  compare_wd.py    field-by-field comparison with Weather Display's clientraw.txt
  bump_version.py  release helper
tests/test_smoke.py
windows/           build and helper .bat files, icon
docker/            Dockerfile, compose file
```
