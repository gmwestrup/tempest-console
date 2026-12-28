"""Renders Weather Display's testtags.txt template into testtags.php.

WD templates contain %tag% placeholders. Values are produced in the display
units, and each number is formatted like Weather Display formats that tag
(decimals, sign, padding are learned from a real WD testtags.php, kept in
wd_tag_samples.json). Tags for hardware a Tempest doesn't have (snow depth,
PurpleAir, METAR downloads, VP console...) behave the way WD outputs them.
"""
import calendar
import datetime as dt
import json
import logging
import math
import os
import re
import sys
import time

from .. import wx
from . import calc
from .data import DAY, midnight
from .reports import Units, dir3, dms

log = logging.getLogger("tempest.wd")
TAG = re.compile(r"%([A-Za-z0-9_\-\.<>]+)%")
HERE = os.path.dirname(__file__)
APP_START = time.time()
MONTHS3 = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
SIGNED = {"tempchangehour", "dewchangelasthour", "barochangelasthour", "tempchangelasthourfaren",
          "humchangelasthour"}
# tags WD leaves as literal text for this station: keep them literal
PASSTHROUGH = re.compile(r"^(downloadedmetar|purpleair|60min|24hour|avair|vpreception2|vpconsolebattery)")

try:
    import ephem
except ImportError:  # astronomy tags fall back to WD sample values
    ephem = None


def load_samples():
    with open(os.path.join(HERE, "wd_tag_samples.json"), encoding="utf-8") as f:
        return json.load(f)


SAMPLES = load_samples()


def like(tag, value):
    """Format value the way WD formats this tag."""
    if value is None:
        return "---"
    if isinstance(value, str):
        return value
    sample = SAMPLES.get(tag, "")
    core = sample.strip()
    lead = sample[:len(sample) - len(sample.lstrip())]
    trail = sample[len(sample.rstrip()):]
    m = re.match(r"^[+-]?\d+(\.(\d+))?$", core)
    dec = len(m.group(2)) if (m and m.group(2)) else 0
    if not m and isinstance(value, float):
        dec = 1
    s = f"{value:+.{dec}f}" if tag in SIGNED else f"{value:.{dec}f}"
    if s in ("-0", "-0.0", "-0.00", "-0.000"):
        s = s[1:]
    return lead + s + trail


def t12(ts, lower=False):
    if ts is None:
        return "12:00 am" if lower else "12:00 AM"
    d = dt.datetime.fromtimestamp(ts) if not isinstance(ts, dt.datetime) else ts
    s = d.strftime("%I:%M %p").lstrip("0")
    return s.lower() if lower else s


def t24(ts):
    if ts is None:
        return "00:00"
    d = dt.datetime.fromtimestamp(ts) if not isinstance(ts, dt.datetime) else ts
    return d.strftime("%H:%M")


def hm(minutes):
    return f"{int(minutes) // 60:02d}:{int(minutes) % 60:02d}"


class Ctx:
    """Lazily computed figures shared by many tags."""

    def __init__(self, tt):
        self.tt = tt
        self.d = tt.data
        self.engine = tt.engine
        self.u = Units(tt.engine.cfg)
        self.now = time.time()
        self.nowdt = dt.datetime.now()
        self.today = self.nowdt.date()
        self.m0 = midnight(self.today)
        self.rows = self.d.rows(self.m0 - 2 * 3600 - 60)
        self.day_rows = [r for r in self.rows if r["time"] >= self.m0] or self.rows[-1:]
        self.cur = self.rows[-1]
        self.st = self.d.day_stats(self.today, self.day_rows)
        self.yest = self.d.day_stats(self.today - dt.timedelta(days=1))
        self.rain = self.d.rain_totals()
        self._days = None

    # --------------------------------------------------------- history --
    @property
    def days(self):
        if self._days is None:
            self._days = [s for s in self.d.all_days() if s.get("n")]
            # make sure today's live stats are used
            self._days = [s for s in self._days if s["date"] != self.today] + [self.st]
        return self._days

    def month_days(self, y=None, m=None):
        y, m = y or self.today.year, m or self.today.month
        return [s for s in self.days if s["date"].year == y and s["date"].month == m]

    def year_days(self, y=None):
        y = y or self.today.year
        return [s for s in self.days if s["date"].year == y]

    def ago(self, minutes):
        target = self.cur["time"] - minutes * 60
        return min(self.rows, key=lambda r: abs(r["time"] - target))

    def avg_wind(self, minutes):
        rs = [r for r in self.rows if r["time"] > self.cur["time"] - minutes * 60] or [self.cur]
        return sum(r["wind_avg"] or 0 for r in rs) / len(rs)

    def rain_at(self, ts):
        return self.d.rain_between(midnight(dt.date.fromtimestamp(ts)), ts + 1)

    def strikes_since(self, seconds):
        s = self.engine.store.strikes_since(self.now - seconds)
        if s:
            return len(s)
        return sum(r.get("strike_count") or 0 for r in self.rows if r["time"] >= self.now - seconds)


def record(days, key, best, tkey=None):
    """(value, date) of the extreme of `key` across day summaries."""
    vals = [(s[key], s) for s in days if s.get(key) is not None]
    if not vals:
        return None, None
    v, s = (max if best == "max" else min)(vals, key=lambda x: x[0])
    return v, s["date"]


def monthly_totals(days):
    """{(year, month): {"rain":..,"temp":..}}"""
    out = {}
    for s in days:
        k = (s["date"].year, s["date"].month)
        o = out.setdefault(k, {"rain": 0.0, "temps": []})
        o["rain"] += s.get("rain_total") or 0
        if s.get("temp_avg") is not None:
            o["temps"].append(s["temp_avg"])
    for o in out.values():
        o["temp"] = sum(o["temps"]) / len(o["temps"]) if o["temps"] else None
    return out


def runs(days, wet):
    """Longest run of consecutive wet (or dry) days: (length, end date)."""
    best, cur, end = 0, 0, None
    prev = None
    for s in days:
        is_wet = (s.get("rain_total") or 0) >= 0.2
        if prev and (s["date"] - prev).days != 1:
            cur = 0
        cur = cur + 1 if is_wet == wet else 0
        if cur > best:
            best, end = cur, s["date"]
        prev = s["date"]
    return best, end


def ephem_obs(lat, lon, elev, when=None, horizon="-0:34"):
    o = ephem.Observer()
    o.lat, o.lon, o.elevation = str(lat), str(lon), elev
    o.date = ephem.Date(when or dt.datetime.now(dt.timezone.utc).replace(tzinfo=None))
    o.horizon = horizon
    o.pressure = 0
    return o


class TestTags:
    def __init__(self, publisher):
        self.pub = publisher
        self.data = publisher.data
        self.engine = publisher.engine
        self.missing = set()

    def template_path(self):
        """User's copy in wd_templates wins; otherwise the bundled copy of
        Saratoga template's testtags.txt."""
        name = self.pub.cfg.get("testtags_template") or "testtags.txt"
        own = os.path.join(self.pub.template_dir, name)
        return own if os.path.exists(own) else os.path.join(HERE, "templates", "testtags.txt")

    def available(self):
        return os.path.exists(self.template_path())

    def render(self):
        if not self.available() or not self.engine.store.latest_obs():
            return None
        with open(self.template_path(), "r", encoding="latin-1") as f:
            tpl = f.read()
        ctx = Ctx(self)
        getters = self.getters(ctx)
        cache = {}
        self.missing = set()

        def sub(m):
            tag = m.group(1)
            if tag in cache:
                return cache[tag]
            if PASSTHROUGH.match(tag):
                val = m.group(0)
            elif tag in getters:
                try:
                    v = getters[tag]()
                    val = like(tag, v)
                except Exception as e:  # never break the whole file for one tag
                    log.debug("tag %s failed: %s", tag, e)
                    val = SAMPLES.get(tag, "---")
            elif tag in SAMPLES:
                val = SAMPLES[tag]          # static (almanac, snow, WU, FWI...)
                self.missing.add(tag)
            else:
                val = m.group(0)
            cache[tag] = val
            return val

        return TAG.sub(sub, tpl)

    def static_tags(self):
        return sorted(self.missing)

    # ------------------------------------------------------------------
    def getters(self, c):
        u, cur, st, y, rain = c.u, c.cur, c.st, c.yest, c.rain
        T, W, R, P = u.T, u.W, u.R, u.P
        cfg = self.engine.cfg
        wdc = cfg.data.get("wd", {})
        lat, lon, elev = self.data.lat, self.data.lon, float(cfg["station"].get("elevation_m") or 0)
        g = {}
        sv = lambda key, s=None: (s or st).get(key)

        # ---- units & station
        g.update({
            "uomtemp": lambda: "F" if u.f else "C",
            "uombaro": lambda: "inHg" if u.inhg else "hPa",
            "uomwind": lambda: u.wl.replace("km/h", "kmh"),
            "uomrain": lambda: "in" if u.inch else "mm",
            "uomdistance": lambda: "mi" if u.mi else "km",
            "datefmt": lambda: "m/d/y",
            "stationname": lambda: wdc.get("noaa_name") or cfg["station"]["name"],
            "noaacityname": lambda: wdc.get("noaa_city") or "",
            "stationaltitude": lambda: f"{elev * 3.28084:.0f}" if u.f else f"{elev:.0f}",
            "stationlatitude": lambda: dms(lat, 3),
            "stationlongitude": lambda: dms(lon, 4),
            "wdversion": lambda: "10.37S", "wdbuild": lambda: "152",
        })
        # ---- time & date
        n = c.nowdt
        g.update({
            "time": lambda: t12(n), "date": lambda: n.strftime("%m/%d/%Y"),
            "time-minute": lambda: n.strftime("%M"), "time-hour": lambda: n.strftime("%H"),
            "date-day": lambda: n.strftime("%d"), "date-month": lambda: n.strftime("%m"),
            "date-year": lambda: n.strftime("%Y"), "monthname": lambda: n.strftime("%B"),
            "dayname": lambda: n.strftime("%A"),
            "timeofnextupdate": lambda: t12(n + dt.timedelta(minutes=int(wdc.get("standard_minutes") or 5)), lower=True),
            "Startimedate": lambda: dt.datetime.fromtimestamp(APP_START).strftime("%I:%M:%S %p %m/%d/%Y").lstrip("0"),
            "windowsuptime": lambda: _uptime(),
            "freememory": lambda: _freemem(),
            "timeofdaygreeting": lambda: ("Morning" if 5 <= n.hour < 12 else "Afternoon" if n.hour < 17
                                          else "Evening" if n.hour < 21 else "Night"),
        })
        # ---- current conditions
        dew = cur["dew"]
        g.update({
            "temp": lambda: T(cur["temp"]), "tempnodp": lambda: round(T(cur["temp"])),
            "hum": lambda: cur["humidity"], "dew": lambda: T(dew),
            "feelslike": lambda: round(T(wx.feels_like(cur["temp"], cur["humidity"], cur["wind_avg"]))),
            "heati": lambda: T(cur["hi"]), "heatinodp": lambda: round(T(cur["hi"])),
            "windch": lambda: T(cur["wc"]), "windchnodp": lambda: round(T(cur["wc"])),
            "humidexfaren": lambda: wx.c_to_f(cur["hx"]), "humidexcelsius": lambda: cur["hx"],
            "apparenttemp": lambda: T(cur["at"]), "apparenttempc": lambda: cur["at"],
            "apparenttempf": lambda: wx.c_to_f(cur["at"]),
            "apparentsolartemp": lambda: T(_at_solar(cur)), "apparentsolartempc": lambda: _at_solar(cur),
            "apparentsolartempf": lambda: wx.c_to_f(_at_solar(cur)),
            "wetbulb": lambda: T(calc.wet_bulb(cur["temp"], cur["humidity"])),
            "cloudheightfeet": lambda: calc.cloud_base_ft(cur["temp"], dew),
            "cloudheightmeters": lambda: calc.cloud_base_ft(cur["temp"], dew) * 0.3048,
            "abshum": lambda: _abshum(cur["temp"], cur["humidity"]),
            "airdensity": lambda: _airdensity(cur),
            "chandler": lambda: _chandler(cur["temp"], cur["humidity"]),
            "avgspd": lambda: W(cur["wind_avg"]), "gstspd": lambda: W(cur["wind_gust"]),
            "dirdeg": lambda: cur["wind_dir"] or 0, "dirlabel": lambda: calc.compass(cur["wind_dir"]),
            "avwindlastimediate10": lambda: W(c.avg_wind(10)),
            "avwindlastimediate15": lambda: W(c.avg_wind(15)),
            "avwindlastimediate30": lambda: W(c.avg_wind(30)),
            "avwindlastimediate60": lambda: W(c.avg_wind(60)),
            "avwindlastimediate120": lambda: W(c.avg_wind(120)),
            "avdir10minute": lambda: _avg_dir([r for r in c.rows if r["time"] > cur["time"] - 600]),
            "beaufortnum": lambda: wx.beaufort(cur["wind_avg"]),
            "currbftspeed": lambda: f"{wx.beaufort(cur['wind_gust'])} bft",
            "bftspeedtext": lambda: BFT[wx.beaufort(cur["wind_avg"])],
            "baro": lambda: P(cur["slp"]),
            "baroinusa2dp": lambda: f"{wx.conv_pressure(cur['slp'], 'inhg'):.2f} inches",
            "trend": lambda: P(cur["slp"]) - P(c.ago(60)["slp"]),
            "barochangelasthour": lambda: P(cur["slp"]) - P(c.ago(60)["slp"]),
            "pressuretrendname": lambda: _ptrend(cur["slp"] - c.ago(60)["slp"], 1),
            "pressuretrendname3hour": lambda: _ptrend3(self.data, cur),
            "tempchangehour": lambda: T(cur["temp"]) - T(c.ago(60)["temp"]),
            "tempchangelasthourfaren": lambda: wx.c_to_f(cur["temp"]) - wx.c_to_f(c.ago(60)["temp"]),
            "humchangelasthour": lambda: (cur["humidity"] or 0) - (c.ago(60)["humidity"] or 0),
            "dewchangelasthour": lambda: T(dew) - T(c.ago(60)["dew"]),
            "temp24hoursago": lambda: T((self.data.store.obs_near(cur["time"] - DAY, 1800) or cur)["temp"]),
            "VPsolar": lambda: cur["solar"] or 0, "VPuv": lambda: cur["uv"] or 0,
            "maxsolarfortime": lambda: calc.clear_sky_solar(lat, lon),
            "currentsolarpercent": lambda: _solar_pct(cur, lat, lon),
            "burntime": lambda: (200 / max(cur["uv"], 0.5) * 9) if cur["uv"] else 0,
            "dayornight": lambda: "Day" if calc.solar_elevation(lat, lon) > -0.833 else "Night",
        })
        # weather condition text / icon
        def cond():
            from .clientraw import conditions
            is_day = calc.solar_elevation(lat, lon) > -0.833
            return conditions(self.engine, cur, self.engine.store.rain_rate_mmhr(), is_day)
        def report():
            desc, _ = cond()
            a, b = desc.split("/")
            sky = a.replace("_", " ").lower()
            r = b.replace("_", " ").lower()
            return f"{sky} -  {r}" if r != "dry" else sky
        g.update({
            "iconnumber": lambda: cond()[1],
            "weathercond": lambda: "Raining" if self.engine.store.rain_rate_mmhr() > 0 else "Dry",
            "weatherreport": report,
            "Currentsolardescription": lambda: report() + " ",
        })
        # ---- today's extremes
        g.update({
            "maxtemp": lambda: T(st["temp_max"]), "maxtempt": lambda: t12(st["temp_max_t"]),
            "mintemp": lambda: T(st["temp_min"]), "mintempt": lambda: t12(st["temp_min_t"]),
            "maxheat": lambda: T(st["hi_max"]), "maxheatt": lambda: t12(st["hi_max_t"]),
            "minwindch": lambda: T(st["wc_min"]), "minwindcht": lambda: t12(st["wc_min_t"]),
            "todayhihumidex": lambda: T(st["hx_max"]), "todaylohumidex": lambda: T(st["hx_min"]),
            "maxdew": lambda: T(st["dew_max"]), "maxdewt": lambda: t12(st["dew_max_t"]),
            "mindew": lambda: T(st["dew_min"]), "mindewt": lambda: t12(st["dew_min_t"]),
            "highhum": lambda: st["humidity_max"], "highhumt": lambda: t12(st["humidity_max_t"]),
            "lowhum": lambda: st["humidity_min"], "lowhumt": lambda: t12(st["humidity_min_t"]),
            "highbaro": lambda: P(st["slp_max"]), "highbarot": lambda: t12(st["slp_max_t"]),
            "lowbaro": lambda: P(st["slp_min"]), "lowbarot": lambda: t12(st["slp_min_t"]),
            "maxgst": lambda: W(st["wind_gust_max"]), "maxgstt": lambda: t12(st["wind_gust_max_t"]),
            "maxgstdirectionletter": lambda: calc.compass(st.get("wind_gust_max_dir")),
            "maxavgspd": lambda: W(st["wind_avg_max"]), "maxavgspdt": lambda: t12(st["wind_avg_max_t"]),
            "maxavgdirectionletter": lambda: calc.compass(st.get("wind_avg_max_dir")),
            "maxgsthr": lambda: _gust_str(u, max(c.rows[-60:], key=lambda r: r["wind_gust"] or 0)),
            "maxgustlastimediatehourtime": lambda: t24(max(c.rows[-60:], key=lambda r: r["wind_gust"] or 0)["time"]),
            "highsolar": lambda: st.get("solar_max") or 0, "highsolartime": lambda: t12(st.get("solar_max_t")),
            "highuv": lambda: st.get("uv_max") or 0, "highuvtime": lambda: t12(st.get("uv_max_t")),
            "lowsolartime": lambda: t12(st.get("solar_min_t")), "lowuvtime": lambda: t12(st.get("uv_min_t")),
            "avtempsincemidnight": lambda: T(st["temp_avg"]),
            "avgspeedsincereset": lambda: W(st["wind_avg_avg"]),
            "windruntoday": lambda: u.run(st["wind_run_km"]),
            "hddday": lambda: _dd(u, st)[0], "cddday": lambda: _dd(u, st)[1],
            "sunshinehourstodateday": lambda: hm(st.get("sun_minutes") or 0),
            "currentwdet": lambda: R(_et(st, lat)), "VPet": lambda: R(_et(st, lat)),
        })
        # ---- yesterday
        g.update({
            "maxtempyest": lambda: T(y.get("temp_max")), "maxtempyestt": lambda: t12(y.get("temp_max_t")),
            "mintempyest": lambda: T(y.get("temp_min")), "mintempyestt": lambda: t12(y.get("temp_min_t")),
            "maxheatyest": lambda: T(y.get("hi_max")), "maxheatyestt": lambda: t12(y.get("hi_max_t")),
            "minchillyest": lambda: T(y.get("wc_min")), "minchillyestt": lambda: t12(y.get("wc_min_t")),
            "maxchillyest": lambda: T(y.get("wc_max")),
            "maxdewyest": lambda: T(y.get("dew_max")), "maxdewyestt": lambda: t12(y.get("dew_max_t")),
            "mindewyest": lambda: T(y.get("dew_min")), "mindewyestt": lambda: t12(y.get("dew_min_t")),
            "maxhumyest": lambda: y.get("humidity_max"), "maxhumyestt": lambda: t12(y.get("humidity_max_t")),
            "minhumyest": lambda: y.get("humidity_min"), "minhumyestt": lambda: t12(y.get("humidity_min_t")),
            "maxbaroyest": lambda: P(y.get("slp_max")), "maxbaroyestt": lambda: t12(y.get("slp_max_t")),
            "minbaroyest": lambda: P(y.get("slp_min")), "minbaroyestt": lambda: t12(y.get("slp_min_t")),
            "maxgustyest": lambda: _gust_str(u, {"wind_gust": y.get("wind_gust_max"), "wind_dir": y.get("wind_gust_max_dir")}, pad=True),
            "maxgustyestt": lambda: t12(y.get("wind_gust_max_t")),
            "maxaverageyest": lambda: W(y.get("wind_avg_max")), "maxaverageyestt": lambda: t12(y.get("wind_avg_max_t")),
            "highsolaryest": lambda: y.get("solar_max") or 0, "highsolaryesttime": lambda: t12(y.get("solar_max_t")),
            "highuvyest": lambda: y.get("uv_max") or 0, "highuvyesttime": lambda: t12(y.get("uv_max_t")),
            "yesterdayavtemp": lambda: T(y.get("temp_avg")),
            "windrunyesterday": lambda: u.run(y.get("wind_run_km") or 0),
            "sunshineyesterday": lambda: hm(y.get("sun_minutes") or 0),
            "yesterdaywdet": lambda: R(_et(y, lat)), "yesterdaydaviset": lambda: R(_et(y, lat)),
        })
        # ---- n minutes ago
        for m in (0, 5, 10, 15, 20, 30, 45, 60, 75, 90, 105, 120):
            g[f"temp{m}minuteago"] = (lambda m=m: T(c.ago(m)["temp"]))
            g[f"wind{m}minuteago"] = (lambda m=m: W(c.ago(m)["wind_avg"]))
            g[f"gust{m}minuteago"] = (lambda m=m: W(c.ago(m)["wind_gust"]))
            g[f"dir{m}minuteago"] = (lambda m=m: dir3(c.ago(m)["wind_dir"]))
            g[f"hum{m}minuteago"] = (lambda m=m: c.ago(m)["humidity"])
            g[f"dew{m}minuteago"] = (lambda m=m: T(c.ago(m)["dew"]))
            g[f"baro{m}minuteago"] = (lambda m=m: P(c.ago(m)["slp"]))
            g[f"rain{m}minuteago"] = (lambda m=m: R(c.rain_at(c.ago(m)["time"])))
            g[f"VPsolar{m}minuteago"] = (lambda m=m: c.ago(m)["solar"] or 0)
            g[f"VPuv{m}minuteago"] = (lambda m=m: c.ago(m)["uv"] or 0)
        # ---- rain
        def last_rain():
            r = self.data.store._q("SELECT MAX(time) t FROM obs WHERE rain_1min > 0")
            return r[0]["t"] if r and r[0]["t"] else None
        def dry_days():
            lr = last_rain()
            return (c.today - dt.date.fromtimestamp(lr)).days if lr else len(c.days)
        def wet_run():
            n_ = 0
            for s in reversed(c.days):
                if (s.get("rain_total") or 0) >= 0.2:
                    n_ += 1
                else:
                    break
            return n_
        wk0 = midnight(c.today - dt.timedelta(days=(c.today.weekday() + 1) % 7))
        g.update({
            "dayrn": lambda: R(rain["today"]), "monthrn": lambda: R(rain["month"]),
            "yearrn": lambda: R(rain["year"]), "yesterdayrain": lambda: R(rain["yesterday"]),
            "hourrn": lambda: R(self.data.rain_between(c.now - 3600)),
            "currentrainratehr": lambda: R(self.engine.store.rain_rate_mmhr()),
            "maxrainrate": lambda: R(st.get("rain_rate_max_hr") or 0),
            "maxrainratehr": lambda: R(st.get("rain_rate_max_hr") or 0),
            "maxrainratetime": lambda: t12(st.get("rain_max_t")) if st.get("rain_max") else "00:00 AM",
            "dayswithnorain": dry_days, "dayswithrain": wet_run,
            "dayswithrainyear": lambda: sum(1 for s in c.year_days() if (s.get("rain_total") or 0) >= 0.2),
            "dateoflastrainalways": lambda: (lambda t: f"{dt.date.fromtimestamp(t).month}/{dt.date.fromtimestamp(t).day}/{dt.date.fromtimestamp(t).year}" if t else "---")(last_rain()),
            "timeoflastrainalways": lambda: " " + t12(last_rain()),
            "raincurrentweek": lambda: R(self.data.rain_between(wk0)),
            "raintodatemonthago": lambda: R(_rain_to_date_ago(self.data, c.today, months=1)),
            "raintodateyearago": lambda: R(_rain_to_date_ago(self.data, c.today, years=1)),
            "vpstormrain": lambda: 0.0, "vpstormrainstart": lambda: "0/0/0",
            "raindifffromavyear": lambda: R(rain["year"]),
        })
        # ---- lightning
        def last_strike():
            s = self.data.store.last_strike()
            return dt.datetime.fromtimestamp(s["time"]).strftime("%H:%M:%S %Y/%m/%d") if s else "---"
        g.update({
            "lighteningcountlastminute": lambda: c.strikes_since(60),
            "lighteningcountlast5minutes": lambda: c.strikes_since(300),
            "lighteningcountlast30minutes": lambda: c.strikes_since(1800),
            "lighteningcountlasthour": lambda: c.strikes_since(3600),
            "lighteningcountlast12hour": lambda: c.strikes_since(12 * 3600),
            "lighteningcountlasttime": last_strike,
            "lighteningcountmonth": lambda: sum(s.get("strikes") or 0 for s in c.month_days()),
            "lighteningcountyear": lambda: sum(s.get("strikes") or 0 for s in c.year_days()),
            "nexstormbearing": lambda: 0, "nexstormdistance": lambda: 0,
        })
        # ---- week / month / year to date
        def week():
            return [s for s in c.days if s["date"] > c.today - dt.timedelta(days=7)]
        def avg_of(days, key):
            v = [s[key] for s in days if s.get(key) is not None]
            return sum(v) / len(v) if v else None
        g.update({
            "avtempweek": lambda: T(avg_of(week(), "temp_avg")),
            "minchillweek": lambda: T(min(s["wc_min"] for s in week() if s.get("wc_min") is not None)),
            "maxheatweek": lambda: T(max(s["hi_max"] for s in week() if s.get("hi_max") is not None)),
            "etcurrentweek": lambda: R(sum(_et(s, lat) for s in week())),
            "monthtodateavtemp": lambda: T(avg_of(c.month_days(), "temp_avg")),
            "monthtodatemaxgust": lambda: W(max(s["wind_gust_max"] or 0 for s in c.month_days())),
            "monthtodateavspeed": lambda: W(avg_of(c.month_days(), "wind_avg_avg")),
            "monthtodateavgust": lambda: W(avg_of(c.month_days(), "wind_gust_avg")),
            "monthtodatemaxbaro": lambda: P(max(s["slp_max"] for s in c.month_days() if s.get("slp_max"))),
            "monthtodateminbaro": lambda: P(min(s["slp_min"] for s in c.month_days() if s.get("slp_min"))),
            "yeartodateavtemp": lambda: T(avg_of(c.year_days(), "temp_avg")),
            "yeartodateavwind": lambda: W(avg_of(c.year_days(), "wind_avg_avg")),
            "yeartodategstwind": lambda: W(avg_of(c.year_days(), "wind_gust_avg")),
            "windruntodatethismonth": lambda: f"{u.run(sum(s['wind_run_km'] for s in c.month_days())):.2f} {u.runl}",
            "windruntodatethisyear": lambda: f"{u.run(sum(s['wind_run_km'] for s in c.year_days())):.2f} {u.runl}",
            "hddmonth": lambda: sum(_dd(u, s)[0] for s in c.month_days()),
            "cddmonth": lambda: sum(_dd(u, s)[1] for s in c.month_days()),
            "hddyear": lambda: sum(_dd(u, s)[0] for s in c.year_days()),
            "cddyear": lambda: sum(_dd(u, s)[1] for s in c.year_days()),
            "gddmonth": lambda: sum(_gdd(u, s) for s in c.month_days()),
            "gddyear": lambda: sum(_gdd(u, s) for s in c.year_days()),
            "sunshinehourstodatemonth": lambda: hm(sum(s.get("sun_minutes") or 0 for s in c.month_days())),
            "sunshinehourstodateyear": lambda: hm(sum(s.get("sun_minutes") or 0 for s in c.year_days())),
            "VPetmonth": lambda: R(sum(_et(s, lat) for s in c.month_days())),
            "daysTmax>30C": lambda: sum(1 for s in c.month_days() if (s.get("temp_max") or -99) > 30),
            "daysTmax>25C": lambda: sum(1 for s in c.month_days() if (s.get("temp_max") or -99) > 25),
            "daysTmin<0C": lambda: sum(1 for s in c.month_days() if (s.get("temp_min") or 99) < 0),
            "daysTmin<-15C": lambda: sum(1 for s in c.month_days() if (s.get("temp_min") or 99) < -15),
        })
        # this calendar date in earlier years
        def same_day(key, best):
            prev = [s for s in c.days if s["date"].month == c.today.month and s["date"].day == c.today.day
                    and s["date"].year < c.today.year and s.get(key) is not None]
            if not prev:
                return None, None
            s = (max if best == "max" else min)(prev, key=lambda s: s[key])
            return s[key], s["date"].year
        g.update({
            "maxtempfortodayfromyourdata": lambda: T(same_day("temp_max", "max")[0]),
            "yearmaxtempfortodayfromyourdata": lambda: same_day("temp_max", "max")[1],
            "mintempfortodayfromyourdata": lambda: T(same_day("temp_min", "min")[0]),
            "yearmintempfortodayfromyourdata": lambda: same_day("temp_min", "min")[1],
        })
        # ---- records: m = this month, y = this year, '' = all time
        RECS = [  # (wd name, stat key, best, conv)
            ("hightemp", "temp_max", "max", T), ("lowtemp", "temp_min", "min", T),
            ("highheatindex", "hi_max", "max", T), ("lowchill", "wc_min", "min", T),
            ("highgust", "wind_gust_max", "max", W), ("highavwind", "wind_avg_max", "max", W),
            ("highwindrun", "wind_run_km", "max", u.run), ("dailyrain", "rain_total", "max", R),
            ("rainrate", "rain_rate_max_hr", "max", R),
            ("highdew", "dew_max", "max", T), ("lowdew", "dew_min", "min", T),
            ("highhum", "humidity_max", "max", float), ("lowhum", "humidity_min", "min", float),
            ("highbaro", "slp_max", "max", P), ("lowbaro", "slp_min", "min", P),
            ("highsolar", "solar_max", "max", float), ("highuv", "uv_max", "max", float),
        ]
        scopes = {"m": c.month_days, "y": c.year_days, "": lambda: c.days}
        for pre, fn in scopes.items():
            for name, key, best, conv in RECS:
                rec = (lambda fn=fn, key=key, best=best: record(fn(), key, best))
                base = f"{pre}record{name}"
                g[base] = (lambda rec=rec, conv=conv: conv(rec()[0]) if rec()[0] is not None else None)
                # WD's date part names vary: ...month/day/year, rain/windrun use mth/yr
                mth = "mth" if name in ("highwindrun",) else "month"
                yr = "yr" if name in ("highwindrun",) else "year"
                g[f"{base}{mth}"] = (lambda rec=rec: rec()[1].month if rec()[1] else 0)
                g[f"{base}day"] = (lambda rec=rec: rec()[1].day if rec()[1] else 0)
                g[f"{base}{yr}"] = (lambda rec=rec: rec()[1].year if rec()[1] else 0)
            g[f"{pre}recordwindgust"] = g[f"{pre}recordhighgust"]
            g[f"{pre}recordwindspeed"] = g[f"{pre}recordhighavwind"]
            # wettest month
            def wet_month(fn=fn):
                mt = monthly_totals(fn())
                if not mt:
                    return None, None
                k = max(mt, key=lambda k: mt[k]["rain"])
                return mt[k]["rain"], k
            g[f"{pre}recordhighrainmth"] = (lambda wm=wet_month: R(wm()[0] or 0))
            g[f"{pre}recordhighrainmthmth"] = (lambda wm=wet_month: wm()[1][1] if wm()[1] else 0)
            g[f"{pre}recordhighrainmthyr"] = (lambda wm=wet_month: wm()[1][0] if wm()[1] else 0)
            for wd_name, wet in (("dayswithrain", True), ("daysnorain", False)):
                rr = (lambda fn=fn, wet=wet: runs(fn(), wet))
                g[f"{pre}record{wd_name}"] = (lambda rr=rr: rr()[0])
                g[f"{pre}record{wd_name}month"] = (lambda rr=rr: rr()[1].month if rr()[1] else 0)
                g[f"{pre}record{wd_name}day"] = (lambda rr=rr: rr()[1].day if rr()[1] else 0)
                g[f"{pre}record{wd_name}year"] = (lambda rr=rr: rr()[1].year if rr()[1] else 0)
            for wd_name, key, best in (("warmestday", "day_mean", "max"), ("coldestday", "day_mean", "min"),
                                       ("warmestnight", "night_mean", "max"), ("coldestnight", "night_mean", "min")):
                rec = (lambda fn=fn, key=key, best=best: record(fn(), key, best))
                sp = " " if (pre == "" and wd_name == "warmestday") else ""   # WD quirk
                g[f"{pre}{wd_name}onrecord"] = (lambda rec=rec, sp=sp: f"{T(rec()[0]):.1f}{sp}{'F' if u.f else 'C'}  on: {rec()[1].strftime('%b %d %Y')}" if rec()[1] else "---")
        # all-time record per calendar month, long-term and this-year monthly averages
        for i, mn in enumerate(MONTHS3, start=1):
            mdays = (lambda i=i: [s for s in c.days if s["date"].month == i])
            g[f"recordhightemp{mn}"] = (lambda md=mdays: T(record(md(), "temp_max", "max")[0]))
            g[f"recordlowtemp{mn}"] = (lambda md=mdays: T(record(md(), "temp_min", "min")[0]))
            def lt(i=i, what="temp"):
                mt = monthly_totals(c.days)
                vals = [v[what] for (yy, mm), v in mt.items() if mm == i and v.get(what) is not None
                        and (yy, mm) != (c.today.year, c.today.month)]
                if not vals:  # only current month so far
                    vals = [v[what] for (yy, mm), v in mt.items() if mm == i and v.get(what) is not None]
                return sum(vals) / len(vals) if vals else None
            def now_(i=i, what="temp"):
                # latest occurrence of this month: this year, or last year if not reached yet
                mt = monthly_totals(c.days)
                yy = c.today.year if i <= c.today.month else c.today.year - 1
                v = mt.get((yy, i))
                return v.get(what) if v else None
            g[f"avtemp{mn}"] = (lambda lt=lt: T(lt()))
            g[f"avtemp{mn}now"] = (lambda now_=now_: T(now_()))
            g[f"avrain{mn}"] = (lambda lt=lt: R(lt(what="rain") or 0))
            g[f"nowrain{mn}"] = (lambda now_=now_: R(now_(what="rain") or 0))
        g["NOAAEvent"] = lambda: self.engine.nws.headline_tag()
        # ---- astronomy
        g.update(self.astro_getters(lat, lon, elev))
        return g

    # ------------------------------------------------------------------
    def astro_getters(self, lat, lon, elev):
        g = {}
        if not (lat or lon):
            return g
        now = dt.datetime.now()
        sr, ss = calc.sun_times(lat, lon)
        g["sunrise"] = lambda: t12(sr, lower=True) if sr else "---"
        g["sunset"] = lambda: t12(ss, lower=True) if ss else "---"
        g["hoursofpossibledaylight"] = lambda: hm((ss - sr).total_seconds() / 60) if sr and ss else "---"
        def chg():
            r2, s2 = calc.sun_times(lat, lon, now.date() - dt.timedelta(days=1))
            diff = ((ss - sr) - (s2 - r2)).total_seconds()
            sign = "-" if diff < 0 else "+"
            diff = abs(int(diff))
            return f"{sign}{diff // 3600:02d}:{diff % 3600 // 60:02d}:{diff % 60:02d}"
        g["changeinday"] = chg
        if ephem is None:   # approximate moon phase without the ephem package
            age, illum, name = calc.moon_phase()
            g["moonphase"] = lambda: f"{illum:.0f}%"
            g["moonphasename"] = lambda: name + ("" if name.endswith("Moon") else " Moon")
            g["moonage"] = lambda: f"Moon age: {int(age)} days,{int(age % 1 * 24)} hours,{int(age * 1440 % 60)} minutes,{illum:.0f}%"
            return g
        utcnow = dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)
        loc = lambda e: ephem.localtime(e)
        def obs(h="-0:34"):
            return ephem_obs(lat, lon, elev, utcnow, h)
        sun, moon = ephem.Sun(), ephem.Moon()
        def day_event(fn, body, h="-0:34", center=False):
            o = obs(h)
            o.date = ephem.Date(dt.datetime.combine(now.date(), dt.time()) - (dt.datetime.now() - dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)))
            try:
                return loc(getattr(o, fn)(body, use_center=center))
            except (ephem.AlwaysUpError, ephem.NeverUpError):
                return None
        g["morningciviltwilight"] = lambda: t12(day_event("next_rising", sun, "-6", True), True)
        g["eveningciviltwilight"] = lambda: t12(day_event("next_setting", sun, "-6", True), True)
        g["morningastrotwilight"] = lambda: t12(day_event("next_rising", sun, "-18", True), True)
        g["eveningastrotwilight"] = lambda: t12(day_event("next_setting", sun, "-18", True), True)
        def transit(body):
            o = obs()
            o.date = ephem.Date(dt.datetime.combine(now.date(), dt.time()) - (dt.datetime.now() - dt.datetime.now(dt.timezone.utc).replace(tzinfo=None)))
            return loc(o.next_transit(body))
        g["suntransittime"] = lambda: transit(sun).strftime("%H:%M")
        g["solarnoon"] = g["suntransittime"]
        g["suntransit"] = lambda: transit(sun).strftime("%H:%M %m %d %Y")
        g["moontransittime"] = lambda: transit(moon).strftime("%H:%M")
        g["moontransit"] = lambda: transit(moon).strftime("%H:%M %m %d %Y")
        def mrise():
            return loc(obs().previous_rising(moon))
        def mset():
            o = obs()
            up = o.previous_rising(moon) > o.previous_setting(moon)
            return loc(o.next_setting(moon)) if up else loc(o.previous_setting(moon))
        g["moonrise"] = lambda: t12(mrise(), True)
        g["moonrisedate"] = lambda: mrise().strftime("%m/%d/%y")
        g["moonset"] = lambda: t12(mset(), True)
        g["moonsetdate"] = lambda: mset().strftime("%m/%d/%y")
        def phase():
            m = ephem.Moon(utcnow)
            return m.phase
        def age():
            prev = ephem.previous_new_moon(utcnow)
            return (ephem.Date(utcnow) - prev)
        def phase_name():
            a = age()
            if a < 1.0: return "New Moon"
            if a < 6.4: return "Waxing Crescent Moon"
            if a < 8.4: return "First Quarter Moon"
            if a < 13.8: return "Waxing Gibbous Moon"
            if a < 15.8: return "Full Moon"
            if a < 21.1: return "Waning Gibbous Moon"
            if a < 23.1: return "Last Quarter Moon"
            if a < 28.5: return "Waning Crescent Moon"
            return "New Moon"
        g["moonphase"] = lambda: f"{phase():.0f}%"
        g["moonphasename"] = phase_name
        g["moonage"] = lambda: (lambda a: f"Moon age: {int(a)} days,{int(a % 1 * 24)} hours,{int(a * 1440 % 60)} minutes,{phase():.0f}%")(age())
        utc = lambda e: ephem.Date(e).datetime()
        fmt_utc = lambda d: f"{d.strftime('%H:%M')} UTC {d.strftime('%B')} {d.day} {d.year}"
        g["newmoon"] = lambda: fmt_utc(utc(ephem.previous_new_moon(utcnow)))
        g["nextnewmoon"] = lambda: fmt_utc(utc(ephem.next_new_moon(utcnow)))
        g["firstquarter"] = lambda: fmt_utc(utc(ephem.next_first_quarter_moon(ephem.previous_new_moon(utcnow))))
        g["lastquarter"] = lambda: fmt_utc(utc(ephem.next_last_quarter_moon(ephem.previous_full_moon(utcnow))))
        g["fullmoon"] = lambda: fmt_utc(utc(ephem.next_full_moon(ephem.previous_new_moon(utcnow))))
        g["fullmoondate"] = lambda: (lambda d: f"{d.strftime('%B')} {d.day} {d.year}")(utc(ephem.next_full_moon(ephem.previous_new_moon(utcnow))))
        y0 = str(now.year)
        g["marchequinox"] = lambda: fmt_utc(utc(ephem.next_vernal_equinox(y0)))
        g["junesolstice"] = lambda: fmt_utc(utc(ephem.next_summer_solstice(y0)))
        g["sepequinox"] = lambda: fmt_utc(utc(ephem.next_autumnal_equinox(y0)))
        g["decsolstice"] = lambda: fmt_utc(utc(ephem.next_winter_solstice(y0)))
        g["easterdate"] = lambda: (lambda d: f"{d.day} {d.strftime('%B')} {d.year}")(_easter(now.year))
        return g


# ---------------------------------------------------------------- helpers --
BFT = ["Calm", "Light Air", "Light Breeze", "Gentle Breeze", "Moderate Breeze", "Fresh Breeze",
       "Strong Breeze", "Near Gale", "Gale", "Strong Gale", "Storm", "Violent Storm", "Hurricane"]


def _gust_str(u, r, pad=False):
    d = calc.compass(r.get("wind_dir"))
    return f"{u.W(r.get('wind_gust')):.1f} {u.wl} " + d.rjust(3)


def _avg_dir(rows):
    x = sum((r["wind_avg"] or 0) * math.sin(math.radians(r["wind_dir"] or 0)) for r in rows)
    y = sum((r["wind_avg"] or 0) * math.cos(math.radians(r["wind_dir"] or 0)) for r in rows)
    return round((math.degrees(math.atan2(x, y)) + 360) % 360) if (x or y) else 0


def _ptrend(change_hpa, hours):
    c = change_hpa / hours
    if c > 0.5: return "Rising"
    if c < -0.5: return "Falling"
    if c > 0.1: return "Rising slowly"
    if c < -0.1: return "Falling slowly"
    return "Steady"


def _ptrend3(data, cur):
    past = data.store.obs_near(cur["time"] - 3 * 3600)
    if not past:
        return "Steady"
    ch = cur["slp"] - wx.sea_level_pressure(past["pressure"], data.elev, past["temp"])
    if ch >= 6: return "Rising very rapidly"
    if ch >= 3.6: return "Rising quickly"
    if ch >= 1.6: return "Rising"
    if ch >= 0.1: return "Rising slowly"
    if ch <= -6: return "Falling very rapidly"
    if ch <= -3.6: return "Falling rapidly"
    if ch <= -1.6: return "Falling"
    if ch <= -0.1: return "Falling slowly"
    return "Steady"


def _at_solar(r):
    t, rh, ws, q = r["temp"], r["humidity"], r["wind_avg"] or 0, r["solar"] or 0
    if t is None or rh is None:
        return None
    e = rh / 100.0 * 6.105 * math.exp(17.27 * t / (237.7 + t))
    return t + 0.348 * e - 0.70 * ws + 0.70 * q / (ws + 10) - 4.25


def _abshum(t, rh):
    if t is None or rh is None:
        return None
    return 6.112 * math.exp(17.67 * t / (t + 243.5)) * rh * 2.1674 / (273.15 + t)


def _airdensity(r):
    t, p, rh = r["temp"], r["pressure"], r["humidity"]
    if None in (t, p, rh):
        return None
    pv = rh / 100 * 6.1078 * 10 ** (7.5 * t / (t + 237.3)) * 100
    pd = p * 100 - pv
    return pd / (287.058 * (t + 273.15)) + pv / (461.495 * (t + 273.15))


def _chandler(t, rh):
    if t is None or rh is None:
        return None
    return (((110 - 1.373 * rh) - 0.54 * (10.20 - t)) * (124 * 10 ** (-0.0142 * rh))) / 60


def _solar_pct(r, lat, lon):
    cs = calc.clear_sky_solar(lat, lon)
    return (r["solar"] or 0) / cs * 100 if cs > 20 else 0


def _dd(u, s):
    if s.get("temp_avg") is None:
        return 0.0, 0.0
    m = u.T(s["temp_avg"])
    base = 65.0 if u.f else 18.3
    return max(0.0, base - m), max(0.0, m - base)


def _gdd(u, s):
    if s.get("temp_max") is None:
        return 0.0
    base = 50.0 if u.f else 10.0
    return max(0.0, (u.T(s["temp_max"]) + u.T(s["temp_min"])) / 2 - base)


def _et(s, lat):
    """Hargreaves reference evapotranspiration for one day, mm."""
    if s.get("temp_max") is None or s.get("date") is None:
        return 0.0
    j = s["date"].timetuple().tm_yday
    phi = math.radians(lat)
    dr = 1 + 0.033 * math.cos(2 * math.pi * j / 365)
    dec = 0.409 * math.sin(2 * math.pi * j / 365 - 1.39)
    ws = math.acos(max(-1, min(1, -math.tan(phi) * math.tan(dec))))
    ra = 24 * 60 / math.pi * 0.0820 * dr * (ws * math.sin(phi) * math.sin(dec) +
                                             math.cos(phi) * math.cos(dec) * math.sin(ws))
    tmean = s.get("temp_avg") or (s["temp_max"] + s["temp_min"]) / 2
    frac = 1.0
    if s["date"] == dt.date.today():
        frac = (time.time() - midnight(s["date"])) / DAY
    return max(0.0, 0.0023 * (tmean + 17.8) * math.sqrt(max(0, s["temp_max"] - s["temp_min"])) * ra * 0.408 * frac)


def _rain_to_date_ago(data, today, months=0, years=0):
    y, m = today.year - years, today.month - months
    if m < 1:
        y, m = y - 1, m + 12
    day = min(today.day, calendar.monthrange(y, m)[1])
    start = dt.date(y, m, 1) if months else dt.date(y, 1, 1)
    return data.rain_between(midnight(start), midnight(dt.date(y, m, day)) + DAY)


def _easter(y):
    a = y % 19; b = y // 100; c = y % 100; d = b // 4; e = b % 4
    f = (b + 8) // 25; g = (b - f + 1) // 3; h = (19 * a + b - d - g + 15) % 30
    i = c // 4; k = c % 4; l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    return dt.date(y, (h + l - 7 * m + 114) // 31, ((h + l - 7 * m + 114) % 31) + 1)


def _uptime():
    try:
        if sys.platform.startswith("win"):
            import ctypes
            ms = ctypes.windll.kernel32.GetTickCount64()
            s = ms // 1000
        else:
            s = int(float(open("/proc/uptime").read().split()[0]))
    except Exception:
        s = int(time.time() - APP_START)
    return f"{s // 86400} Days {s % 86400 // 3600} Hours {s % 3600 // 60} Minutes {s % 60} Seconds"


def _freemem():
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("tot", ctypes.c_ulonglong),
                            ("avail", ctypes.c_ulonglong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                            ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("ae", ctypes.c_ulonglong)]
            m = MS()
            m.l = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return f"{m.avail / 1024 ** 3:.2f}GB"
        for line in open("/proc/meminfo"):
            if line.startswith("MemAvailable"):
                return f"{int(line.split()[1]) / 1024 ** 2:.2f}GB"
    except Exception:
        pass
    return "---"
