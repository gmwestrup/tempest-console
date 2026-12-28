"""Configuration: load/save a JSON settings file in the user's app-data folder."""
import json
import os
import sys
import copy
import threading

APP_NAME = "TempestConsole"

DEFAULTS = {
    "station": {
        "name": "My Tempest",
        "station_id": "",          # Tempest station id (numbers), for forecast
        "api_token": "",           # Personal access token from tempestwx.com/settings/tokens
        "elevation_m": 0.0,        # Station elevation in metres (for sea-level pressure)
        "latitude": 0.0,
        "longitude": 0.0,
    },
    "network": {
        "udp_port": 50222,
        "bind_address": "0.0.0.0",
        "web_port": 8650,          # local dashboard port
        "allow_lan": False,        # True = other devices on your network can view dashboard
    },
    "units": {
        "temp": "f",               # f | c
        "wind": "mph",             # mph | kph | mps | kts
        "pressure": "inhg",        # inhg | mb | hpa
        "rain": "in",              # in | mm
        "distance": "mi",          # mi | km
    },
    "forecast": {
        "enabled": True,
        "refresh_minutes": 15,
    },
    "alerts": {
        "enabled": True,
        "lightning_within": 10,    # in distance units
        "gust_over": 35,           # in wind units
        "temp_below": 32,          # in temp units
        "temp_above": 95,
        "rain_rate_over": 1.0,     # in rain units per hour
        "cooldown_minutes": 30,
        "desktop_notifications": True,
    },
    "lightning": {
        "source": "cloud",         # cloud = WeatherFlow-validated strikes (needs token); local = raw sensor
        "cleaned": False,          # one-time clean-up of raw strikes already recorded
    },
    "history": {
        "keep_days": 0,            # 0 = keep forever
        "auto_sync": True,         # fill history from the Tempest cloud automatically
    },
    "push": {
        "enabled": False,          # send alerts to a phone / chat
        "ntfy_server": "https://ntfy.sh",
        "ntfy_topic": "",
        "ntfy_token": "",
        "webhook_url": "",         # Discord / Telegram / any URL accepting a JSON POST
    },
    "nws": {
        "enabled": True,           # US National Weather Service watches & warnings
        "notify_min_severity": "Severe",   # Extreme | Severe | Moderate | Minor
    },
    "feeds": [
        # Each feed: {"name", "enabled", "template", "output_name",
        #             "interval_seconds", "transport": {...}}
    ],
}


def app_dir():
    """Folder for config, database and logs."""
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    path = os.environ.get("TEMPEST_CONSOLE_HOME") or os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def _merge(defaults, loaded):
    out = copy.deepcopy(defaults)
    for k, v in (loaded or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self, path=None):
        self.path = path or os.path.join(app_dir(), "config.json")
        self._lock = threading.Lock()
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self):
        if os.path.exists(self.path):
            with open(self.path, "r", encoding="utf-8") as f:
                self.data = _merge(DEFAULTS, json.load(f))
        else:
            self.save()

    def save(self):
        with self._lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2)
            os.replace(tmp, self.path)

    def update(self, new_data):
        self.data = _merge(self.data, new_data)
        self.save()

    def __getitem__(self, key):
        return self.data[key]
