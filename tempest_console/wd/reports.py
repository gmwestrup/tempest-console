"""Weather Display style monthly reports:
  - dailynoaareportMMYYYY.htm / dailynoaareport.htm / noaahtm1.txt  (NOAA monthly summary)
  - <Month><YYYY>.htm  (daily averages & extremes, read by wxhistory.php)
"""
import calendar
import datetime as dt

from .. import wx
from . import calc

DEG = "°"
MON3 = ["JAN.", "FEB.", "MAR.", "APR.", "MAY", "JUNE", "JULY", "AUG.", "SEP.", "OCT.", "NOV.", "DEC."]


def dms(v, width_deg):
    v = abs(v or 0)
    d = int(v)
    m = int((v - d) * 60)
    s = int(round(((v - d) * 60 - m) * 60))
    if s == 60:
        m, s = m + 1, 0
    return f"{d:0{width_deg}d}:{m:02d}:{s:02d}"


def dir3(deg):
    c = calc.compass(deg)
    return {1: f" {c} ", 2: f" {c}", 3: c}[len(c)]


class Units:
    def __init__(self, cfg):
        u = cfg["units"]
        self.f = u["temp"] == "f"
        self.inch = u["rain"] == "in"
        self.mph = u["wind"]
        self.inhg = u["pressure"] == "inhg"
        self.mi = u["distance"] == "mi"

    def T(self, c):
        return None if c is None else wx.conv_temp(c, "f" if self.f else "c")

    def R(self, mm):
        return wx.conv_rain(mm or 0, "in" if self.inch else "mm")

    def W(self, ms):
        return wx.conv_wind(ms or 0, self.mph)

    def P(self, hpa):
        return wx.conv_pressure(hpa, "inhg" if self.inhg else "mb")

    def run(self, km):
        return km * 0.621371 if self.mi else km

    @property
    def tl(self): return f"{DEG}F" if self.f else f"{DEG}C"
    @property
    def rl(self): return "in." if self.inch else "mm"
    @property
    def wl(self): return wx.UNIT_LABELS["wind"][self.mph]
    @property
    def pl(self): return "in." if self.inhg else "hPa"
    @property
    def runl(self): return "miles" if self.mi else "km"


def month_days(data, year, month):
    today = dt.date.today()
    last = calendar.monthrange(year, month)[1]
    out = []
    for day in range(1, last + 1):
        d = dt.date(year, month, day)
        if d > today:
            break
        st = data.day_stats(d)
        if st.get("n"):
            out.append(st)
    return out


def _header(cfg, data, u, year, month):
    wd = cfg.data.get("wd", {})
    name = wd.get("noaa_name") or cfg["station"]["name"]
    city = wd.get("noaa_city", "")
    state = wd.get("noaa_state", "")
    elev = cfg["station"].get("elevation_m") or 0
    elev_s = f"{elev * 3.28084:.0f}" if u.f else f"{elev:.0f}"
    return [
        "",
        f"                            MONTHLY CLIMATOLOGICAL SUMMARY for {MON3[month - 1]} {year}",
        "",
        f"NAME: {name}   CITY: {city} STATE: {state}",
        f"ELEV: {elev_s} LAT: {dms(data.lat, 3)} LONG: {dms(data.lon, 4)}",
        "",
        f"                            TEMPERATURE ( {u.tl}), RAIN ({u.rl}), WIND SPEED ({u.wl})",
        "",
        "                                               HEAT     COOL           AVG",
        "      MEAN                                     DEG      DEG            WIND                       DOM",
        "DAY   TEMP    HIGH   TIME     LOW    TIME      DAYS     DAYS    RAIN   SPEED    HIGH    TIME      DIR",
        "-" * 104,
    ]


def noaa_month_text(cfg, data, year, month):
    u = Units(cfg)
    days = month_days(data, year, month)
    lines = _header(cfg, data, u, year, month)
    base = 65.0 if u.f else 18.3
    tot_hdd = tot_cdd = tot_rain = 0.0
    for s in days:
        mean = u.T(s["temp_avg"])
        hdd = max(0.0, base - mean)
        cdd = max(0.0, mean - base)
        tot_hdd += hdd
        tot_cdd += cdd
        rain = u.R(s["rain_total"])
        tot_rain += rain
        lines.append(
            f"{s['date'].day:02d}    {mean:4.1f}   {u.T(s['temp_max']):05.1f}   {calc.hhmm(s['temp_max_t'])}"
            f"    {u.T(s['temp_min']):4.1f}   {calc.hhmm(s['temp_min_t'])}     {hdd:04.1f}     {cdd:04.1f}"
            f"   {rain:05.2f}   {u.W(s['wind_avg_avg']):04.1f}     {u.W(s['wind_gust_max']):04.1f}"
            f"    {calc.hhmm(s['wind_gust_max_t'])}     {dir3(s['dir_avg'])}")
    lines.append("-" * 104)
    if days:
        hi = max(days, key=lambda s: s["temp_max"])
        lo = min(days, key=lambda s: s["temp_min"])
        gu = max(days, key=lambda s: s["wind_gust_max"] or 0)
        mean = sum(u.T(s["temp_avg"]) for s in days) / len(days)
        mean_hl = sum((u.T(s["temp_max"]) + u.T(s["temp_min"])) / 2 for s in days) / len(days)
        wavg = sum(u.W(s["wind_avg_avg"]) for s in days) / len(days)
        import math
        x = sum(math.sin(math.radians(s["dir_avg"])) for s in days)
        y = sum(math.cos(math.radians(s["dir_avg"])) for s in days)
        mdir = (math.degrees(math.atan2(x, y)) + 360) % 360
        lines.append(
            f"{mean:4.1f} ({mean_hl:4.1f})   {u.T(hi['temp_max']):4.1f}  day {hi['date'].day:02d}"
            f"     {u.T(lo['temp_min']):4.1f}  day {lo['date'].day:02d}   {tot_hdd:05.1f}    {tot_cdd:05.1f}"
            f"   {tot_rain:05.2f}   {wavg:04.1f}     {u.W(gu['wind_gust_max']):04.1f}   day {gu['date'].day:02d}"
            f"     {dir3(mdir)}")
        hot, cold = (90.0, 32.0) if u.f else (32.2, 0.0)
        zero = 0.0 if u.f else -17.8
        lines.append(f"Max >= {hot:5.1f}: {sum(1 for s in days if u.T(s['temp_max']) >= hot):2d}")
        lines.append(f"Max <= {cold:5.1f}: {sum(1 for s in days if u.T(s['temp_max']) <= cold):2d}")
        lines.append(f"Min <= {cold:5.1f}: {sum(1 for s in days if u.T(s['temp_min']) <= cold):2d}")
        lines.append(f"Min <= {zero:5.1f}: {sum(1 for s in days if u.T(s['temp_min']) <= zero):2d}")
        wet = max(days, key=lambda s: s["rain_total"])
        lines.append(f"Max Rain: {u.R(wet['rain_total']):.2f} ON {wet['date'].day}-{month:02d}-{year % 100:02d}")
        th = (0.01, 0.1, 1.0) if u.inch else (0.2, 2.0, 20.0)
        cnt = [sum(1 for s in days if u.R(s["rain_total"]) > t) for t in th]
        if u.inch:
            lines.append(f"Days of Rain: {cnt[0]} (> .008in) {cnt[1]} (> .08in) {cnt[2]} (> 0.8in)")
        else:
            lines.append(f"Days of Rain: {cnt[0]} (> 0.2mm) {cnt[1]} (> 2mm) {cnt[2]} (> 20mm)")
    return "\r\n".join(lines) + "\r\n"


def noaa_month_htm(cfg, data, year, month):
    body = noaa_month_text(cfg, data, year, month)
    return ("<HTML><HEAD>\r\n<TITLE>Daily noaa report</TITLE>\r\n</HEAD>\r\n<PRE>\r\n"
            + body + "\r\n\r\n</PRE>\r\n</HTML>\r\n")


# --------------------------------------------------------------------------

def _ext_line(label, val, unit, s, key, u):
    t = s.get(key + "_t")
    d = dt.datetime.fromtimestamp(t) if t else None
    when = f"on day {d.day:02d} at time {d.strftime('%H:%M')}" if d else ""
    return f" {label:<24}= {val}{unit} {when}"


def month_report_htm(cfg, data, year, month):
    """<Month><Year>.htm in WD's 'Daily report' layout."""
    u = Units(cfg)
    days = month_days(data, year, month)
    mname = calendar.month_name[month]
    year_start = int(dt.datetime(year, 1, 1).timestamp())
    month_start = int(dt.datetime(year, month, 1).timestamp())
    out = ['<HTML><HEAD><META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=iso-8859-1"/>',
           "<TITLE>Daily Report</TITLE></HEAD><BODY>", '<BODY BACKGROUND="">',
           f'<CENTER><FONT COLOR="no" SIZE=+2><B>Daily report for  {mname} {year}</FONT></B></CENTER>',
           "<PRE>"]
    td = lambda c: f"{u.T(c):.1f}{u.tl}"
    pr = lambda h: f"{u.P(h):.3f}" if u.inhg else f"{u.P(h):.1f}"
    for s in days:
        d = s["date"]
        dn = f"{d.day:02d}"
        day_end = int(dt.datetime.combine(d + dt.timedelta(days=1), dt.time()).timestamp())
        r_month = data.rain_between(month_start, day_end)
        r_year = data.rain_between(year_start, day_end)
        when = lambda key: (f"on day {dn} at time {dt.datetime.fromtimestamp(s[key]).strftime('%H:%M')}"
                            if s.get(key) else f"on day {dn} at time 00:00")
        out += [
            f'<FONT COLOR="#3333FF" SIZE=+2 style="font-family: Arial"><B>Averages and Extremes for day :{dn}</B></font>',
            "-" * 60,
            '<FONT COLOR="#000000" style="font-family: monospace">',
            f" Average temperature     = {td(s['temp_avg'])}",
            f" Average humidity        = {s['humidity_avg']:.0f}%",
            f" Average dewpoint        = {td(s['dew_avg'])}",
            f" Average barometer       = {u.P(s['slp_avg']):.1f} {u.pl}",
            f" Average windspeed       = {u.W(s['wind_avg_avg']):.1f} {u.wl}",
            f" Average gustspeed       = {u.W(s['wind_gust_avg']):.1f} {u.wl}",
            f" Average direction       = {s['dir_avg']:.0f}{DEG} ({dir3(s['dir_avg'])})",
            f" Rainfall for month      = {u.R(r_month):.2f} {u.rl}",
            f" Rainfall for year       = {u.R(r_year):.2f} {u.rl}",
            f" Rainfall for day        = {u.R(s['rain_total']):.2f} {u.rl}",
            f" Maximum rain per minute = {u.R(s['rain_max']):.2f} {u.rl} {when('rain_max_t')}",
            f'<FONT COLOR="#FF0000"> Maximum temperature     = {td(s["temp_max"])} {when("temp_max_t")}</FONT>',
            f'<FONT COLOR="#3333FF"> Minimum temperature     = {td(s["temp_min"])} {when("temp_min_t")}</FONT>',
            f'<FONT COLOR="#000000"> Maximum humidity        = {s["humidity_max"]:.0f}% {when("humidity_max_t")}',
            f" Minimum humidity        = {s['humidity_min']:.0f}% {when('humidity_min_t')}",
            f" Maximum dewpoint        = {td(s['dew_max'])} {when('dew_max_t')}",
            f" Minimum dewpoint        = {td(s['dew_min'])} {when('dew_min_t')}",
            f" Maximum pressure        = {pr(s['slp_max'])} {u.pl} {when('slp_max_t')}",
            f" Minimum pressure        = {pr(s['slp_min'])} {u.pl} {when('slp_min_t')}",
            f" Maximum windspeed       = {u.W(s['wind_avg_max']):.1f} {u.wl} {when('wind_avg_max_t')}",
            f" Maximum gust speed      = {u.W(s['wind_gust_max']):.1f} {u.wl}  from {s.get('wind_gust_max_dir') or 0:03.0f} {DEG}({dir3(s.get('wind_gust_max_dir'))}) {when('wind_gust_max_t')}",
            f" Daily wind run          = {u.run(s['wind_run_km']):05.1f}{u.runl}",
            f" Maximum heat index      = {td(s['hi_max'])} {when('hi_max_t')}",
            " ",
            "</FONT>",
            f'<FONT SIZE=+0><A HREF="{d.strftime("%Y%m%d")}.gif">Click here for todays 24 hour graph  :{d.day}  :{d.month}  :{d.year}</A></FONT>',
            "<br>",
        ]
    if days:
        import math
        n = len(days)
        avg = lambda key: sum(s[key] for s in days if s.get(key) is not None) / n
        ext = lambda key, f: f(days, key=lambda s: s[key] if s.get(key) is not None else (-1e9 if f is max else 1e9))
        mt = lambda s, key: f"on day {s['date'].day:02d} at time {dt.datetime.fromtimestamp(s[key]).strftime('%H:%M')}" if s.get(key) else ""
        x = sum(math.sin(math.radians(s["dir_avg"])) for s in days)
        y = sum(math.cos(math.radians(s["dir_avg"])) for s in days)
        mdir = (math.degrees(math.atan2(x, y)) + 360) % 360
        hi, lo = ext("temp_max", max), ext("temp_min", min)
        hh, hl = ext("humidity_max", max), ext("humidity_min", min)
        dh, dl = ext("dew_max", max), ext("dew_min", min)
        ph, pl = ext("slp_max", max), ext("slp_min", min)
        wa, wg = ext("wind_avg_max", max), ext("wind_gust_max", max)
        hx, rm = ext("hi_max", max), ext("rain_max", max)
        base = 50.0 if u.f else 10.0
        gdd = sum(max(0.0, (u.T(s["temp_max"]) + u.T(s["temp_min"])) / 2 - base) for s in days)
        sun_m = sum(s["sun_minutes"] for s in days)
        out += [
            '<FONT COLOR="#000000" style="font-family: monospace">',
            " " + "-" * 93,
            f"   Averages and Extremes for the month of {mname} {year}",
            " ",
            " " + "-" * 93,
            f" Average temperature     = {td(avg('temp_avg'))}",
            f" Average humidity        = {avg('humidity_avg'):.0f}%",
            f" Average dewpoint        = {td(avg('dew_avg'))}",
            f" Average barometer       = {pr(avg('slp_avg'))} {u.pl}",
            f" Average windspeed       = {u.W(avg('wind_avg_avg')):.1f} {u.wl}",
            f" Average gustspeed       = {u.W(avg('wind_gust_avg')):.1f} {u.wl}",
            f" Average direction       = {mdir:.0f}{DEG} ({dir3(mdir)})",
            f" Rainfall for month      = {u.R(data.rain_between(month_start)):.2f} {u.rl}",
            f" Rainfall for year       = {u.R(data.rain_between(year_start)):.2f} {u.rl}",
            f" Maximum rain per minute = {u.R(rm['rain_max']):.2f} {u.rl[:2]} {mt(rm, 'rain_max_t')}",
            f" Maximum temperature     = {td(hi['temp_max'])} {mt(hi, 'temp_max_t')}",
            f" Minimum temperature     = {td(lo['temp_min'])} {mt(lo, 'temp_min_t')}",
            f" Maximum humidity        = {hh['humidity_max']:.0f}% {mt(hh, 'humidity_max_t')}",
            f" Minimum humidity        = {hl['humidity_min']:.0f}% {mt(hl, 'humidity_min_t')}",
            f" Maximum dewpoint        = {td(dh['dew_max'])} {mt(dh, 'dew_max_t')}",
            f" Minimum dewpoint        = {td(dl['dew_min'])} {mt(dl, 'dew_min_t')}",
            f" Maximum pressure        = {u.P(ph['slp_max']):.2f} {u.pl} {mt(ph, 'slp_max_t')}",
            f" Minimum pressure        = {u.P(pl['slp_min']):.2f} {u.pl} {mt(pl, 'slp_min_t')}",
            f" Maximum windspeed       = {u.W(wa['wind_avg_max']):.1f} {u.wl} from {wa.get('wind_avg_max_dir') or 0:03.0f}{DEG}({dir3(wa.get('wind_avg_max_dir'))}) {mt(wa, 'wind_avg_max_t')}",
            f" Maximum gust speed      = {u.W(wg['wind_gust_max']):.1f} {u.wl} from {wg.get('wind_gust_max_dir') or 0:03.0f}{DEG}({dir3(wg.get('wind_gust_max_dir'))}) {mt(wg, 'wind_gust_max_t')}",
            f" Maximum heat index      = {td(hx['hi_max'])} {mt(hx, 'hi_max_t')}",
            f" Avg daily max temp      ={td(avg('temp_max'))}",
            f" Avg daily min temp      ={td(avg('temp_min'))}",
            f" Growing degrees days    ={gdd:.1f} GDD",
            f" Total windrun           = {u.run(sum(s['wind_run_km'] for s in days)):.1f}{u.runl}",
            " ------------------------------------------",
            " Day, Sunshine hours, ET, max solar, max uv",
            " ------------------------------------------",
        ]
        for s in days:
            m = s["sun_minutes"]
            out.append(f" {s['date'].day:02d} {m // 60:02d}:{m % 60:02d}hrs ,ET :0.00 {u.rl} ,{s.get('solar_max') or 0:.1f} W/m²")
        out += [f" Sunshine hours month to date= {sun_m // 60:02d}:{sun_m % 60:02d} hrs",
                f" Frost days= {sum(1 for s in days if (s['temp_min'] or 0) <= 0)}",
                " -----------------------------------",
                " Daily rain totals",
                " -----------------------------------"]
        for s in days:
            if s["rain_total"] > 0:
                out.append(f" {u.R(s['rain_total']):.2f} {u.rl} on day {s['date'].day:02d}")
    out.append("</FONT></PRE></FONT></BODY></HTML>")
    return "\r\n".join(out) + "\r\n"


def daily_table_htm(cfg, data, year, month):
    """dailyreport.htm: one line per day, then the month summary."""
    u = Units(cfg)
    days = month_days(data, year, month)
    mname = calendar.month_name[month]
    dash = "-" * 154
    out = ["<HTML><HEAD>", "<TITLE>Daily weather report</TITLE>", "</HEAD>", "<PRE>", "<PRE>", dash,
           f"    Averages and Extremes for day :{mname} {year}", dash,
           "Day      Temp         Wind       Gust       Rain       Max Temp     Min Temp   Av Hum   "
           "Av Baro       Av Dir       Wind run   Windchill Sunshine  ET  Max Solar", dash]
    tu, ru, wu = u.tl, ("in." if u.inch else "mm "), u.wl
    for s in days:
        m = s["sun_minutes"]
        baro = f"{u.P(s['slp_avg']):6.3f} in." if u.inhg else f"{u.P(s['slp_avg']):6.1f} hPa"
        out.append(
            f" {s['date'].day:02d}      {u.T(s['temp_avg']):4.1f}{tu}    {u.W(s['wind_avg_avg']):04.1f}{wu}"
            f"    {u.W(s['wind_gust_max']):04.1f}{wu}    {u.R(s['rain_total']):4.2f}{ru}"
            f"       {u.T(s['temp_max']):4.1f}{tu}       {u.T(s['temp_min']):4.1f}{tu}"
            f"     {s['humidity_avg']:03.0f}%     {baro}     {s['dir_avg']:03.0f} {DEG} ({dir3(s['dir_avg'])})"
            f"  {u.run(s['wind_run_km']):05.1f}{u.runl}   {u.T(s['wc_min']):4.1f}{tu}"
            f"    {m // 60:02d}:{m % 60:02d}   0.0    {s.get('solar_max') or 0:5.1f}       ")
    full = month_report_htm(cfg, data, year, month)
    i = full.find("   Averages and Extremes for the month of")
    if i > 0:
        tail = full[full.rfind("\r\n", 0, full.rfind("\r\n", 0, i)) + 2:]
        tail = tail.replace("</FONT></PRE></FONT></BODY></HTML>", "").strip("\r\n")
        out.append(tail)
    out += ["", "</PRE></BODY></HTML>"]
    return "\r\n".join(out) + "\r\n"
