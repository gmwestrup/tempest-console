"""Derived values the way Weather Display computes / presents them.
Internal units are metric (C, m/s, hPa, mm)."""
import datetime as dt
import math

from .. import wx

KTS = 1.94384


def humidex(t, rh):
    if t is None or rh is None:
        return None
    td = wx.dew_point(t, rh)
    e = 6.11 * math.exp(5417.7530 * ((1 / 273.16) - (1 / (273.15 + td))))
    h = t + 0.5555 * (e - 10.0)
    return max(h, t)


def apparent(t, rh, ws):
    """Australian BoM apparent temperature."""
    if t is None or rh is None:
        return None
    e = rh / 100.0 * 6.105 * math.exp(17.27 * t / (237.7 + t))
    return t + 0.33 * e - 0.70 * (ws or 0) - 4.0


def heat_index(t, rh):
    if t is None or rh is None:
        return None
    if wx.c_to_f(t) < 80:
        return t
    return wx.heat_index(t, rh)


def wind_chill(t, ws):
    if t is None:
        return None
    if wx.c_to_f(t) > 50 or (ws or 0) * 2.23694 <= 3:
        return t
    return min(t, wx.wind_chill(t, ws))


def wet_bulb(t, rh):
    if t is None or rh is None:
        return None
    return (t * math.atan(0.151977 * math.sqrt(rh + 8.313659)) + math.atan(t + rh)
            - math.atan(rh - 1.676331)
            + 0.00391838 * rh ** 1.5 * math.atan(0.023101 * rh) - 4.686035)


def cloud_base_ft(t, td):
    if t is None or td is None:
        return None
    return max(0.0, (wx.c_to_f(t) - wx.c_to_f(td)) / 4.4 * 1000)


# ------------------------------------------------------------ sun & moon --

def _jd(d):
    return d.timestamp() / 86400.0 + 2440587.5


def solar_elevation(lat, lon, when=None):
    """Solar elevation (degrees). lon is +east."""
    when = when or dt.datetime.now(dt.timezone.utc)
    if when.tzinfo is None:
        when = when.astimezone(dt.timezone.utc)
    n = _jd(when) - 2451545.0
    L = (280.460 + 0.9856474 * n) % 360
    g = math.radians((357.528 + 0.9856003 * n) % 360)
    lam = math.radians(L + 1.915 * math.sin(g) + 0.020 * math.sin(2 * g))
    eps = math.radians(23.439 - 0.0000004 * n)
    ra = math.atan2(math.cos(eps) * math.sin(lam), math.cos(lam))
    dec = math.asin(math.sin(eps) * math.sin(lam))
    gmst = (18.697374558 + 24.06570982441908 * n) % 24
    lst = math.radians((gmst * 15 + lon) % 360)
    ha = lst - ra
    la = math.radians(lat)
    el = math.asin(math.sin(la) * math.sin(dec) + math.cos(la) * math.cos(dec) * math.cos(ha))
    return math.degrees(el)


def clear_sky_solar(lat, lon, when=None, atc=0.8):
    """Theoretical clear-sky radiation W/m2 (Ryan-Stolzenbach style)."""
    el = solar_elevation(lat, lon, when)
    if el <= 0:
        return 0.0
    s = math.sin(math.radians(el))
    m = 1 / (s + 0.50572 * (el + 6.07995) ** -1.6364)
    return 1361 * s * atc ** m


def sun_times(lat, lon, day=None, zenith=90.833):
    """Sunrise/sunset as local datetimes (NOAA algorithm). lon +east."""
    day = day or dt.date.today()
    out = []
    for rising in (True, False):
        N = day.timetuple().tm_yday
        lng_hour = lon / 15
        t = N + ((6 if rising else 18) - lng_hour) / 24
        M = 0.9856 * t - 3.289
        L = (M + 1.916 * math.sin(math.radians(M)) + 0.020 * math.sin(math.radians(2 * M)) + 282.634) % 360
        RA = math.degrees(math.atan(0.91764 * math.tan(math.radians(L)))) % 360
        RA = (RA + (math.floor(L / 90) * 90 - math.floor(RA / 90) * 90)) / 15
        sin_dec = 0.39782 * math.sin(math.radians(L))
        cos_dec = math.cos(math.asin(sin_dec))
        cos_h = ((math.cos(math.radians(zenith)) - sin_dec * math.sin(math.radians(lat)))
                 / (cos_dec * math.cos(math.radians(lat))))
        if cos_h > 1 or cos_h < -1:
            out.append(None)
            continue
        H = (360 - math.degrees(math.acos(cos_h))) if rising else math.degrees(math.acos(cos_h))
        H /= 15
        T = H + RA - 0.06571 * t - 6.622
        UT = (T - lng_hour) % 24
        base = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc)
        when = base + dt.timedelta(hours=UT)
        local = when.astimezone()
        if local.date() != day:  # wrapped across midnight
            local += dt.timedelta(days=(day - local.date()).days)
        out.append(local.replace(tzinfo=None))
    return out[0], out[1]


def moon_phase(when=None):
    """Return (age_days, illumination_percent, phase_name)."""
    when = when or dt.datetime.now(dt.timezone.utc)
    known_new = dt.datetime(2000, 1, 6, 18, 14, tzinfo=dt.timezone.utc)
    syn = 29.530588853
    age = ((when - known_new).total_seconds() / 86400.0) % syn
    illum = (1 - math.cos(2 * math.pi * age / syn)) / 2 * 100
    names = ["New Moon", "Waxing Crescent", "First Quarter", "Waxing Gibbous",
             "Full Moon", "Waning Gibbous", "Last Quarter", "Waning Crescent"]
    idx = int((age / syn) * 8 + 0.5) % 8
    return age, illum, names[idx]


# --------------------------------------------------------------- format --

def ampm(ts, sep="_"):
    """WD style 12-hour time: 9:13_AM"""
    if ts is None:
        return f"12:00{sep}AM"
    d = dt.datetime.fromtimestamp(ts) if not isinstance(ts, dt.datetime) else ts
    return d.strftime("%I:%M").lstrip("0") + sep + d.strftime("%p")


def hhmm(ts):
    if ts is None:
        return "00:00"
    return dt.datetime.fromtimestamp(ts).strftime("%H:%M")


def compass(deg):
    return wx.compass(deg) if deg is not None else "N"
