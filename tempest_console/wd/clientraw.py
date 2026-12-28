"""clientraw.txt, clientrawhour.txt and clientrawdaily.txt in Weather Display's
space-separated formats. Field positions and number formats match the files
Weather Display 10.37S produces.

clientraw units: wind knots, temperature C, pressure hPa, rain mm.
"""
import datetime as dt
import math
import time

from .. import wx
from . import calc
from .data import DAY, midnight

KTS = calc.KTS
VERSION = "10.37S152"

# decimals per clientraw.txt field (from a real WD 10.37S file); 's' = text
FMT = [0, 1, 1, 0, 1, 0, 1, 3, 1, 1, 2, 2, 1, 0, 1, 0, 1, 0, 0, 1, 1, 1, 1, 1, 1, 1, 0, 0, 0, 0,
       0, 0, 's', 0, 0, 0, 0, 2, 2, 0, 0, 0, 0, 0, 1, 1, 1, 1, 0, 's', 1, 0, 0, 0, 0, 0, 0, 0, 0,
       0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 's', 1, 1, 1, 1, 1, 0, 0, 0, 0, 0, 0, 0, 0,
       0, 0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 0, 's', 's',
       0, 0, 0, 1, 1, 0, 0, 0, 0, 0, 1, 1, 1, 1, 1, 1, 0, 's', 's', 1, 1, 1, 1, 0, 0, 1, 0, 0, 0,
       0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 5, 5, 1, 0, 0, 1, 's', 1, 1, 1, 1, 1, 1, 1, 's',
       's', 0, 's']

# WD condition icon numbers (field 48)
ICONS = {"sunny": 0, "clearnight": 1, "cloudy": 2, "mostlycloudy": 3, "cloudynight": 4,
         "dry": 5, "fog": 6, "haze": 7, "heavyrain": 8, "mainlysunny": 9, "mist": 10,
         "nightfog": 11, "nightheavyrain": 12, "nightovercast": 13, "nightrain": 14,
         "nightshowers": 15, "nightsnow": 16, "nightthunder": 17, "overcast": 18,
         "partlycloudy": 19, "rain": 20, "hardrain": 21, "showers": 22, "sleet": 23,
         "sleetshowers": 24, "snow": 25, "snowmelt": 26, "snowshowers": 27,
         "sunny2": 28, "thundershowers": 29, "thundershowers2": 30, "thunderstorms": 31,
         "tornado": 32, "windy": 33, "stoppedraining": 34, "windyrain": 35}


def fmt(v, d):
    if d == "s":
        return str(v).replace(" ", "_")
    if v is None:
        v = 0
    if d == 0:
        return str(int(round(v)))
    return f"{v:.{d}f}"


def k(ms):
    return None if ms is None else ms * KTS


def _hourly(rows, hours, key, agg="avg", end=None):
    """Values per hour for the last `hours` hours, oldest first."""
    end = end or time.time()
    out = []
    for h in range(hours, 0, -1):
        a, b = end - h * 3600, end - (h - 1) * 3600
        vals = [r[key] for r in rows if a <= r["time"] < b and r.get(key) is not None]
        if not vals:
            out.append(out[-1] if out else 0.0)
        elif agg == "avg":
            out.append(sum(vals) / len(vals))
        elif agg == "last":
            out.append(vals[-1])
        else:
            out.append(sum(vals))
    return out


def conditions(engine, s, rain_rate_mmhr, is_day):
    """WD-style weather description and icon number."""
    fc = engine.forecast_display() or {}
    cond = (fc.get("conditions") or "").lower()
    icon = (fc.get("icon") or "").lower()
    raining = rain_rate_mmhr > 0
    if raining:
        intensity = wx.rain_intensity(rain_rate_mmhr)
        desc_rain = f"{intensity}_rain" if intensity not in ("None",) else "Rain"
        if "thunder" in cond or "thunder" in icon:
            return f"Thunderstorm/{desc_rain}", ICONS["thunderstorms"]
        if rain_rate_mmhr >= 4:
            return f"Heavy_rain/{desc_rain}", ICONS["heavyrain" if is_day else "nightheavyrain"]
        return f"Rain/{desc_rain}", ICONS["rain" if is_day else "nightrain"]
    if "snow" in icon or "snow" in cond:
        base, ic = "Snow", ICONS["snow" if is_day else "nightsnow"]
    elif "fog" in icon:
        base, ic = "Fog", ICONS["fog" if is_day else "nightfog"]
    elif "partly" in icon or "partly" in cond:
        base, ic = "Partly_cloudy", ICONS["partlycloudy" if is_day else "cloudynight"]
    elif "cloudy" in icon or "cloud" in cond:
        base, ic = "Overcast", ICONS["overcast" if is_day else "nightovercast"]
    elif "clear" in icon or "clear" in cond or "sunny" in cond:
        base, ic = ("Sunny", ICONS["sunny"]) if is_day else ("Clear", ICONS["clearnight"])
    else:
        base, ic = ("Dry", ICONS["dry"])
    return f"{base}/Dry", ic


class ClientRaw:
    def __init__(self, data):
        self.d = data
        self.engine = data.engine
        self.cfg = data.engine.cfg

    def station_name(self):
        wd = self.cfg.data.get("wd", {})
        return wd.get("station_name") or self.cfg["station"]["name"]

    # ------------------------------------------------------------------
    def build(self):
        now = int(time.time())
        nowdt = dt.datetime.now()
        today = nowdt.date()
        m0 = midnight(today)
        day_rows = self.d.rows(m0)
        if not day_rows:
            day_rows = self.d.rows(now - 3 * 3600)
        if not day_rows:
            return None
        hour_rows = self.d.rows(now - 11 * 3600)
        cur = day_rows[-1]
        st = self.d.day_stats(today, day_rows)
        rain = self.d.rain_totals()
        last60 = [r for r in hour_rows if r["time"] >= now - 3600]
        last10m = [r for r in hour_rows if r["time"] >= now - 600] or [cur]
        prev_hr = min(hour_rows, key=lambda r: abs(r["time"] - (cur["time"] - 3600)))

        t, rh = cur["temp"], cur["humidity"]
        rain_rate_min = (cur["rain"] or 0)                      # mm in last minute
        rate_hr = self.engine.store.rain_rate_mmhr()
        max_rate_min = st.get("rain_max") or 0
        lat, lon = self.d.lat, self.d.lon
        clear = calc.clear_sky_solar(lat, lon) if (lat or lon) else 0
        solar_pct = (cur["solar"] or 0) / clear * 100 if clear > 20 else 0
        is_day = calc.solar_elevation(lat, lon) > -0.833 if (lat or lon) else 6 <= nowdt.hour < 18
        desc, icon = conditions(self.engine, cur, rate_hr, is_day)
        strike = self.engine.store.last_strike()
        strikes_min = sum(r.get("strike_count") or 0 for r in day_rows[-1:])
        gust_hr = max(last60, key=lambda r: r["wind_gust"] or 0) if last60 else cur
        wind20 = [k(r["wind_avg"]) for r in hour_rows[-20:]]
        wind20 = [wind20[0]] * (20 - len(wind20)) + wind20
        dirs10 = [r["wind_dir"] or 0 for r in hour_rows[-10:]]
        dirs10 = [dirs10[0]] * (10 - len(dirs10)) + dirs10
        avg10 = sum(r["wind_avg"] or 0 for r in last10m) / len(last10m)
        x = sum((r["wind_avg"] or 0) * math.sin(math.radians(r["wind_dir"] or 0)) for r in last10m)
        y = sum((r["wind_avg"] or 0) * math.cos(math.radians(r["wind_dir"] or 0)) for r in last10m)
        dir10 = (math.degrees(math.atan2(x, y)) + 360) % 360 if (x or y) else (cur["wind_dir"] or 0)
        # rain total at the end of each of the last 10 hours
        rain10 = []
        for h in range(9, -1, -1):
            edge = now - h * 3600
            day_start = midnight(dt.date.fromtimestamp(edge - 1))
            rain10.append(self.engine.store.rain_between(day_start, edge))
        trend = lambda a, b, tol: 1 if a - b > tol else (-1 if b - a > tol else 0)
        status = self.engine.status()
        batt = cur.get("battery") or status.get("station_voltage") or 0

        v = [None] * 178
        v[0] = 12345
        v[1] = k(cur["wind_avg"]); v[2] = k(cur["wind_gust"]); v[3] = cur["wind_dir"]
        v[4] = t; v[5] = rh; v[6] = cur["slp"]
        v[7] = rain["today"]; v[8] = rain["month"]; v[9] = rain["year"]
        v[10] = rain_rate_min; v[11] = max_rate_min
        v[12] = 21.1; v[13] = 44            # no indoor sensor on a Tempest (WD's defaults)
        v[14] = 100.0; v[15] = icon; v[16] = 0.0; v[17] = 0; v[18] = 0
        v[19] = rain["yesterday"]
        for i in range(20, 26): v[i] = -100.0
        for i in range(26, 29): v[i] = -100
        v[29], v[30], v[31] = nowdt.hour, nowdt.minute, nowdt.second
        v[32] = f"{self.station_name()}-{nowdt.strftime('%I:%M:%S').lstrip('0')}_{nowdt.strftime('%p')}"
        v[33] = st.get("strikes", 0); v[34] = solar_pct
        v[35], v[36] = nowdt.day, nowdt.month
        v[37] = batt; v[38] = batt
        for i in range(39, 44): v[i] = 100
        v[44] = cur["wc"]; v[45] = cur["hx"]
        v[46] = st["temp_max"]; v[47] = st["temp_min"]
        v[48] = icon; v[49] = desc
        v[50] = (cur["slp"] or 0) - (prev_hr["slp"] or 0)
        for i, w in enumerate(wind20): v[51 + i] = w
        v[71] = k(st["wind_gust_max"]); v[72] = cur["dew"]
        v[73] = calc.cloud_base_ft(t, cur["dew"])
        v[74] = nowdt.strftime("%m/%d/%Y")
        v[75] = st["hx_max"]; v[76] = st["hx_min"]; v[77] = st["wc_max"]; v[78] = st["wc_min"]
        v[79] = cur["uv"]
        for i, w in enumerate(_hourly(hour_rows, 10, "wind_avg")): v[80 + i] = k(w)
        for i, w in enumerate(_hourly(hour_rows, 10, "temp", "last")): v[90 + i] = w
        for i, w in enumerate(rain10): v[100 + i] = w
        v[110] = st["hi_max"]; v[111] = st["hi_min"]; v[112] = cur["hi"]
        v[113] = k(st["wind_avg_max"])
        v[114] = cur.get("strike_count") or 0
        if strike:
            sd = dt.datetime.fromtimestamp(strike["time"])
            v[115] = sd.strftime("%H:%M:%S"); v[116] = sd.strftime("%Y/%m/%d")
        else:
            v[115] = "00:00:00"; v[116] = "2000/01/01"
        v[117] = dir10; v[118] = 0; v[119] = 0
        v[120] = -100.0; v[121] = -100.0
        for i in range(122, 127): v[i] = -100
        v[127] = cur["solar"]; v[128] = 21.1; v[129] = 21.1
        v[130] = cur["at"]; v[131] = st["slp_max"]; v[132] = st["slp_min"]
        v[133] = k(gust_hr["wind_gust"]); v[134] = calc.ampm(gust_hr["time"])
        v[135] = calc.ampm(st["wind_gust_max_t"])
        v[136] = st["at_max"]; v[137] = st["at_min"]
        v[138] = st["dew_max"]; v[139] = st["dew_min"]
        v[140] = k(cur["wind_gust"]); v[141] = nowdt.year; v[142] = 0.0
        v[143] = trend(t, prev_hr["temp"], 0.1)
        v[144] = trend(rh, prev_hr["humidity"], 1)
        v[145] = trend(cur["hx"], prev_hr["hx"], 0.1)
        for i, w in enumerate(dirs10): v[146 + i] = w
        v[156] = 0.0; v[157] = 255.0; v[158] = k(avg10)
        v[159] = calc.wet_bulb(t, rh)
        v[160] = lat; v[161] = -lon            # WD: longitude positive = west
        v[162] = rain["since_9am"]; v[163] = st["humidity_max"]; v[164] = st["humidity_min"]
        v[165] = rain["today"]; v[166] = calc.ampm(st["wc_min_t"])
        for i in range(167, 173): v[i] = 0.0
        v[173] = clear
        v[174] = calc.ampm(st["temp_max_t"]); v[175] = calc.ampm(st["temp_min_t"])
        v[176] = st.get("solar_max") or 0
        v[177] = f"!!C{VERSION}!!"
        return " ".join(fmt(val, FMT[i]) for i, val in enumerate(v)) + " "

    # ------------------------------------------------------------------
    def build_hour(self):
        """clientrawhour.txt: last 60 minutes of wind/gust/dir/temp/hum/baro/rain/solar,
        then solar and UV for the last 24 hours at 15-minute steps."""
        now = int(time.time())
        rows = self.d.rows(now - DAY - 900)
        if not rows:
            return None
        m0 = midnight(dt.date.today())
        last = rows[-60:]
        last = [last[0]] * (60 - len(last)) + last
        # running daily rain total per minute
        day_tot, tot, prev_day = [], 0.0, None
        for r in rows:
            d = dt.date.fromtimestamp(r["time"])
            if d != prev_day:
                tot, prev_day = 0.0, d
            tot += r["rain"]
            day_tot.append(tot)
        rain60 = day_tot[-60:]
        rain60 = [rain60[0]] * (60 - len(rain60)) + rain60
        f = ["12345"]
        f += [fmt(k(r["wind_avg"]), 0) for r in last]
        f += [fmt(k(r["wind_gust"]), 0) for r in last]
        f += [fmt(r["wind_dir"], 0) for r in last]
        f += [fmt(r["temp"], 1) for r in last]
        f += [fmt(r["humidity"], 0) for r in last]
        f += [fmt(r["slp"], 1) for r in last]
        f += [fmt(x, 1) for x in rain60]
        f += [fmt(r["solar"], 1) for r in last]
        for key, d in (("solar", 1), ("uv", 1)):
            for i in range(95, -1, -1):
                a = now - (i + 1) * 900
                b = now - i * 900
                vals = [r[key] for r in rows if a <= r["time"] < b and r.get(key) is not None]
                f.append(fmt(sum(vals) / len(vals) if vals else 0.0, d))
        f.append(f"!!H{VERSION[:6]}!!")
        return " ".join(f) + " "

    # ------------------------------------------------------------------
    def build_daily(self):
        """clientrawdaily.txt: last 31 days, monthly rain, and last 7 days in
        6-hour periods."""
        today = dt.date.today()
        days = [today - dt.timedelta(days=i) for i in range(31, 0, -1)]
        stats = [self.d.day_stats(d) for d in days]
        g = lambda s, key, default=0.0: s.get(key) if s.get(key) is not None else default
        f = ["12345"]
        f += [fmt(g(s, "temp_max"), 1) for s in stats]
        f += [fmt(g(s, "temp_min"), 1) for s in stats]
        f += [fmt(g(s, "rain_total"), 1) for s in stats]
        f += [fmt(g(s, "slp_avg", 1013.0), 1) for s in stats]
        f += [fmt(k(g(s, "wind_avg_avg")), 1) for s in stats]
        f += [fmt(g(s, "dir_avg"), 1) for s in stats]
        # monthly rain this year (Jan..Dec)
        for m in range(1, 13):
            a = midnight(dt.date(today.year, m, 1))
            b = midnight(dt.date(today.year + (m == 12), m % 12 + 1, 1))
            f.append(fmt(self.d.rain_between(a, b) if a <= time.time() else 0.0, 1))
        f += [fmt(g(s, "humidity_avg"), 1) for s in stats]
        now = dt.datetime.now()
        f += [str(now.hour), str(now.minute), str(now.day)]
        # last 7 days in 6-hour periods (28), oldest first
        end = midnight(today) + (now.hour // 6) * 6 * 3600
        rows = self.d.rows(end - 7 * DAY, end)
        periods = []
        for i in range(28):
            a = end - (28 - i) * 6 * 3600
            periods.append([r for r in rows if a <= r["time"] < a + 6 * 3600])

        def pavg(key, conv=lambda x: x, last=False):
            out = []
            for p in periods:
                vals = [r[key] for r in p if r.get(key) is not None]
                if not vals:
                    out.append(0.0)
                else:
                    out.append(conv(vals[-1] if last else sum(vals) / len(vals)))
            return out
        f += [fmt(x, 1) for x in pavg("temp", last=True)]
        f += [fmt(x, 1) for x in pavg("slp", last=True)]
        f += [fmt(x, 0) for x in pavg("humidity", last=True)]
        f += [fmt(x, 0) for x in pavg("wind_dir", last=True)]
        f += [fmt(x, 0) for x in pavg("wind_avg", k)]
        f += [fmt(x, 1) for x in pavg("solar", last=True)]
        f += [fmt(x, 1) for x in pavg("uv", last=True)]
        # year rain then monthly rain for last year
        f.append(fmt(self.d.rain_between(midnight(dt.date(today.year - 1, 1, 1)),
                                         midnight(dt.date(today.year, 1, 1))), 1))
        for m in range(1, 13):
            a = midnight(dt.date(today.year - 1, m, 1))
            b = midnight(dt.date(today.year - 1 + (m == 12), m % 12 + 1, 1))
            f.append(fmt(self.d.rain_between(a, b), 1))
        f.append(f"!!D{VERSION}!!")
        return " ".join(f) + " "
