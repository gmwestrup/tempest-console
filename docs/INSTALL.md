# Installing Tempest Console

There are three ways to run it. Pick one.

| | Windows program | Docker | From source |
|---|---|---|---|
| Best for | a Windows PC or mini PC | a NAS, Raspberry Pi or Linux server | development, or Python versions too new for the release build |
| Needs | nothing | Docker with host networking | Python 3.10+ |
| App window | yes | no (browser only) | yes, if pywebview installs |

Whichever you choose, the PC or NAS **must be on the same network as the
Tempest hub**. The hub announces its readings by UDP broadcast, and
broadcasts don't cross routers, guest Wi-Fi or VPNs.

---

## 1. Windows program

1. Download **`tempest-console-windows-vX.Y.Z.zip`** from the repository's
   **Releases** page.
2. Right-click the zip → **Extract All** → choose a permanent folder, for
   example `C:\Tempest Console`. Don't run it from inside the zip window.
3. Right-click **`allow_firewall.bat`** → **Run as administrator**. You
   only need to do this once. It allows incoming UDP on port 50222 (and TCP
   8650 if you later share the dashboard on your network).
4. Double-click **`TempestConsole.exe`**.

The dashboard opens in its own window. Within a minute the header should
say **Station online**.

**Keep it running in the background:** run `start_with_windows.bat` once.
It adds a Startup shortcut that starts Tempest Console with `--background`
(no window) when you sign in. Logging, website uploads and network uploads
continue without the window. To look at the dashboard, open
`TempestConsole.exe`. It notices the background copy and just shows its
data, or you can browse to `http://127.0.0.1:8650`.

**Updating:** close Tempest Console (and end `TempestConsole.exe` in Task
Manager if it runs in the background), extract the new zip over the old
folder, and start it again. Your settings and history are stored separately
(below), so nothing is lost.

## 2. Docker

See [`docker/README.md`](../docker/README.md). In short:

```bash
docker compose -f docker/docker-compose.yml up -d
```

then open `http://<host>:8650`. Use `network_mode: host`, mount a folder
on `/data`, and set your time zone with `TZ`.

## 3. From source

```bat
git clone https://github.com/<owner>/tempest-console.git
cd tempest-console
windows\run_from_source.bat
```

`run_from_source.bat` creates a private Python environment (`.venv`) the
first time, installs the packages and starts the app. On Linux or macOS:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-optional.txt
python run_console.py            # add --background for no window, --browser to use your browser
```

To build your own `TempestConsole.exe`, run `windows\build.bat`. Any
problems are written to `build_log.txt`. The optional packages
(`pywebview` for the app window, `ephem` for precise moon times) are
skipped if they don't support your Python version yet. The app still works
without them.

---

## First-time setup (Settings tab)

| Setting | Why |
|---|---|
| **Station ID** + **Personal access token** | Create the token at tempestwx.com → Settings → Data Authorizations. These turn on the forecast and validated lightning, and fill in latitude, longitude and elevation. |
| **Elevation** | Needed to turn the sensor's station pressure into sea-level pressure. Filled in from your Tempest account if you leave it at 0. |
| **Latitude / Longitude** | Used for sunrise/sunset, solar calculations, CWOP and reports. Also filled in from your account. |
| **Units** | Temperature, wind, pressure, rain and distance. All data is stored in metric, so you can change units at any time. |
| **Alerts** | Thresholds for lightning distance, gusts, low/high temperature and rain rate, plus how often an alert may repeat. |
| **Lightning data** | *Tempest cloud* (recommended) uses WeatherFlow's validated strikes; *Local sensor* uses the hub's raw, unfiltered strikes. |
| **Phone alerts** | Install the free **ntfy** app, subscribe to a long, hard-to-guess topic name, and enter the same name here. Or paste a Discord/Telegram webhook URL. Use **Send a test alert** to check. |
| **NWS watches & warnings** | US only. Shows warnings for your latitude/longitude; choose which severity also alerts you. |
| **Automatically fill history** | On by default. Fills gaps and older history from your Tempest account. |
| **Let phones/tablets view the dashboard** | Shares the dashboard with your local network (read-only from other devices). Needs a restart. |

## Where your data lives

| | Windows | Docker |
|---|---|---|
| Folder | `%APPDATA%\TempestConsole` | the `/data` volume |
| `config.json` | all settings, including passwords and keys | same |
| `weather.db` | every reading, minute by minute (SQLite) | same |
| `website\` | the last copy of every website file generated | same |
| `feeds\` | your Web Feed templates | same |
| `wd_templates\` | optional replacement `testtags.txt` | same |
| `tempest_console.log` | log file (rotates at 2 MB) | same |

**Back up `weather.db`.** It holds your entire history.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Waiting for station…" forever | Run `allow_firewall.bat` as administrator. Make sure the PC is on the same network as the hub (not guest Wi-Fi). Some mesh systems and VPN clients block broadcasts. |
| "Listener error" in the header | Another program is using UDP port 50222 exclusively. Close it, or close another copy of Tempest Console. |
| Forecast says unavailable | Check the Station ID and token in Settings. The token must belong to the account that owns the station. |
| Lightning strikes with clear skies | Switch *Lightning data* to *Tempest cloud*. The raw sensor picks up interference from furnaces, appliances and LED drivers. |
| Website upload fails | Try toggling **Passive mode**. Check that the remote folder exists. Use **Secure (FTPS)** if your host requires it. The exact error is shown under the panel and on the Events tab. |
| A weather network rejects uploads | The network's reply is shown on its card in the Networks tab. Usually it's a wrong station ID or key. |
| `build.bat` fails | Open `build_log.txt` in the main folder; the last lines say why. |
