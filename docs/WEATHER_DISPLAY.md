# Replacing Weather Display

Many personal weather websites are built on files that **Weather Display**
uploads, especially sites using the Saratoga Weather Website Templates with
the WD plugin. Tempest Console can produce the same files from a Tempest,
so such a site keeps working without changes.

## Files it produces

| File | Used by (Saratoga template) | Schedule |
|---|---|---|
| `clientraw.txt` | live AJAX updates on every page, gauges | every 15–60 s |
| `testtags.php` | almost every page (current conditions, records, trends, almanac) | regular |
| `clientrawhour.txt`, `clientrawdaily.txt` | gauges, WD Live-style scripts | regular |
| `curr24hourgraph.gif`, `curr48hourgraph.gif`, `curr72hourgraph.gif`, `monthtodate.gif` | Graphs page | regular |
| `dailynoaareport.htm`, `dailynoaareport<M><YYYY>.htm`, `noaahtm1.txt` | NOAA reports page | regular |
| `dailyreport.htm` | daily table for the month | regular |
| `YYYYMMDD.gif`, `yesterdaygraph.gif` | History page (per-day graph link) | nightly |
| `<Month><YYYY>.htm` (e.g. `November2026.htm`) | History page | nightly |

*Regular* is every 5 minutes or more, set in the panel. Files are uploaded
under a temporary name and then renamed, so the site never reads a
half-written file.

### testtags.php

`testtags.php` comes from a template (`testtags.txt`) full of Weather Display
tags like `%temp%` or `%maxgstt%`. The Saratoga template is bundled. To use
your own, put your `testtags.txt` (from Weather Display's `webfiles` folder)
in the data folder's `wd_templates\` folder.

About **800 tags** are calculated live: current conditions, today's and
yesterday's extremes with times, values 5 to 120 minutes ago, records for
the month, year and all time, monthly averages, rain statistics, degree
days, sun and moon. Each is formatted the way Weather Display formats it:
decimals, signs, padding and time style.

About **60 tags** have no data source on a Tempest. They keep a fixed value
copied from a real Weather Display file:

- snow depth and snow season totals
- Weather Underground almanac records downloaded by Weather Display
- the fire-weather index
- eclipse, perigee and aphelion dates

Hardware-specific and METAR tags are left as Weather Display leaves them when
that hardware isn't present.

### Not produced

Images that only Weather Display's own custom pages use (wind-direction
plots, banners, wind rose, the week graph), `clientrawextra.txt` and the
yearly NOAA report aren't produced. Saratoga templates don't need them.
Ask if your site does.

## Moving over, step by step

You can run both programs side by side. Nothing is uploaded until you tick
**Upload to website**.

1. **Install Tempest Console** on the PC that will run it (see
   [INSTALL.md](INSTALL.md)) and enter your Station ID and token.
2. **Fill in the Web Feed panel.**
   - The FTP details are the server, username, password and remote folder
     Weather Display uses.
   - *Station name in clientraw.txt* is what Weather Display shows there,
     e.g. `Springfield, IL`.
   - The NOAA report name, city and state appear at the top of the NOAA
     reports.
   - Leave **Upload to website** unticked for now.
3. **Import your history.** Copy Weather Display's `logfiles` folder
   (usually `C:\wdisplay\logfiles`) to the new PC. Then use **Settings →
   Import history → Import Weather Display logs**. Every month of logs is
   loaded, so reports, records and yearly totals continue without a gap.
4. **Fill from the Tempest cloud (optional).** If Weather Display missed
   data, which with some setups includes all the Tempest's rain, use
   **Fill from Tempest cloud** starting from the first bad day. Those days
   are replaced with WeatherFlow's minute data.
5. **Compare.** Let both run for a while, then compare the live files:
   ```
   python tools\compare_wd.py "<Weather Display>\clientraw.txt" "%APPDATA%\TempestConsole\website\clientraw.txt"
   ```
   Only fields that differ are listed, with their meaning. Small differences
   in averages and times are normal. For `testtags.php` and reports, open
   both versions and compare the parts your site shows. The Web Feed panel
   links to every generated file.
6. **Switch.**
   - Turn off FTP in Weather Display, or close it.
   - Run **Settings → Import Weather Display logs** once more to pick up the
     final days. Minutes Tempest Console already recorded are kept, so
     nothing is counted twice. With **Automatically fill history** on, any
     remaining gaps fill in from the Tempest cloud by themselves.
   - Tick **Upload to website** and **Save**.
   - Click **Send all now** and **Send yesterday's files**, then check
     the site.
7. **Weather networks.** Turn each one off in Weather Display and on in the
   **Networks** tab (see [NETWORKS.md](NETWORKS.md)).

## Weather Display log format

The importer reads `MYYYYlg.txt` (e.g. `112026lg.txt` for November 2026,
`12027lg.txt` for January 2027). Each line has day, month, year, hour,
minute, temperature, humidity, dew point, barometer, wind speed, gust,
direction, rain in the last minute, then daily, monthly and yearly rain and
heat index. Values are in Weather Display's display units. The importer
assumes those match your **Settings → Units**, so set those first. Solar
radiation and UV come from the matching `MYYYYvantagelog.txt` when it's
present.
