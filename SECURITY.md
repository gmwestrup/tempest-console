# Security

## The dashboard has no login

Anyone who can reach Tempest Console's web port (8650) can see your weather
data. On the Docker edition, they can also change settings. So:

- Run it on your own PC or home network only.
- **Never port-forward it** or expose it to the internet. If you want to see
  it from outside, use a VPN or an authenticating reverse proxy.
- **Windows edition:** listens on `127.0.0.1` (this PC only) unless you tick
  *Let phones/tablets on my network view the dashboard*. Even then, Settings,
  Web Feed and Networks can only be changed from the PC itself.
- **Docker edition:** listens on your LAN and allows changes from it
  (`TEMPEST_TRUST_LAN=1`), because there's no local screen. Keep it on a trusted
  network.

## Your passwords and keys

FTP passwords, the Tempest access token and weather-network keys are stored
in `config.json` in the data folder (`%APPDATA%\TempestConsole` on Windows, the
`/data` volume on Docker). The file isn't encrypted, so protect that folder the
way you would any file with passwords in it. The dashboard never sends these
values back to the browser; they show as `********`.

The ntfy topic, ntfy token and webhook URL are treated the same way. On the
public ntfy.sh server anyone who knows the topic name can read the messages,
so pick a long, random topic. Phone messages contain only the alert text.

A few networks only accept unencrypted uploads (AWEKAS, Weathercloud and
CWOP). Their station keys travel
unencrypted, exactly as they do from Weather Display and other station
software. Use a key you don't use anywhere else.

## Reporting a vulnerability

Please use GitHub's private reporting: **Security → Report a vulnerability**
on this repository. Please don't open a public issue for security problems.
