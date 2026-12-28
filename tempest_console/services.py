"""Uploads to weather networks, like Weather Display's 'Connections' settings.

Each service turns the current conditions into that network's upload format.
Formats follow what Weather Display 10.37S sends for each network (so existing
accounts keep working unchanged) or the network's published protocol.
"""
import datetime as dt
import hashlib
import json
import logging
import socket
import threading
import time
import urllib.parse

import requests

from . import wx

log = logging.getLogger("tempest.services")
from . import __version__

SOFTWARE = f"TempestConsole {__version__}"
UA = {"User-Agent": SOFTWARE}


# ----------------------------------------------------------- value helpers --
class V:
    """Current values in every unit a network might want."""

    def __init__(self, snap, engine):
        m = snap["metric"]
        self.snap, self.m = snap, m
        self.ts = snap["time"]
        self.utc = dt.datetime.fromtimestamp(self.ts, dt.timezone.utc)
        self.local = dt.datetime.fromtimestamp(self.ts)
        self.tc, self.hum, self.dewc = m["temp_c"], m["humidity"], m["dew_point_c"]
        self.tf, self.dewf = wx.c_to_f(self.tc), wx.c_to_f(self.dewc)
        self.slp = m["pressure_slp_mb"]
        self.inhg = wx.conv_pressure(self.slp, "inhg")
        self.ws, self.wg, self.wd = m["wind_avg_ms"] or 0, m["wind_gust_ms"] or 0, m["wind_dir"] or 0
        self.mph, self.gmph = self.ws * 2.23694, self.wg * 2.23694
        self.kmh, self.gkmh = self.ws * 3.6, self.wg * 3.6
        self.r1h, self.rday = m.get("rain_1h_mm") or 0, m["rain_today_mm"] or 0
        self.r24, self.rmon, self.ryr = m["rain_24h_mm"] or 0, m["rain_month_mm"] or 0, m["rain_year_mm"] or 0
        self.rrate = m["rain_rate_mmhr"] or 0
        self.solar, self.uv = m.get("solar") or 0, m.get("uv") or 0
        self.feels = m.get("feels_like_c")
        self.chill = wx.wind_chill(self.tc, self.ws) if self.tc is not None and wx.c_to_f(self.tc) <= 50 and self.mph > 3 else self.tc
        self.trend = m.get("pressure_change_3h_mb") or 0
        st = engine.cfg["station"]
        self.lat, self.lon = float(st.get("latitude") or 0), float(st.get("longitude") or 0)
        self.elev = float(st.get("elevation_m") or 0)


def inch(mm):
    return (mm or 0) / 25.4


def get(url, params=None, ok=lambda r: r.ok):
    r = requests.get(url, params=params, headers=UA, timeout=30)
    if not ok(r):
        raise RuntimeError(f"HTTP {r.status_code}: {r.text.strip()[:200]}")
    return r.text.strip()[:200] or f"HTTP {r.status_code}"


def wu_params(v):
    """Weather Underground protocol (also used by PWSWeather, Windy, WOW...)."""
    return {
        "dateutc": v.utc.strftime("%Y-%m-%d %H:%M:%S"),
        "winddir": f"{v.wd:03.0f}", "windspeedmph": f"{v.mph:.1f}", "windgustmph": f"{v.gmph:.1f}",
        "humidity": f"{v.hum:.0f}", "tempf": f"{v.tf:.1f}", "dewptf": f"{v.dewf:.1f}",
        "baromin": f"{v.inhg:.3f}", "rainin": f"{inch(v.r1h):.3f}", "dailyrainin": f"{inch(v.rday):.3f}",
        "solarradiation": f"{v.solar:.0f}", "UV": f"{v.uv:.1f}",
    }


# ---------------------------------------------------------------- services --
class Service:
    key = name = ""
    url = ""                       # sign-up / info page
    interval = 300                 # default seconds
    min_interval = 60
    fields = []                    # (key, label, secret, placeholder)
    help = ""

    def send(self, v, c):
        raise NotImplementedError


class WUnderground(Service):
    key, name, url = "wu", "Weather Underground", "https://www.wunderground.com/member/devices"
    fields = [("station_id", "Station ID", False, "KXXCITY123"), ("password", "Station key", True, "")]
    help = "Station key is on wunderground.com → My Devices. Rapid Fire sends every few seconds."
    extra = [("rapidfire", "Rapid Fire (real-time, every 5–15 s)", "bool")]

    def send(self, v, c):
        p = {"ID": c["station_id"], "PASSWORD": c["password"], "action": "updateraw",
             "softwaretype": SOFTWARE, **wu_params(v)}
        if c.get("rapidfire"):
            p.update(realtime=1, rtfreq=int(c.get("interval") or 5))
            return get("https://rtupdate.wunderground.com/weatherstation/updateweatherstation.php", p,
                       ok=lambda r: "success" in r.text.lower())
        return get("https://weatherstation.wunderground.com/weatherstation/updateweatherstation.php", p,
                   ok=lambda r: "success" in r.text.lower())


class PWSWeather(Service):
    key, name, url = "pws", "PWSweather (Xweather)", "https://www.pwsweather.com"
    fields = [("station_id", "Station ID", False, "MYSTATION"), ("password", "API key / password", True, "")]

    def send(self, v, c):
        p = {"ID": c["station_id"], "PASSWORD": c["password"], "action": "updateraw",
             "softwaretype": SOFTWARE, **wu_params(v),
             "monthlyrainin": f"{inch(v.rmon):.3f}", "yearlyrainin": f"{inch(v.ryr):.3f}"}
        try:
            return get("https://pwsupdate.pwsweather.com/api/v1/submitwx", p)
        except Exception:
            # the older endpoint Weather Display uses
            return get("http://www.pwsweather.com/pwsupdate/pwsupdate.php", p)


class Windy(Service):
    key, name, url = "windy", "Windy.com", "https://stations.windy.com"
    fields = [("api_key", "API key", True, ""), ("station", "Station number", False, "0")]
    help = "Windy accepts one update every 5 minutes."
    interval = min_interval = 300

    def send(self, v, c):
        # same parameter names Weather Display sends (accepted by Windy)
        w = wu_params(v)
        p = {"station": c.get("station") or 0, "ts": v.ts, "winddir": w["winddir"],
             "windspeedmph": w["windspeedmph"], "windgustmph": w["windgustmph"],
             "humidity": w["humidity"], "tempf": w["tempf"], "rainin": w["rainin"],
             "baromin": w["baromin"], "dewptf": w["dewptf"], "uv": w["UV"],
             "solarradiation": w["solarradiation"]}
        return get(f"https://stations.windy.com/pws/update/{c['api_key']}", p)


class AWEKAS(Service):
    key, name, url = "awekas", "AWEKAS", "https://www.awekas.at"
    fields = [("username", "Username", False, ""), ("password", "Password", True, "")]

    def send(self, v, c):
        md5 = hashlib.md5(c["password"].encode()).hexdigest()
        trend = 1 if v.trend > 1 else (-1 if v.trend < -1 else 0)
        sun_h = (v.snap.get("today") or {}).get("sun_hours") or ""
        vals = [c["username"], md5, v.local.strftime("%d.%m.%Y"), v.local.strftime("%H:%M"),
                f"{v.tc:.1f}", f"{v.hum:.0f}", f"{v.slp:.1f}", f"{v.rday:.1f}", f"{v.kmh:.1f}",
                f"{v.wd:03.0f}", "", "", "", "en", str(trend), f"{v.gkmh:.1f}",
                f"{v.solar:.0f}", f"{v.uv:.1f}", "", str(sun_h), "", f"{v.rrate:.1f}",
                "tempestconsole_" + __version__]
        url = "http://data.awekas.at/eingabe_pruefung.php?val=" + ";".join(vals)
        return get(url, ok=lambda r: r.ok and "OK" in r.text)


class CWOP(Service):
    key, name, url = "cwop", "CWOP (NOAA / MADIS)", "http://www.wxqa.com"
    fields = [("callsign", "Station ID / callsign", False, "FW1234"),
              ("passcode", "Passcode (-1 for CW/DW/EW/FW IDs)", False, "-1"),
              ("server", "Server", False, "cwop.aprs.net")]
    help = "CWOP asks for one report every 5–10 minutes."
    interval, min_interval = 600, 300

    @staticmethod
    def _coord(val, pos, neg, width):
        d = abs(val)
        deg, mins = int(d), (d - int(d)) * 60
        return f"{deg:0{width}d}{mins:05.2f}{pos if val >= 0 else neg}"

    def packet(self, v, c):
        call = c["callsign"].strip().upper()
        t = round(v.tf)
        temp = f"{t:03d}" if t >= 0 else f"-{abs(t):02d}"
        hum = round(v.hum)
        lum = round(v.solar)
        lum_s = f"L{lum:03d}" if lum < 1000 else f"l{lum - 1000:03d}"
        body = (f"@{v.utc.strftime('%d%H%M')}z{self._coord(v.lat, 'N', 'S', 2)}/{self._coord(v.lon, 'E', 'W', 3)}"
                f"_{round(v.wd) % 360:03d}/{round(v.mph):03d}g{round(v.gmph):03d}t{temp}"
                f"r{min(999, round(inch(v.r1h) * 100)):03d}p{min(999, round(inch(v.r24) * 100)):03d}"
                f"P{min(999, round(inch(v.rday) * 100)):03d}h{0 if hum >= 100 else hum:02d}"
                f"b{round(v.slp * 10):05d}{lum_s}.TempestConsole")
        return f"{call}>APRS,TCPIP*:{body}"

    def send(self, v, c):
        if not (v.lat or v.lon):
            raise RuntimeError("Latitude/longitude missing (Settings)")
        call = c["callsign"].strip().upper()
        pkt = self.packet(v, c)
        host = c.get("server") or "cwop.aprs.net"
        with socket.create_connection((host, 14580), timeout=20) as s:
            s.settimeout(20)
            s.recv(512)                                   # server banner
            s.sendall(f"user {call} pass {c.get('passcode') or -1} vers {SOFTWARE}\r\n".encode())
            time.sleep(1)
            try:
                s.recv(512)                               # logresp
            except socket.timeout:
                pass
            s.sendall((pkt + "\r\n").encode())
            time.sleep(1)
        return pkt


class OpenWeatherMap(Service):
    key, name, url = "owm", "OpenWeatherMap", "https://openweathermap.org/stations"
    fields = [("station_id", "Station ID (internal id)", False, ""),
              ("api_key", "API key", True, "")]

    def send(self, v, c):
        body = [{"station_id": c["station_id"], "dt": v.ts, "temperature": round(v.tc, 1),
                 "wind_speed": round(v.ws, 1), "wind_gust": round(v.wg, 1), "wind_deg": round(v.wd),
                 "pressure": round(v.slp, 1), "humidity": round(v.hum), "dew_point": round(v.dewc, 1),
                 "rain_1h": round(v.r1h, 1), "rain_24h": round(v.r24, 1)}]
        r = requests.post("https://api.openweathermap.org/data/3.0/measurements",
                          params={"appid": c["api_key"]}, json=body, headers=UA, timeout=30)
        if r.status_code not in (200, 204):
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:200]}")
        return f"HTTP {r.status_code}"


class Weathercloud(Service):
    key, name, url = "weathercloud", "Weathercloud", "https://app.weathercloud.net"
    fields = [("wid", "Weathercloud ID", False, ""), ("key", "Key", True, "")]
    help = "Free accounts accept one update every 10 minutes."
    interval, min_interval = 600, 60

    def send(self, v, c):
        x10 = lambda val: str(int(round((val or 0) * 10)))
        parts = {"temp": x10(v.tc), "hum": str(round(v.hum)), "bar": x10(v.slp), "dew": x10(v.dewc),
                 "chill": x10(v.chill), "wspd": x10(v.ws), "wspdhi": x10(v.wg), "wdir": str(round(v.wd)),
                 "rain": x10(v.rday), "rainrate": x10(v.rrate), "solarrad": x10(v.solar), "uvi": x10(v.uv),
                 "time": v.utc.strftime("%H%M"), "date": v.utc.strftime("%Y%m%d"), "software": "tempestconsole"}
        path = "".join(f"/{k}/{val}" for k, val in parts.items())
        url = f"http://api.weathercloud.net/v01/set/wid/{c['wid']}/key/{c['key']}{path}"
        return get(url, ok=lambda r: r.ok and r.text.strip() in ("200", ""))


class MeteoMap(Service):
    key, name, url = "meteomap", "MeteoMap", "https://www.meteomap.cloud"
    fields = [("station_id", "Station ID", False, ""), ("password", "Password", True, "")]

    def send(self, v, c):
        p = {"id": c["station_id"], "password": c["password"], "ts": v.ts, "winddir": f"{v.wd:03.0f}",
             "wind": f"{v.ws:.0f}", "windgust": f"{v.wg:.0f}", "hum": f"{v.hum:.0f}", "temp": f"{v.tc:.1f}",
             "windchill": f"{v.chill:.1f}", "rain": f"{v.rday:.1f}", "seapress": f"{v.slp:.1f}",
             "dew": f"{v.dewc:.1f}", "rainrate": f"{v.rrate:.1f}", "uv": f"{v.uv:.1f}", "solar": f"{v.solar:.1f}"}
        return get("https://www.meteomap.cloud/api/v1/weatherdisplay/upload", p,
                   ok=lambda r: r.ok and "OK" in r.text.upper())


class MetOfficeWOW(Service):
    key, name, url = "wow", "Met Office WOW", "https://wow.metoffice.gov.uk"
    fields = [("site_id", "Site ID", False, ""), ("auth_key", "Authentication key (6 digits)", True, "")]

    def send(self, v, c):
        p = {"siteid": c["site_id"], "siteAuthenticationKey": c["auth_key"], "softwaretype": SOFTWARE,
             **wu_params(v)}
        return get("https://wow.metoffice.gov.uk/automaticreading", p)


class CustomHTTP(Service):
    key, name = "custom", "Custom URL (any other network)"
    fields = [("url", "URL with tags", False, "https://example.com/upload?id=MYID&temp={{metric.temp_c:.1f}}")]
    help = "Any site that takes an HTTP GET. Use the same {{tags}} as the Web Feed templates."

    def send(self, v, c):
        from .feeds import render
        url = render(c["url"], v.snap, "")
        return get(url)


SERVICES = [WUnderground(), PWSWeather(), CWOP(), AWEKAS(), Windy(), OpenWeatherMap(),
            Weathercloud(), MeteoMap(), MetOfficeWOW(), CustomHTTP()]
BY_KEY = {s.key: s for s in SERVICES}


# ----------------------------------------------------------------- manager --
class ServiceManager:
    def __init__(self, engine):
        self.engine = engine
        self.state = {s.key: {} for s in SERVICES}
        self._stop = threading.Event()

    def conf(self, key):
        svc = self.engine.cfg.data.setdefault("services", {})
        c = svc.setdefault(key, {})
        s = BY_KEY[key]
        c.setdefault("enabled", False)
        c.setdefault("interval", s.interval)
        for f, _label, _secret, ph in s.fields:
            # only real defaults are pre-filled; other placeholders are just hints
            c.setdefault(f, ph if f in ("station", "passcode", "server") else "")
        return c

    def interval(self, key):
        s, c = BY_KEY[key], self.conf(key)
        lo = 5 if (key == "wu" and c.get("rapidfire")) else s.min_interval
        return max(lo, int(c.get("interval") or s.interval))

    def send(self, key):
        s, c = BY_KEY[key], self.conf(key)
        st = self.state[key]
        st["last_run"] = int(time.time())
        try:
            snap = self.engine.snapshot()
            if not snap.get("has_data"):
                raise RuntimeError("No station data yet")
            if time.time() - snap["time"] > 600:
                raise RuntimeError("Station data is more than 10 minutes old; not sending")
            missing = [label for f, label, secret, _ in s.fields if f != "station" and not str(c.get(f, "")).strip()]
            if missing:
                raise RuntimeError("Missing: " + ", ".join(missing))
            reply = s.send(V(snap, self.engine), c)
            secrets = [str(c.get(f)) for f, _l, sec, _ in s.fields if sec and c.get(f)]
            for sec in secrets:
                reply = reply.replace(sec, "***")
            st.update(last_ok=int(time.time()), last_error=None, reply=reply[:300])
            st["sent"] = st.get("sent", 0) + 1
            return True, reply
        except Exception as e:
            msg = str(e)
            for f, _l, sec, _ in s.fields:
                if sec and c.get(f):
                    msg = msg.replace(str(c[f]), "***")
            st["last_error"] = msg[:300]
            st["failed"] = st.get("failed", 0) + 1
            log.warning("%s upload failed: %s", s.name, msg)
            return False, msg

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="services").start()

    def _loop(self):
        while not self._stop.wait(2):
            now = time.time()
            for s in SERVICES:
                c = self.conf(s.key)
                if not c.get("enabled"):
                    continue
                if now - self.state[s.key].get("last_run", 0) >= self.interval(s.key):
                    threading.Thread(target=self.send, args=(s.key,), daemon=True).start()
                    self.state[s.key]["last_run"] = now

    def describe(self):
        out = []
        for s in SERVICES:
            c = self.conf(s.key)
            out.append({"key": s.key, "name": s.name, "url": s.url, "help": s.help,
                        "interval": s.interval, "min_interval": s.min_interval,
                        "fields": [{"key": f, "label": l, "secret": sec, "placeholder": ph}
                                   for f, l, sec, ph in s.fields],
                        "extra": [{"key": k, "label": l, "type": t} for k, l, t in getattr(s, "extra", [])],
                        "state": self.state[s.key]})
        return out
