"""History import.

1. Weather Display logs (logfiles\\MYYYYlg.txt + MYYYYvantagelog.txt): one row per
   minute, in WD's display units (taken from Settings, e.g. F, inHg, mph, in). Re-running is safe:
   minutes already in the database are kept and only missing minutes are added,
   so on switch-over day the newest WD logs can be imported again to close the gap
   without counting any rain twice.

2. Tempest cloud (REST API): one-minute observations straight from the Tempest
   account. 'Fill from Tempest cloud' replaces the chosen days with them (for
   data the old software got wrong, e.g. missed rain).
"""
import datetime as dt
import logging
import os
import re
import threading
import time

import requests

from . import wx
from .store import OBS_COLS

log = logging.getLogger("tempest.import")
LG = re.compile(r"^(\d{1,2})(\d{4})lg\.txt$", re.I)


def station_pressure(slp_mb, elev_m, temp_c):
    """Inverse of wx.sea_level_pressure."""
    if slp_mb is None or not elev_m:
        return slp_mb
    t = 15.0 if temp_c is None else temp_c
    return slp_mb * (1 - (0.0065 * elev_m) / (t + 0.0065 * elev_m + 273.15)) ** 5.257


CLOUD_FIELDS = ["time", "wind_lull", "wind_avg", "wind_gust", "wind_dir", "wind_interval",
                "pressure", "temp", "humidity", "lux", "uv", "solar", "rain_1min", "precip_type",
                "strike_dist", "strike_count", "battery", "report_interval"]


def cloud_rows(data):
    """Rows from a /observations/device response (same layout as obs_st)."""
    rows = []
    for ob in (data or {}).get("obs") or []:
        if not ob or not ob[0]:
            continue
        rec = dict(zip(CLOUD_FIELDS, ob))
        rec["serial"] = "cloud"
        rows.append(rec)
    return rows


class Importer:
    def __init__(self, engine, wddata=None):
        self.engine = engine
        self.wddata = wddata
        self.status = {"running": False, "message": "", "done": 0, "total": 0, "error": None}

    # --------------------------------------------------------------- WD --
    def find_wd_logs(self, folder):
        files = []
        for name in os.listdir(folder):
            m = LG.match(name)
            if m:
                files.append((int(m.group(2)), int(m.group(1)), os.path.join(folder, name)))
        return sorted(files)

    def import_wd(self, folder, units=None, since=None):
        """units: dict like config['units'] describing the log's units."""
        u = units or self.engine.cfg["units"]
        elev = float(self.engine.cfg["station"].get("elevation_m") or 0)
        files = self.find_wd_logs(folder)
        if since:
            files = [f for f in files if (f[0], f[1]) >= (since.year, since.month)]
        self.status.update(total=len(files), done=0, error=None)
        first_day = None
        for year, month, path in files:
            self.status["message"] = f"Importing {os.path.basename(path)}"
            sol = self._vantage(path.replace("lg.txt", "vantagelog.txt"))
            rows, prev_daily, prev_day = [], None, None
            with open(path, "r", encoding="latin-1", errors="replace") as f:
                for line in f:
                    p = line.split()
                    if len(p) < 17 or not p[0].isdigit():
                        continue
                    try:
                        d, mo, yr, hh, mm = (int(x) for x in p[:5])
                        temp, hum, dew, baro, wind, gust, wdir = (float(x) for x in p[5:12])
                        daily = float(p[13])
                        ts = int(dt.datetime(yr, mo, d, hh, mm).timestamp())
                    except ValueError:
                        continue
                    if since and ts < int(dt.datetime.combine(since, dt.time()).timestamp()):
                        continue
                    day = (yr, mo, d)
                    if day != prev_day:
                        prev_daily, prev_day = 0.0, day
                    inc = daily - prev_daily if daily >= prev_daily else daily
                    prev_daily = daily
                    t_c = wx.to_metric_temp(temp, u["temp"])
                    slp = baro / 0.0295300 if u["pressure"] == "inhg" else baro
                    s = sol.get((d, mo, yr, hh, mm), (None, None))
                    rows.append({
                        "time": ts, "serial": "WD-import",
                        "wind_lull": None,
                        "wind_avg": wx.to_metric_wind(wind, u["wind"]),
                        "wind_gust": wx.to_metric_wind(gust, u["wind"]),
                        "wind_dir": wdir, "pressure": station_pressure(slp, elev, t_c),
                        "temp": t_c, "humidity": hum, "lux": None,
                        "uv": s[1], "solar": s[0],
                        "rain_1min": wx.to_metric_rain(max(0.0, inc), u["rain"]),
                        "precip_type": 1 if inc > 0 else 0,
                        "strike_dist": None, "strike_count": 0, "battery": None,
                    })
            # Minutes already recorded (e.g. by this app) are kept: never double-count rain
            self.engine.store.merge_obs(rows, replace=False)
            if rows:
                d0 = dt.date.fromtimestamp(rows[0]["time"])
                first_day = min(first_day, d0) if first_day else d0
            self.status["done"] += 1
        if self.wddata and first_day:
            self.wddata.invalidate(first_day)
        self.status["message"] = f"Imported {len(files)} month(s) of Weather Display logs"
        return first_day

    def _vantage(self, path):
        out = {}
        if not os.path.exists(path):
            return out
        with open(path, "r", encoding="latin-1", errors="replace") as f:
            for line in f:
                p = line.split()
                if len(p) < 7 or not p[0].isdigit():
                    continue
                try:
                    out[tuple(int(x) for x in p[:5])] = (float(p[5]), float(p[6]))
                except ValueError:
                    pass
        return out

    # ------------------------------------------------------------ cloud --
    def device_id(self):
        st = self.engine.cfg["station"]
        if st.get("device_id"):
            return st["device_id"]
        r = requests.get(f"https://swd.weatherflow.com/swd/rest/stations/{st['station_id']}",
                         params={"token": st["api_token"]}, timeout=20)
        r.raise_for_status()
        for dev in (r.json().get("stations") or [{}])[0].get("devices", []):
            if dev.get("device_type") == "ST":
                self.engine.cfg.update({"station": {"device_id": dev["device_id"]}})
                return dev["device_id"]
        raise RuntimeError("No Tempest (ST) device found on this station")

    def import_cloud(self, start, end=None):
        """Replace minutes between start and end (dates) with Tempest cloud data."""
        st = self.engine.cfg["station"]
        if not (st.get("station_id") and st.get("api_token")):
            raise RuntimeError("Station ID and access token are needed (Settings)")
        dev = self.device_id()
        end = end or dt.date.today()
        days = (end - start).days + 1
        self.status.update(total=days, done=0, error=None)
        d = start
        while d <= end:
            self.status["message"] = f"Tempest cloud: {d.isoformat()}"
            a = int(dt.datetime.combine(d, dt.time()).timestamp())
            r = requests.get(f"https://swd.weatherflow.com/swd/rest/observations/device/{dev}",
                             params={"time_start": a, "time_end": a + 86399, "token": st["api_token"]},
                             timeout=60)
            if r.status_code == 429:
                time.sleep(30)
                continue
            r.raise_for_status()
            rows = cloud_rows(r.json())
            self.engine.store.merge_obs(rows, replace=True)
            self.status["done"] += 1
            d += dt.timedelta(days=1)
            time.sleep(0.7)   # stay well under the API rate limit
        if self.wddata:
            self.wddata.invalidate(start)
        self.status["message"] = f"Filled {days} day(s) from the Tempest cloud"

    # ------------------------------------------------------------ async --
    def run_async(self, fn, *args):
        if self.status.get("running"):
            raise RuntimeError("An import is already running")

        def go():
            self.status.update(running=True, error=None)
            try:
                fn(*args)
            except Exception as e:
                log.exception("Import failed")
                self.status["error"] = str(e).replace(self.engine.cfg["station"].get("api_token") or "\0", "***")
            finally:
                self.status["running"] = False
        threading.Thread(target=go, daemon=True, name="import").start()
