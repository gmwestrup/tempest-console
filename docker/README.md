# Tempest Console – Docker edition

The same app as the Windows edition, without the desktop window. It suits an
always-on box such as a NAS or a Raspberry Pi. You use it from a browser at
`http://<host>:8650`.

## Quick start

1. Copy `docker-compose.yml` to the Docker host.
2. Edit it: set the image owner (or switch to `build:`) and your `TZ` time zone.
3. `docker compose up -d`
4. Open `http://<host>:8650` and fill in **Settings**.

For Portainer, paste the same compose file into a new **Stack**.

## Things that are different from Windows

| | Windows edition | Docker edition |
|---|---|---|
| Window | App window (or browser) | Browser only |
| Who can open the dashboard | This PC (optionally your LAN) | Anyone on your LAN |
| Who can change settings | This PC only | Anyone on your LAN (`TEMPEST_TRUST_LAN=1`) |
| Pop-up alerts | Windows notifications | Shown in the dashboard and Events tab only |
| Data folder | `%APPDATA%\TempestConsole` | the `/data` volume |

**Host networking is required** (`network_mode: host`). The hub announces its
readings by UDP broadcast on port 50222, and broadcasts don't reach a bridged
container.

**Never expose port 8650 to the internet.** The dashboard has no login. See
[`SECURITY.md`](../SECURITY.md).

## Environment variables

| Variable | Default in image | Meaning |
|---|---|---|
| `TEMPEST_CONSOLE_HOME` | `/data` | Where settings, the database and generated files live |
| `TEMPEST_ALLOW_LAN` | `1` | Listen on all interfaces instead of only `127.0.0.1` |
| `TEMPEST_TRUST_LAN` | `1` | Allow Settings / Web Feed / Networks changes from other machines |
| `TZ` | `America/Chicago` | Local time zone; set it to yours |
