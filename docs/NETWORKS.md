# Weather networks

The **Networks** tab sends your readings to public weather networks. Each
network has its own card. Fill in the ID and key, tick **Send to …**, then
click **Save & send now** to test. The card shows the last success, or the
exact error and the network's reply.

| Network | What you need | Default / minimum interval | How it's sent |
|---|---|---|---|
| **Weather Underground** | Station ID (`KXXCITY123`) + station key (wunderground.com → My Devices) | 5 min / 1 min. **Rapid Fire**: 5–15 s | WU upload protocol over HTTPS; Rapid Fire uses `rtupdate.wunderground.com` |
| **PWSweather** (Xweather) | Station ID + API key / password | 5 min / 1 min | WU-style parameters to `pwsupdate.pwsweather.com`, falling back to the older endpoint |
| **CWOP** (NOAA / MADIS) | CW/DW/EW/FW station ID, passcode `-1` (ham callsigns use their APRS passcode) | 10 min / 5 min | APRS weather packet over TCP port 14580 (`cwop.aprs.net`, or `rotate.aprs.net`). Needs latitude/longitude. |
| **AWEKAS** | Username + password (sent as an MD5 hash, as AWEKAS requires) | 5 min / 1 min | AWEKAS semicolon-separated upload |
| **Windy** | API key from stations.windy.com, station number (usually `0`) | 5 min / 5 min (Windy's limit) | Windy PWS update URL |
| **OpenWeatherMap** | Your station's *internal* ID (from the OWM stations API) + API key | 5 min / 1 min | JSON `POST` to the measurements API |
| **Weathercloud** | Weathercloud ID + key | 10 min / 1 min (free accounts accept one per 10 min) | Weathercloud v01 path upload |
| **MeteoMap** | Station ID + password | 5 min / 1 min | MeteoMap upload URL |
| **Met Office WOW** | Site ID + 6-digit authentication key | 5 min / 1 min | WOW automatic-reading protocol (WU-style) |
| **Custom URL** | Any URL, with `{{tags}}` where values go | 5 min / 1 min | `GET` request |

## What's sent

All networks get, where their format supports it: temperature, humidity,
dew point, sea-level pressure, wind average, gust and direction, rain in the
last hour and since midnight, rain rate, solar radiation and UV. Each
network gets the units it requires, whatever units you display. Weather
Underground and PWSweather also get monthly and yearly rain where supported.

Nothing is sent if the station's latest reading is more than 10 minutes
old.

## Custom URL tags

Use the same tags as Web Feed templates. The **Web Feed** tab lists every
tag with its current value. Examples:

```
https://example.com/upload?id=MYID&key=MYKEY&t={{metric.temp_c:.1f}}&h={{humidity}}&p={{metric.pressure_slp_mb:.1f}}&ts={{time:%Y-%m-%d %H:%M:%S}}
```

- `{{temp}}` gives the value in your display units; `{{metric.temp_c}}`
  gives metric.
- After a colon, add a Python number format (`.1f`) or, for times, a date
  format (`%H:%M`).

## Moving from other software

Weather networks generally accept only one source per station. Turn each
network **off** in your old software (for example Weather Display's
*Connections*) before turning it on here, or both will upload and readings
will jump between the two.

## Something's rejected?

The card shows the network's own reply. The usual causes:

- the station ID and key are swapped, or the key has expired
- the interval is shorter than the network allows
- for OpenWeatherMap, the public station name was used instead of the
  internal ID
- for CWOP, latitude/longitude are missing, or port 14580 is blocked by a
  firewall
