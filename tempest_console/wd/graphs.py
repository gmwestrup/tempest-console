"""Weather Display style GIF graphs (black background, coloured traces).

  curr24hourgraph.gif   rolling 24 hours
  curr72hourgraph.gif   rolling 72 hours
  YYYYMMDD.gif          one calendar day (archived each midnight)
  monthtodate.gif       daily highs/lows/rain for the month so far
"""
import datetime as dt
import io
import time

from PIL import Image, ImageDraw, ImageFont

from .. import wx
from .data import DAY, midnight
from .reports import Units

W, H = 466, 555
BG = (0, 0, 0)
GRID = (60, 60, 60)
FRAME = (150, 150, 150)
TXT = (230, 230, 230)
C = {"wind": (235, 235, 235), "gust": (110, 230, 0), "baro": (230, 0, 230), "dir": (255, 255, 0),
     "rain": (255, 40, 40), "hum": (110, 110, 255), "solar": (230, 210, 0), "uv": (255, 120, 0),
     "temp": (0, 230, 80), "dew": (230, 0, 230), "hi": (255, 80, 80), "lo": (90, 150, 255)}


def _font(size=11):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


class Panel:
    def __init__(self, draw, box, t0, t1, xlabels):
        self.d, (self.x0, self.y0, self.x1, self.y1) = draw, box
        self.t0, self.t1 = t0, t1
        self.f = _font(10)
        draw.rectangle(box, outline=FRAME)
        for t, label in xlabels:
            x = self.tx(t)
            draw.line([(x, self.y0), (x, self.y1)], fill=GRID)

    def tx(self, t):
        return self.x0 + (t - self.t0) / (self.t1 - self.t0) * (self.x1 - self.x0)

    def axis(self, lo, hi, side, color, steps=10, decimals=0):
        span = (hi - lo) or 1
        for i in range(steps + 1):
            v = lo + span * i / steps
            y = self.y1 - (self.y1 - self.y0) * i / steps
            if side == "left":
                self.d.line([(self.x0, y), (self.x1, y)], fill=GRID)
                self.d.text((self.x0 - 4, y), f"{v:.{decimals}f}", fill=color, font=self.f, anchor="rm")
            else:
                self.d.text((self.x1 + 4, y), f"{v:.{decimals}f}", fill=color, font=self.f, anchor="lm")
        return lambda val: self.y1 - (val - lo) / span * (self.y1 - self.y0)

    def series(self, pts, ymap, color, width=1, bars=False):
        xy = [(self.tx(t), max(self.y0, min(self.y1, ymap(v)))) for t, v in pts if v is not None]
        if bars:
            for x, y in xy:
                self.d.line([(x, self.y1), (x, y)], fill=color)
        elif len(xy) > 1:
            self.d.line(xy, fill=color, width=width)


def _bounds(vals, pad=0.05, floor=None, minspan=1.0):
    vals = [v for v in vals if v is not None]
    if not vals:
        return 0, 1
    lo, hi = min(vals), max(vals)
    if hi - lo < minspan:
        mid = (hi + lo) / 2
        lo, hi = mid - minspan / 2, mid + minspan / 2
    span = hi - lo
    lo, hi = lo - span * pad, hi + span * pad
    if floor is not None:
        lo = max(lo, floor)
    return lo, hi


def _xlabels(t0, t1):
    span = t1 - t0
    step = 2 * 3600 if span <= DAY + 60 else 12 * 3600
    first = (int(t0) // step + 1) * step
    out = []
    t = first
    while t <= t1:
        d = dt.datetime.fromtimestamp(t)
        out.append((t, d.strftime("%H") if step < DAY / 2 else d.strftime("%d %Hh")))
        t += step
    return out


def time_graph(cfg, data, t0, t1, title):
    u = Units(cfg)
    rows = data.rows(t0, t1)
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    f = _font(11)
    xl = _xlabels(t0, t1)
    # day rain running total
    tot, day, rain = 0.0, None, []
    for r in rows:
        rd = dt.date.fromtimestamp(r["time"])
        if rd != day:
            tot, day = 0.0, rd
        tot += r["rain"]
        rain.append((r["time"], u.R(tot)))
    # ---- panel 1: wind & barometer
    d.text((4, 2), f"Windspeed ({u.wl})", fill=C["wind"], font=f)
    d.text((W // 2, 2), title, fill=C["dir"], font=f, anchor="ma")
    d.text((W - 4, 2), f"Barometer ({u.pl})", fill=C["baro"], font=f, anchor="ra")
    p1 = Panel(d, (32, 16, 412, 216), t0, t1, xl)
    wl = _bounds([u.W(r["wind_gust"]) for r in rows], floor=0, minspan=10)
    ym = p1.axis(0, max(10, round(wl[1] / 5 + 0.5) * 5), "left", C["wind"])
    p1.series([(r["time"], u.W(r["wind_avg"])) for r in rows], ym, C["wind"])
    p1.series([(r["time"], u.W(r["wind_gust"])) for r in rows], ym, C["gust"])
    pb = _bounds([u.P(r["slp"]) for r in rows], minspan=0.3 if u.inhg else 10)
    ymp = p1.axis(pb[0], pb[1], "right", C["baro"], decimals=2 if u.inhg else 0)
    p1.series([(r["time"], u.P(r["slp"])) for r in rows], ymp, C["baro"], width=2)
    for t, lab in xl:
        d.text((p1.tx(t), 222), lab, fill=TXT, font=f, anchor="ma")
    # ---- panel 2: wind direction
    p2 = Panel(d, (32, 240, 412, 318), t0, t1, xl)
    ymd = p2.axis(0, 360, "left", C["dir"], steps=4)
    for i, lab in enumerate("NESWN"[::-1]):
        d.text((432, 240 + i * 19.5), lab, fill=C["dir"], font=f, anchor="mm")
    p2.series([(r["time"], r["wind_dir"]) for r in rows if (r["wind_avg"] or 0) > 0], ymd, C["dir"])
    # ---- panel 3: temp, dew, hum, rain, solar, uv
    d.text((4, 326), f"Rainfall ({u.rl})", fill=C["rain"], font=f)
    d.text((92, 326), "Humidity", fill=C["hum"], font=f)
    d.text((150, 326), "Solar", fill=C["solar"], font=f)
    d.text((215, 326), "UV", fill=C["uv"], font=f)
    d.text((W - 4, 326), f"Temperature ({u.tl[-1]}) Dew Point", fill=C["temp"], font=f, anchor="ra")
    p3 = Panel(d, (32, 342, 412, 520), t0, t1, xl)
    yh = p3.axis(0, 100, "left", C["hum"])
    tb = _bounds([u.T(r["temp"]) for r in rows] + [u.T(r["dew"]) for r in rows], minspan=10)
    yt = p3.axis(tb[0], tb[1], "right", C["temp"])
    rmax = max([v for _, v in rain] + [1.0 if u.inch else 25.0])
    yr = lambda v: p3.y1 - v / rmax * (p3.y1 - p3.y0)
    smax = max([r["solar"] or 0 for r in rows] + [400])
    ys = lambda v: p3.y1 - v / smax * (p3.y1 - p3.y0)
    yu = lambda v: p3.y1 - v / 15 * (p3.y1 - p3.y0)
    p3.series([(r["time"], r["solar"]) for r in rows], ys, C["solar"])
    p3.series([(r["time"], r["uv"]) for r in rows], yu, C["uv"])
    p3.series([(r["time"], r["humidity"]) for r in rows], yh, C["hum"], width=2)
    p3.series(rain, yr, C["rain"], width=2)
    p3.series([(r["time"], u.T(r["dew"])) for r in rows], yt, C["dew"], width=2)
    p3.series([(r["time"], u.T(r["temp"])) for r in rows], yt, C["temp"], width=2)
    for t, lab in xl:
        d.text((p3.tx(t), 526), lab, fill=TXT, font=f, anchor="ma")
    if not rows:
        d.text((W // 2, H // 2), "No data", fill=TXT, font=_font(16), anchor="mm")
    return _gif(img)


def month_graph(cfg, data, year, month):
    from .reports import month_days
    import calendar
    u = Units(cfg)
    days = month_days(data, year, month)
    n = calendar.monthrange(year, month)[1]
    img = Image.new("RGB", (W, 300), BG)
    d = ImageDraw.Draw(img)
    f = _font(11)
    d.text((W // 2, 2), f"Month to date: {calendar.month_name[month]} {year}", fill=C["dir"], font=f, anchor="ma")
    d.text((4, 2), f"Temp ({u.tl})", fill=C["temp"], font=f)
    d.text((W - 4, 2), f"Rain ({u.rl})", fill=C["rain"], font=f, anchor="ra")
    t0, t1 = 0.5, n + 0.5
    p = Panel(d, (32, 18, 420, 270), t0, t1, [])
    tb = _bounds([u.T(s["temp_max"]) for s in days] + [u.T(s["temp_min"]) for s in days], minspan=20)
    yt = p.axis(tb[0], tb[1], "left", C["temp"])
    rmax = max([u.R(s["rain_total"]) for s in days] + [1.0 if u.inch else 25.0])
    yr = p.axis(0, rmax, "right", C["rain"], decimals=1)
    for s in days:
        x = p.tx(s["date"].day)
        r = u.R(s["rain_total"])
        if r > 0:
            d.rectangle([x - 4, yr(r), x + 4, p.y1], fill=C["rain"])
    p.series([(s["date"].day, u.T(s["temp_max"])) for s in days], yt, C["hi"], width=2)
    p.series([(s["date"].day, u.T(s["temp_min"])) for s in days], yt, C["lo"], width=2)
    for day in range(1, n + 1, 2):
        d.text((p.tx(day), 276), f"{day}", fill=TXT, font=f, anchor="ma")
    return _gif(img)


def _gif(img):
    buf = io.BytesIO()
    img.convert("P", palette=Image.ADAPTIVE, colors=64).save(buf, format="GIF")
    return buf.getvalue()


def day_graph(cfg, data, day):
    s = midnight(day)
    title = f"24 hour graph day : {day.strftime('%B')} {day.day} {day.year}"
    return time_graph(cfg, data, s, s + DAY, title)


def rolling_graph(cfg, data, hours):
    now = time.time()
    return time_graph(cfg, data, now - hours * 3600, now, f"Last {hours} hours")
