"""Aggregations over the observation history used by the WD-format files."""
import datetime as dt
import json
import math
import time

from .. import wx
from . import calc

DAY = 86400


def midnight(d):
    return int(dt.datetime.combine(d, dt.time()).timestamp())


class WDData:
    def __init__(self, engine):
        self.engine = engine
        self.store = engine.store
        self._cache = {}

    # ------------------------------------------------------------ config --
    @property
    def elev(self):
        return float(self.engine.cfg["station"].get("elevation_m") or 0)

    @property
    def lat(self):
        return float(self.engine.cfg["station"].get("latitude") or 0)

    @property
    def lon(self):
        return float(self.engine.cfg["station"].get("longitude") or 0)

    # --------------------------------------------------------- enrichment --
    def enrich(self, r):
        t, rh, ws = r["temp"], r["humidity"], r["wind_avg"]
        r["slp"] = wx.sea_level_pressure(r["pressure"], self.elev, t)
        r["dew"] = wx.dew_point(t, rh)
        r["hi"] = calc.heat_index(t, rh)
        r["wc"] = calc.wind_chill(t, ws)
        r["hx"] = calc.humidex(t, rh)
        r["at"] = calc.apparent(t, rh, ws)
        r["rain"] = r.get("rain_1min") or 0.0
        return r

    def rows(self, start, end=None):
        return [self.enrich(r) for r in self.store.rows(start, end)]

    # ------------------------------------------------------- day summary --
    def day_stats(self, d, rows=None):
        """Statistics for local date d. Past days are cached in memory and in
        the database (table 'daily'), so long-term records stay fast."""
        key = ("day", d)
        past = d < dt.date.today()
        if past and key in self._cache:
            return self._cache[key]
        if past:
            raw = self.store.get_daily(d.isoformat())
            if raw:
                st = json.loads(raw)
                st["date"] = d
                self._cache[key] = st
                return st
        s = midnight(d)
        rows = rows if rows is not None else self.rows(s, s + DAY)
        st = summarize(rows)
        st["date"] = d
        if past and (d < dt.date.today() - dt.timedelta(days=1) or time.time() > midnight(dt.date.today()) + 300):
            self.store.put_daily(d.isoformat(), json.dumps({k: v for k, v in st.items() if k != "date"}))
            self._cache[key] = st
        return st

    def all_days(self):
        """Every day with data, oldest first (builds missing summaries)."""
        first = self.store.first_time()
        if not first:
            return []
        d = dt.date.fromtimestamp(first)
        out = []
        today = dt.date.today()
        while d <= today:
            st = self.day_stats(d)
            if st.get("n"):
                out.append(st)
            d += dt.timedelta(days=1)
        return out

    def invalidate_range(self, d0, d1):
        """Forget cached summaries for dates d0..d1 (after history was added)."""
        for k in [k for k in self._cache if k[0] == "day" and d0 <= k[1] <= d1]:
            del self._cache[k]
        self.store.clear_daily_range(d0.isoformat(), d1.isoformat())

    def invalidate(self, from_date=None):
        self._cache.clear()
        self.store.clear_daily(from_date.isoformat() if from_date else None)

    def rain_between(self, start, end=None):
        return self.store.rain_between(start, end)

    def rain_totals(self):
        today = dt.date.today()
        m0 = midnight(today)
        return {
            "today": self.rain_between(m0),
            "yesterday": self.rain_between(m0 - DAY, m0),
            "month": self.rain_between(midnight(today.replace(day=1))),
            "year": self.rain_between(midnight(today.replace(month=1, day=1))),
            "since_9am": self.rain_between(m0 + 9 * 3600 if time.time() >= m0 + 9 * 3600
                                           else m0 - 15 * 3600),
        }


def _ext(rows, key, fn):
    best = None
    for r in rows:
        v = r.get(key)
        if v is None:
            continue
        if best is None or fn(v, best[0]):
            best = (v, r["time"], r)
    return best


def summarize(rows):
    st = {"n": len(rows)}
    if not rows:
        return st
    gt = lambda a, b: a > b
    lt = lambda a, b: a < b
    for key in ("temp", "humidity", "dew", "slp", "hi", "wc", "hx", "at", "wind_avg",
                "wind_gust", "solar", "uv", "rain"):
        hi = _ext(rows, key, gt)
        lo = _ext(rows, key, lt)
        st[key + "_max"], st[key + "_max_t"] = (hi[0], hi[1]) if hi else (None, None)
        st[key + "_min"], st[key + "_min_t"] = (lo[0], lo[1]) if lo else (None, None)
        if hi and key == "wind_gust":
            st["wind_gust_max_dir"] = hi[2].get("wind_dir")
        if hi and key == "wind_avg":
            st["wind_avg_max_dir"] = hi[2].get("wind_dir")
        vals = [r[key] for r in rows if r.get(key) is not None]
        st[key + "_avg"] = sum(vals) / len(vals) if vals else None
    st["rain_total"] = sum(r["rain"] for r in rows)
    st["strikes"] = sum(r.get("strike_count") or 0 for r in rows)
    st["wind_run_km"] = sum((r["wind_avg"] or 0) * 60 for r in rows) / 1000.0
    # vector-average (dominant) direction, weighted by speed
    x = sum((r["wind_avg"] or 0) * math.sin(math.radians(r["wind_dir"] or 0)) for r in rows)
    y = sum((r["wind_avg"] or 0) * math.cos(math.radians(r["wind_dir"] or 0)) for r in rows)
    st["dir_avg"] = (math.degrees(math.atan2(x, y)) + 360) % 360 if (x or y) else 0
    # degree days (base 65F) from mean of high/low, as NOAA reports do
    if st["temp_max"] is not None:
        mean_f = wx.c_to_f(st["temp_avg"])
        st["hdd"] = max(0.0, 65 - mean_f)
        st["cdd"] = max(0.0, mean_f - 65)
    st["sun_minutes"] = sum(1 for r in rows if (r.get("solar") or 0) >= 120)
    dayt = [r["temp"] for r in rows if r.get("temp") is not None
            and 6 <= dt.datetime.fromtimestamp(r["time"]).hour < 18]
    night = [r["temp"] for r in rows if r.get("temp") is not None
             and dt.datetime.fromtimestamp(r["time"]).hour < 6]
    st["day_mean"] = sum(dayt) / len(dayt) if dayt else None
    st["night_mean"] = sum(night) / len(night) if night else None
    st["rain_rate_max_hr"] = (st.get("rain_max") or 0) * 60
    st["first_t"], st["last_t"] = rows[0]["time"], rows[-1]["time"]
    return st
