# Third-party notices

Tempest Console's own code is MIT-licensed (see `LICENSE`).

## Python packages

Installed with `pip` when you build or run from source. The ready-made Windows
program and the Docker image include copies of them.

| Package | License | Used for |
|---|---|---|
| [Flask](https://github.com/pallets/flask) | BSD-3-Clause | the dashboard and its API |
| [Waitress](https://github.com/Pylons/waitress) | ZPL 2.1 | the built-in web server |
| [Requests](https://github.com/psf/requests) | Apache-2.0 | Tempest forecast/cloud data, weather-network uploads |
| [Pillow](https://github.com/python-pillow/Pillow) | MIT-CMU (HPND) | drawing the Weather Display-style GIF graphs |
| [plyer](https://github.com/kivy/plyer) | MIT | Windows pop-up notifications |
| [pywebview](https://github.com/r0x0r/pywebview) *(optional)* | BSD-3-Clause | the app window |
| [ephem / PyEphem](https://github.com/brandon-rhodes/pyephem) *(optional)* | **LGPL-3.0** | moon rise/set, moon phases, twilight, equinoxes |
| [PyInstaller](https://github.com/pyinstaller/pyinstaller) *(build only)* | GPL-2.0 with bootloader exception | building `TempestConsole.exe` |

**About ephem (LGPL-3.0):** the Windows program and Docker image include
ephem unchanged, as a separate library that's loaded at run time. Its source is
available from the link above. You can swap in your own copy of ephem by
running Tempest Console from source. Without ephem the app still works, with
approximate moon times.

## Bundled files

| File | Origin | License |
|---|---|---|
| `tempest_console/static/vendor/chart.umd.min.js` | [Chart.js](https://www.chartjs.org) | MIT |
| `tempest_console/wd/templates/testtags.txt` | Saratoga Weather Website Templates, Weather Display plugin, by Ken True ([saratoga-weather.org](https://saratoga-weather.org/wxtemplates/)) | Free template distributed for use with weather-station websites. Its header lists credits for contributed tags. |

## Ideas

Automatic history sync, phone alerts and NWS warnings were inspired by
[StormDesk](https://github.com/d4vid87/stormdesk) by d4vid87 (MIT License).
No StormDesk code is included.

NWS alerts come from the US National Weather Service API (api.weather.gov),
a public US government service.

## Trademarks and affiliation

Tempest and WeatherFlow are trademarks of WeatherFlow-Tempest, Inc. Weather
Display is the work of Brian Hamilton. Weather Underground, PWSweather, AWEKAS,
Windy, OpenWeatherMap, Weathercloud, MeteoMap, CWOP and the Met Office are the
property of their owners. Tempest Console is an independent, unofficial project
and isn't affiliated with or endorsed by any of them.

This file is informational, not legal advice.
