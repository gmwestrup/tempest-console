"""US National Weather Service watches, warnings and advisories for the station's location.

Polls https://api.weather.gov/alerts/active?point=<lat>,<lon> every 5 minutes.
New alerts at or above the chosen severity raise a dashboard alert, a Windows
pop-up and a phone push. The active list drives the dashboard banner and
Weather Display's %NOAAEvent% tag. Outside the US the API has no data, and the
error is shown in Settings.
"""
import datetime as dt
import logging
import threading
import time

import requests

from . import __version__

log = logging.getLogger("tempest.nws")
API = "https://api.weather.gov/alerts/active"
# api.weather.gov asks every client to identify itself
UA = {"User-Agent": f"TempestConsole/{__version__} (github.com/tempest-console)",
      "Accept": "application/geo+json"}
SEVERITY = ["Unknown", "Minor", "Moderate", "Severe", "Extreme"]


def rank(sev):
    return SEVERITY.index(sev) if sev in SEVERITY else 0


def parse(geojson, now=None):
    """Active, non-expired alerts, most severe first."""
    now = now or dt.datetime.now(dt.timezone.utc)
    out = []
    for f in geojson.get("features") or []:
        p = f.get("properties") or {}
        if p.get("status") not in (None, "Actual"):
            continue
        if p.get("messageType") == "Cancel":
            continue
        ends = p.get("ends") or p.get("expires")
        try:
            if ends and dt.datetime.fromisoformat(ends) < now:
                continue
        except ValueError:
            pass
        out.append({
            "id": p.get("id") or f.get("id"),
            "event": p.get("event") or "Weather alert",
            "headline": p.get("headline") or p.get("event") or "",
            "severity": p.get("severity") or "Unknown",
            "urgency": p.get("urgency") or "",
            "certainty": p.get("certainty") or "",
            "area": p.get("areaDesc") or "",
            "sender": p.get("senderName") or "",
            "effective": p.get("effective") or p.get("onset"),
            "ends": ends,
            "description": (p.get("description") or "").strip(),
            "instruction": (p.get("instruction") or "").strip(),
        })
    out.sort(key=lambda a: (-rank(a["severity"]), a["event"]))
    return out


def friendly_error(e, site):
    """Turn a requests/HTTP exception into a short message a person can act on."""
    import requests
    if isinstance(e, requests.HTTPError) and e.response is not None:
        code = e.response.status_code
        if code in (401, 403):
            return f"{site} refused the request (HTTP {code}) - check your token."
        if code == 404:
            return f"{site} doesn't know this location or station (HTTP 404)."
        return f"{site} answered with an error (HTTP {code}); will retry."
    if isinstance(e, (requests.ConnectionError, requests.Timeout)):
        return f"Can't reach {site} - check the internet connection; will retry."
    return str(e)[:160]


class NWSAlerts:
    def __init__(self, engine):
        self.engine = engine
        self.active = []
        self.error = None
        self.updated = None
        self._seen = None             # alert ids already announced (kept in the database)
        self._stop = threading.Event()

    def enabled(self):
        st = self.engine.cfg["station"]
        return bool(self.engine.cfg.data.get("nws", {}).get("enabled", True)
                    and st.get("latitude") and st.get("longitude"))

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="nws").start()

    def _loop(self):
        while not self._stop.wait(5):
            if self.enabled():
                self.refresh()
            else:
                self.active = []
            self._stop.wait(295)

    def refresh(self):
        st = self.engine.cfg["station"]
        try:
            r = requests.get(API, params={"point": f"{float(st['latitude']):.4f},{float(st['longitude']):.4f}"},
                             headers=UA, timeout=30)
            if r.status_code in (400, 404):
                raise RuntimeError("No NWS coverage for this location (US only)")
            r.raise_for_status()
            self.active = parse(r.json())
            self.updated = int(time.time())
            self.error = None
        except Exception as e:
            self.error = friendly_error(e, "weather.gov")
            log.warning("NWS alerts: %s", self.error)
            return
        self.engine.hub.publish("nws", self.display())
        store = self.engine.store
        if self._seen is None:
            self._seen = set(filter(None, (store.meta_get("nws_seen") or "").split("\n")))
        minimum = rank(self.engine.cfg.data.get("nws", {}).get("notify_min_severity", "Severe"))
        for a in self.active:
            if a["id"] in self._seen:
                continue
            self._seen.add(a["id"])
            if rank(a["severity"]) >= minimum:
                body = a["headline"]
                if a["instruction"]:
                    body += "\n\n" + a["instruction"][:600]
                self.engine._alert(f"nws:{a['id']}", a["event"], body,
                                   category=a["severity"], cooldown=False)
            else:
                self.engine.store.add_event(time.time(), "alert", f"{a['event']}: {a['headline']}")
        # remember only alerts that are still active, so the list can't grow forever
        self._seen = {a["id"] for a in self.active}
        store.meta_set("nws_seen", "\n".join(sorted(self._seen)))

    def display(self):
        return {"alerts": self.active, "updated": self.updated, "error": self.error,
                "enabled": self.enabled()}

    def headline_tag(self):
        """Weather Display's %NOAAEvent% text."""
        if not self.active:
            return "NO CURRENT ADVISORIES"
        return self.active[0]["event"].upper()
