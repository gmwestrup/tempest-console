"""SQLite storage for observations, wind, lightning and events (metric units)."""
import sqlite3
import threading
import time
import datetime as dt

SCHEMA = """
CREATE TABLE IF NOT EXISTS obs (
    time INTEGER PRIMARY KEY, serial TEXT,
    wind_lull REAL, wind_avg REAL, wind_gust REAL, wind_dir REAL,
    pressure REAL, temp REAL, humidity REAL, lux REAL, uv REAL, solar REAL,
    rain_1min REAL, precip_type INTEGER, strike_dist REAL, strike_count INTEGER,
    battery REAL
);
CREATE TABLE IF NOT EXISTS strikes (
    time INTEGER, distance REAL, energy REAL
);
CREATE INDEX IF NOT EXISTS ix_strikes_time ON strikes(time);
CREATE TABLE IF NOT EXISTS events (
    time INTEGER, kind TEXT, detail TEXT
);
CREATE INDEX IF NOT EXISTS ix_events_time ON events(time);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY, value TEXT
);
CREATE TABLE IF NOT EXISTS daily (
    date TEXT PRIMARY KEY, data TEXT
);
"""

OBS_COLS = ["time", "serial", "wind_lull", "wind_avg", "wind_gust", "wind_dir",
            "pressure", "temp", "humidity", "lux", "uv", "solar", "rain_1min",
            "precip_type", "strike_dist", "strike_count", "battery"]


def local_midnight(ts=None, days_ago=0):
    d = dt.datetime.fromtimestamp(ts or time.time()).date() - dt.timedelta(days=days_ago)
    return int(dt.datetime.combine(d, dt.time()).timestamp())


class Store:
    def __init__(self, path):
        self.path = path
        self._lock = threading.Lock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def _q(self, sql, args=()):
        with self._lock:
            return [dict(r) for r in self.conn.execute(sql, args).fetchall()]

    def _x(self, sql, args=()):
        with self._lock:
            self.conn.execute(sql, args)
            self.conn.commit()

    # ---- writes
    def add_obs(self, o):
        self._x(f"INSERT OR REPLACE INTO obs ({','.join(OBS_COLS)}) "
                f"VALUES ({','.join('?' * len(OBS_COLS))})",
                [o.get(c) for c in OBS_COLS])

    def bulk_obs(self, rows):
        if not rows:
            return
        with self._lock:
            self.conn.executemany(
                f"INSERT OR REPLACE INTO obs ({','.join(OBS_COLS)}) VALUES ({','.join('?' * len(OBS_COLS))})",
                [[r.get(c) for c in OBS_COLS] for r in rows])
            self.conn.commit()

    def merge_obs(self, rows, replace=False):
        """Add observations from another source without double-counting a minute.

        The cloud and the local listener can record the same minute with
        timestamps a few seconds apart, so 'the same minute' means within 30 s.
        replace=False: keep what's already here, only fill missing minutes.
        replace=True:  the cloud row wins; nearby local rows are removed first.
        Returns the number of rows written."""
        written = 0
        cols = ",".join(OBS_COLS)
        marks = ",".join("?" * len(OBS_COLS))
        with self._lock:
            cur = self.conn.cursor()
            for r in rows:
                t = r.get("time")
                if not t:
                    continue
                near = cur.execute("SELECT time FROM obs WHERE time BETWEEN ? AND ?",
                                   (t - 30, t + 30)).fetchall()
                if near and not replace:
                    continue
                if near:
                    cur.execute("DELETE FROM obs WHERE time BETWEEN ? AND ?", (t - 30, t + 30))
                cur.execute(f"INSERT OR REPLACE INTO obs ({cols}) VALUES ({marks})",
                            [r.get(c) for c in OBS_COLS])
                written += 1
            self.conn.commit()
        return written

    def times_between(self, start, end):
        with self._lock:
            return [t for (t,) in self.conn.execute(
                "SELECT time FROM obs WHERE time >= ? AND time < ? ORDER BY time", (start, end))]

    def clear_daily_range(self, from_iso, to_iso):
        self._x("DELETE FROM daily WHERE date >= ? AND date <= ?", (from_iso, to_iso))

    def replace_lightning(self, start, end, cloud):
        """cloud: {minute_number: (count, distance)} validated by WeatherFlow.
        Every local minute in [start, end) gets the cloud value (0 if the cloud
        has none), and raw strike events in the range are replaced."""
        with self._lock:
            rows = self.conn.execute("SELECT time FROM obs WHERE time >= ? AND time < ?",
                                     (start, end)).fetchall()
            upd = []
            for (t,) in rows:
                c = cloud.get(t // 60) or cloud.get(t // 60 - 1) or cloud.get(t // 60 + 1)
                upd.append((c[0] if c else 0, c[1] if c else None, t))
            self.conn.executemany("UPDATE obs SET strike_count = ?, strike_dist = ? WHERE time = ?", upd)
            self.conn.execute("DELETE FROM strikes WHERE time >= ? AND time < ?", (start, end))
            self.conn.executemany("INSERT INTO strikes VALUES (?,?,NULL)",
                                  [(m * 60, d) for m, (n, d) in cloud.items() if n])
            self.conn.execute("DELETE FROM events WHERE kind = 'strike' AND time >= ? AND time < ?",
                              (start, end))
            self.conn.commit()

    def add_strike(self, s):
        self._x("INSERT INTO strikes VALUES (?,?,?)",
                (s["time"], s["distance"], s["energy"]))

    def add_event(self, ts, kind, detail=""):
        self._x("INSERT INTO events VALUES (?,?,?)", (int(ts), kind, detail))

    def prune(self, keep_days):
        if not keep_days:
            return
        cutoff = int(time.time()) - keep_days * 86400
        for t in ("obs", "strikes", "events"):
            self._x(f"DELETE FROM {t} WHERE time < ?", (cutoff,))

    # ---- reads
    def latest_obs(self):
        r = self._q("SELECT * FROM obs ORDER BY time DESC LIMIT 1")
        return r[0] if r else None

    def obs_near(self, ts, window=900):
        r = self._q("SELECT * FROM obs WHERE time BETWEEN ? AND ? "
                    "ORDER BY ABS(time - ?) LIMIT 1", (ts - window, ts + window, ts))
        return r[0] if r else None

    def rain_between(self, start, end=None):
        end = end or int(time.time()) + 60
        r = self._q("SELECT COALESCE(SUM(rain_1min),0) AS mm FROM obs "
                    "WHERE time >= ? AND time < ?", (start, end))
        return r[0]["mm"]

    def rain_rate_mmhr(self):
        """Rain over the last 10 minutes scaled to an hourly rate."""
        now = int(time.time())
        mm = self.rain_between(now - 600, now + 60)
        return mm * 6

    def strikes_since(self, ts):
        return self._q("SELECT * FROM strikes WHERE time >= ? ORDER BY time DESC", (ts,))

    def extremes(self, start, end=None):
        end = end or int(time.time()) + 60
        r = self._q("""SELECT MAX(temp) tmax, MIN(temp) tmin, AVG(temp) tavg,
                       MAX(humidity) hmax, MIN(humidity) hmin,
                       MAX(pressure) pmax, MIN(pressure) pmin,
                       MAX(wind_gust) gust, AVG(wind_avg) wavg,
                       MAX(uv) uv, MAX(solar) solar,
                       COALESCE(SUM(rain_1min),0) rain,
                       COALESCE(SUM(strike_count),0) strikes,
                       COUNT(*) n
                       FROM obs WHERE time >= ? AND time < ?""", (start, end))
        row = r[0]
        if row["n"]:
            for col, key in (("temp", "tmax_time"), ("temp", "tmin_time"),
                             ("wind_gust", "gust_time")):
                agg = "MAX" if key in ("tmax_time", "gust_time") else "MIN"
                t = self._q(f"SELECT time FROM obs WHERE time >= ? AND time < ? "
                            f"AND {col} = (SELECT {agg}({col}) FROM obs WHERE time >= ? AND time < ?) "
                            f"LIMIT 1", (start, end, start, end))
                row[key] = t[0]["time"] if t else None
        return row

    def series(self, start, end, bucket_seconds):
        """Averaged series for charts; bucket_seconds controls resolution."""
        return self._q(f"""
            SELECT (time / {bucket_seconds}) * {bucket_seconds} AS t,
                   AVG(temp) temp, AVG(humidity) humidity, AVG(pressure) pressure,
                   AVG(wind_avg) wind_avg, MAX(wind_gust) wind_gust,
                   AVG(wind_dir) wind_dir, AVG(solar) solar, MAX(uv) uv,
                   SUM(rain_1min) rain, SUM(strike_count) strikes
            FROM obs WHERE time >= ? AND time < ?
            GROUP BY t ORDER BY t""", (start, end))

    def daily_summaries(self, start, end):
        """One row per local day between start and end (epoch seconds)."""
        days = []
        d = dt.datetime.fromtimestamp(start).date()
        last = dt.datetime.fromtimestamp(end).date()
        while d <= last:
            s = int(dt.datetime.combine(d, dt.time()).timestamp())
            e = int(dt.datetime.combine(d + dt.timedelta(days=1), dt.time()).timestamp())
            row = self.extremes(s, e)
            row["date"] = d.isoformat()
            days.append(row)
            d += dt.timedelta(days=1)
        return days

    def rows(self, start, end=None):
        end = end or int(time.time()) + 60
        return self._q("SELECT * FROM obs WHERE time >= ? AND time < ? ORDER BY time",
                       (start, end))

    def last_rows(self, n):
        return list(reversed(self._q("SELECT * FROM obs ORDER BY time DESC LIMIT ?", (n,))))

    def last_strike(self):
        r = self._q("SELECT * FROM strikes ORDER BY time DESC LIMIT 1")
        if r:
            return r[0]
        r = self._q("SELECT time, strike_dist AS distance FROM obs WHERE strike_count > 0 "
                    "ORDER BY time DESC LIMIT 1")
        return r[0] if r else None

    def meta_get(self, key, default=None):
        r = self._q("SELECT value FROM meta WHERE key = ?", (key,))
        return r[0]["value"] if r else default

    def meta_set(self, key, value):
        if value is None:
            self._x("DELETE FROM meta WHERE key = ?", (key,))
        else:
            self._x("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, str(value)))

    def get_daily(self, date_iso):
        r = self._q("SELECT data FROM daily WHERE date = ?", (date_iso,))
        return r[0]["data"] if r else None

    def put_daily(self, date_iso, data):
        self._x("INSERT OR REPLACE INTO daily VALUES (?,?)", (date_iso, data))

    def clear_daily(self, from_iso=None):
        if from_iso:
            self._x("DELETE FROM daily WHERE date >= ?", (from_iso,))
        else:
            self._x("DELETE FROM daily")

    def all_daily(self):
        return self._q("SELECT date, data FROM daily ORDER BY date")

    def first_time(self):
        r = self._q("SELECT MIN(time) t FROM obs")
        return r[0]["t"]

    def recent_events(self, limit=50):
        return self._q("SELECT * FROM events ORDER BY time DESC LIMIT ?", (limit,))
