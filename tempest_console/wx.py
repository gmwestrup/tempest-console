"""Tempest UDP message decoding, derived weather values and unit conversion.

Field layouts follow the WeatherFlow Tempest UDP reference (v143+).
All internal values are metric: C, m/s, mb, mm, km.
"""
import math

OBS_ST_FIELDS = [
    "time", "wind_lull", "wind_avg", "wind_gust", "wind_dir", "wind_interval",
    "pressure", "temp", "humidity", "lux", "uv", "solar",
    "rain_1min", "precip_type", "strike_dist", "strike_count", "battery",
    "report_interval",
]

SENSOR_FLAGS = {
    0b000000001: "Lightning sensor failed",
    0b000000010: "Lightning noise",
    0b000000100: "Lightning disturber",
    0b000001000: "Pressure sensor failed",
    0b000010000: "Temperature sensor failed",
    0b000100000: "Humidity sensor failed",
    0b001000000: "Wind sensor failed",
    0b010000000: "Rain sensor failed",
    0b100000000: "Light/UV sensor failed",
}

PRECIP_TYPES = {0: "None", 1: "Rain", 2: "Hail", 3: "Rain + Hail"}


def decode(msg):
    """Turn a raw UDP JSON dict into a normalised event dict, or None."""
    t = msg.get("type")
    sn = msg.get("serial_number")
    if t == "obs_st":
        out = []
        for row in msg.get("obs", []):
            rec = {name: (row[i] if i < len(row) else None)
                   for i, name in enumerate(OBS_ST_FIELDS)}
            out.append({"kind": "obs", "serial": sn, **rec})
        return out
    if t == "rapid_wind":
        ob = msg.get("ob", [None, None, None])
        return [{"kind": "wind", "serial": sn, "time": ob[0],
                 "speed": ob[1], "dir": ob[2]}]
    if t == "evt_strike":
        e = msg.get("evt", [None, None, None])
        return [{"kind": "strike", "serial": sn, "time": e[0],
                 "distance": e[1], "energy": e[2]}]
    if t == "evt_precip":
        e = msg.get("evt", [None])
        return [{"kind": "rain_start", "serial": sn, "time": e[0]}]
    if t == "device_status":
        flags = msg.get("sensor_status", 0) or 0
        problems = [txt for bit, txt in SENSOR_FLAGS.items() if flags & bit]
        return [{"kind": "device_status", "serial": sn,
                 "time": msg.get("timestamp"), "uptime": msg.get("uptime"),
                 "voltage": msg.get("voltage"), "rssi": msg.get("rssi"),
                 "hub_rssi": msg.get("hub_rssi"),
                 "firmware": msg.get("firmware_revision"),
                 "sensor_problems": problems}]
    if t == "hub_status":
        return [{"kind": "hub_status", "serial": sn,
                 "time": msg.get("timestamp"), "uptime": msg.get("uptime"),
                 "rssi": msg.get("rssi"),
                 "firmware": msg.get("firmware_revision"),
                 "reset_flags": msg.get("reset_flags")}]
    return None


# ---------------------------------------------------------------- derived --

def dew_point(temp_c, rh):
    if temp_c is None or not rh:
        return None
    a, b = 17.625, 243.04
    g = math.log(rh / 100.0) + a * temp_c / (b + temp_c)
    return b * g / (a - g)


def heat_index(temp_c, rh):
    t = c_to_f(temp_c)
    hi = 0.5 * (t + 61.0 + (t - 68.0) * 1.2 + rh * 0.094)
    if (hi + t) / 2 >= 80:
        hi = (-42.379 + 2.04901523 * t + 10.14333127 * rh
              - 0.22475541 * t * rh - 0.00683783 * t * t
              - 0.05481717 * rh * rh + 0.00122874 * t * t * rh
              + 0.00085282 * t * rh * rh - 0.00000199 * t * t * rh * rh)
        if rh < 13 and 80 <= t <= 112:
            hi -= ((13 - rh) / 4) * math.sqrt((17 - abs(t - 95)) / 17)
        elif rh > 85 and 80 <= t <= 87:
            hi += ((rh - 85) / 10) * ((87 - t) / 5)
    return f_to_c(hi)


def wind_chill(temp_c, wind_ms):
    t = c_to_f(temp_c)
    v = wind_ms * 2.23694
    wc = 35.74 + 0.6215 * t - 35.75 * v ** 0.16 + 0.4275 * t * v ** 0.16
    return f_to_c(wc)


def feels_like(temp_c, rh, wind_ms):
    if temp_c is None:
        return None
    t_f = c_to_f(temp_c)
    if t_f <= 50 and wind_ms is not None and wind_ms * 2.23694 > 3:
        return wind_chill(temp_c, wind_ms)
    if t_f >= 80 and rh is not None:
        return heat_index(temp_c, rh)
    return temp_c


def sea_level_pressure(station_mb, elevation_m, temp_c=15.0):
    if station_mb is None:
        return None
    if not elevation_m:
        return station_mb
    t = 15.0 if temp_c is None else temp_c
    return station_mb * (1 - (0.0065 * elevation_m) /
                         (t + 0.0065 * elevation_m + 273.15)) ** -5.257


def compass(deg):
    if deg is None:
        return ""
    pts = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    return pts[int((deg % 360) / 22.5 + 0.5) % 16]


def beaufort(wind_ms):
    if wind_ms is None:
        return None
    limits = [0.5, 1.6, 3.4, 5.5, 8.0, 10.8, 13.9, 17.2, 20.8, 24.5, 28.5, 32.7]
    for i, lim in enumerate(limits):
        if wind_ms < lim:
            return i
    return 12


def uv_category(uv):
    if uv is None:
        return ""
    if uv < 3: return "Low"
    if uv < 6: return "Moderate"
    if uv < 8: return "High"
    if uv < 11: return "Very High"
    return "Extreme"


def rain_intensity(mm_per_hr):
    if not mm_per_hr:
        return "None"
    if mm_per_hr < 0.25: return "Very Light"
    if mm_per_hr < 1.0: return "Light"
    if mm_per_hr < 4.0: return "Moderate"
    if mm_per_hr < 16.0: return "Heavy"
    if mm_per_hr < 50.0: return "Very Heavy"
    return "Extreme"


# ------------------------------------------------------------------ units --

def c_to_f(c):
    return None if c is None else c * 9 / 5 + 32


def f_to_c(f):
    return None if f is None else (f - 32) * 5 / 9


def conv_temp(c, unit):
    if c is None:
        return None
    return c_to_f(c) if unit == "f" else c


def conv_wind(ms, unit):
    if ms is None:
        return None
    return ms * {"mph": 2.23694, "kph": 3.6, "kts": 1.94384, "mps": 1.0}[unit]


def conv_pressure(mb, unit):
    if mb is None:
        return None
    return mb * 0.0295300 if unit == "inhg" else mb


def conv_rain(mm, unit):
    if mm is None:
        return None
    return mm / 25.4 if unit == "in" else mm


def conv_dist(km, unit):
    if km is None:
        return None
    return km * 0.621371 if unit == "mi" else km


def to_metric_temp(v, unit):
    return f_to_c(v) if unit == "f" else v


def to_metric_wind(v, unit):
    return v / {"mph": 2.23694, "kph": 3.6, "kts": 1.94384, "mps": 1.0}[unit]


def to_metric_rain(v, unit):
    return v * 25.4 if unit == "in" else v


def to_metric_dist(v, unit):
    return v / 0.621371 if unit == "mi" else v


UNIT_LABELS = {
    "temp": {"f": "°F", "c": "°C"},
    "wind": {"mph": "mph", "kph": "km/h", "mps": "m/s", "kts": "kts"},
    "pressure": {"inhg": "inHg", "mb": "mb", "hpa": "hPa"},
    "rain": {"in": "in", "mm": "mm"},
    "distance": {"mi": "mi", "km": "km"},
}

DECIMALS = {
    "temp": 1, "wind": {"mph": 1, "kph": 1, "mps": 1, "kts": 1},
    "pressure": {"inhg": 2, "mb": 1, "hpa": 1},
    "rain": {"in": 2, "mm": 1}, "distance": 1,
}


def rnd(v, n):
    return None if v is None else round(v, n)
