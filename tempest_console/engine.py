"""The running core: UDP listener, live state, alerts, forecast polling, pub/sub."""
import json
import logging
import queue
import socket
import threading
import time

import requests

from . import wx
from .store import Store, local_midnight

log = logging.getLogger("tempest")


class Hub:
    """Simple pub/sub so the dashboard can stream live updates."""

    def __init__(self):
        self._subs = set()
        self._lock = threading.Lock()

    def subscribe(self):
        q = queue.Queue(maxsize=200)
        with self._lock:
            self._subs.add(q)
        return q

    def unsubscribe(self, q):
        with self._lock:
            self._subs.discard(q)

    def publish(self, kind, data):
        msg = {"type": kind, "data": data}
        with self._lock:
            for q in list(self._subs):
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    pass


class Engine:
    def __init__(self, config, db_path):
        self.cfg = config
        self.store = Store(db_path)
        self.hub = Hub()
        self.wind = {}                 # latest rapid wind
        self.device = {}               # latest device_status
        self.hub_status = {}           # latest hub_status
        self.forecast = None
        self.forecast_error = None
        self.last_packet = None
        self.packets = 0
        self.listening = False
        self.listen_error = None
        self.last_rain_start = None
        self._alert_last = {}
        self.raw_strikes_seen = 0
        from .push import Pusher
        self.pusher = Pusher(config)
        from .lightning import CloudLightning
        from .cloudsync import CloudSync
        from .nws import NWSAlerts
        self.lightning = CloudLightning(self)
        self.sync = CloudSync(self)
        self.nws = NWSAlerts(self)
        self.wddata = None
        self._stop = threading.Event()

    # ------------------------------------------------------------ threads --
    def start(self):
        for target in (self._udp_loop, self._forecast_loop, self._housekeeping_loop):
            threading.Thread(target=target, daemon=True, name=target.__name__).start()
        self.lightning.start()
        self.sync.start()
        self.nws.start()

    def stop(self):
        self._stop.set()

    def _udp_loop(self):
        port = int(self.cfg["network"]["udp_port"])
        bind = self.cfg["network"]["bind_address"]
        while not self._stop.is_set():
            try:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.bind((bind, port))
                sock.settimeout(2.0)
                self.listening, self.listen_error = True, None
                log.info("Listening for Tempest UDP on %s:%s", bind, port)
                while not self._stop.is_set():
                    try:
                        data, _addr = sock.recvfrom(4096)
                    except socket.timeout:
                        continue
                    self.handle_packet(data)
            except OSError as e:
                self.listening, self.listen_error = False, str(e)
                log.error("UDP listener error: %s (retrying in 10s)", e)
                time.sleep(10)

    def handle_packet(self, data):
        try:
            msg = json.loads(data.decode("utf-8", "replace"))
        except ValueError:
            return
        events = wx.decode(msg)
        if not events:
            return
        self.packets += 1
        self.last_packet = time.time()
        for ev in events:
            k = ev["kind"]
            if k == "obs":
                if self.lightning.active():
                    # raw sensor strikes are unvalidated; cloud values fill these in
                    ev["raw_strikes"] = ev.get("strike_count")
                    ev["strike_count"], ev["strike_dist"] = 0, None
                self.store.add_obs(ev)
                snap = self.snapshot()
                self.hub.publish("obs", snap)
                self.check_alerts(snap)
            elif k == "wind":
                self.wind = ev
                self.hub.publish("wind", self.wind_display(ev))
            elif k == "strike":
                self.raw_strikes_seen += 1
                if self.lightning.active():
                    continue          # validated strikes come from the cloud
                self.store.add_strike(ev)
                self.store.add_event(ev["time"], "strike",
                                     f"{ev['distance']} km, energy {ev['energy']}")
                self.hub.publish("strike", self.strike_display(ev))
                self.check_strike_alert(ev)
            elif k == "rain_start":
                self.last_rain_start = ev["time"]
                self.store.add_event(ev["time"], "rain_start", "Rain started")
                self.hub.publish("rain_start", {"time": ev["time"]})
            elif k == "device_status":
                self.device = ev
                self.hub.publish("status", self.status())
            elif k == "hub_status":
                self.hub_status = ev
                self.hub.publish("status", self.status())

    def _forecast_loop(self):
        while not self._stop.is_set():
            fc = self.cfg["forecast"]
            st = self.cfg["station"]
            if fc.get("enabled") and st.get("station_id") and st.get("api_token"):
                self.refresh_forecast()
            mins = max(5, int(fc.get("refresh_minutes", 15)))
            self._stop.wait(mins * 60)

    def refresh_forecast_async(self):
        threading.Thread(target=self.refresh_forecast, daemon=True).start()

    def refresh_forecast(self):
        if not (self.cfg["station"].get("station_id") and self.cfg["station"].get("api_token")):
            return
        if not self.cfg["station"].get("latitude"):
            self.fetch_station_meta()
        st, u = self.cfg["station"], self.cfg["units"]
        params = {
            "station_id": st["station_id"], "token": st["api_token"],
            "units_temp": u["temp"], "units_wind": u["wind"],
            "units_pressure": "inhg" if u["pressure"] == "inhg" else "mb",
            "units_precip": u["rain"], "units_distance": u["distance"],
        }
        try:
            r = requests.get("https://swd.weatherflow.com/swd/rest/better_forecast",
                             params=params, timeout=20)
            r.raise_for_status()
            self.forecast = r.json()
            self.forecast_error = None
            self.hub.publish("forecast", self.forecast_display())
        except Exception as e:  # network errors, bad token, etc.
            self.forecast_error = str(e).replace(st["api_token"], "***")
            log.warning("Forecast refresh failed: %s", self.forecast_error)

    def fetch_station_meta(self):
        """Fill in latitude/longitude/elevation from the Tempest account if unset."""
        st = self.cfg["station"]
        try:
            r = requests.get(f"https://swd.weatherflow.com/swd/rest/stations/{st['station_id']}",
                             params={"token": st["api_token"]}, timeout=20)
            r.raise_for_status()
            info = (r.json().get("stations") or [{}])[0]
            upd = {}
            if info.get("latitude") is not None:
                upd["latitude"] = info["latitude"]
                upd["longitude"] = info["longitude"]
            elev = (info.get("station_meta") or {}).get("elevation")
            if elev is not None and not st.get("elevation_m"):
                upd["elevation_m"] = round(float(elev), 1)
            if upd:
                self.cfg.update({"station": upd})
                log.info("Station location from Tempest account: %s", upd)
        except Exception as e:
            log.warning("Station info lookup failed: %s", str(e).replace(st["api_token"], "***"))

    def _housekeeping_loop(self):
        while not self._stop.wait(3600):
            try:
                self.store.prune(int(self.cfg["history"].get("keep_days") or 0))
            except Exception as e:
                log.warning("Prune failed: %s", e)

    # ----------------------------------------------------------- snapshot --
    def units(self):
        return self.cfg["units"]

    def snapshot(self):
        """Current conditions, converted to display units. Also the data
        source for website feed templates (raw metric values included)."""
        u = self.units()
        o = self.store.latest_obs()
        if not o:
            return {"has_data": False, "station": self.cfg["station"]["name"],
                    "status": self.status()}
        now = int(time.time())
        elev = float(self.cfg["station"].get("elevation_m") or 0)
        temp = o["temp"]
        rh = o["humidity"]
        slp = wx.sea_level_pressure(o["pressure"], elev, temp)
        dew = wx.dew_point(temp, rh)
        fl = wx.feels_like(temp, rh, o["wind_avg"])

        # pressure trend over 3 hours
        past = self.store.obs_near(o["time"] - 3 * 3600)
        trend_mb, trend = None, "Steady"
        if past and past["pressure"] is not None:
            trend_mb = o["pressure"] - past["pressure"]
            trend = "Rising" if trend_mb > 1.0 else "Falling" if trend_mb < -1.0 else "Steady"

        midnight = local_midnight()
        rain_today = self.store.rain_between(midnight)
        rain_yday = self.store.rain_between(local_midnight(days_ago=1), midnight)
        rain_rate = self.store.rain_rate_mmhr()
        import datetime as dt
        today = dt.date.today()
        month_start = int(dt.datetime(today.year, today.month, 1).timestamp())
        year_start = int(dt.datetime(today.year, 1, 1).timestamp())
        rain_month = self.store.rain_between(month_start)
        rain_year = self.store.rain_between(year_start)
        rain_24h = self.store.rain_between(now - 86400)

        today_ext = self.store.extremes(midnight)
        strikes_1h = self.store.strikes_since(now - 3600)
        strikes_3h = self.store.strikes_since(now - 3 * 3600)
        last_strike = strikes_3h[0] if strikes_3h else None
        if not last_strike:  # fall back to strike info carried in observations
            r = self.store._q("SELECT time, strike_dist AS distance FROM obs "
                              "WHERE strike_count > 0 AND time >= ? ORDER BY time DESC LIMIT 1",
                              (now - 3 * 3600,))
            last_strike = r[0] if r else None
        cl = self.lightning.summary if self.lightning.active() else None
        strikes_1h_n = cl["count_1h"] if cl else max(len(strikes_1h), int(self.store._q(
            "SELECT COALESCE(SUM(strike_count),0) n FROM obs WHERE time >= ?", (now - 3600,))[0]["n"]))
        strikes_3h_n = cl["count_3h"] if cl else max(len(strikes_3h), int(self.store._q(
            "SELECT COALESCE(SUM(strike_count),0) n FROM obs WHERE time >= ?", (now - 3 * 3600,))[0]["n"]))

        tu, wu, pu, ru, du = u["temp"], u["wind"], u["pressure"], u["rain"], u["distance"]
        pdp = wx.DECIMALS["pressure"][pu]
        rdp = wx.DECIMALS["rain"][ru]

        T = lambda v: wx.rnd(wx.conv_temp(v, tu), 1)
        W = lambda v: wx.rnd(wx.conv_wind(v, wu), 1)
        P = lambda v: wx.rnd(wx.conv_pressure(v, pu), pdp)
        R = lambda v: wx.rnd(wx.conv_rain(v, ru), rdp)
        D = lambda v: wx.rnd(wx.conv_dist(v, du), 1)

        return {
            "has_data": True,
            "station": self.cfg["station"]["name"],
            "time": o["time"],
            "age_seconds": now - o["time"],
            "units": {k: wx.UNIT_LABELS[k][v] for k, v in u.items()},
            "temp": T(temp),
            "feels_like": T(fl),
            "dew_point": T(dew),
            "humidity": wx.rnd(rh, 0),
            "pressure": P(slp),
            "station_pressure": P(o["pressure"]),
            "pressure_trend": trend,
            "pressure_change_3h": P(trend_mb) if pu != "inhg" else wx.rnd(
                wx.conv_pressure(trend_mb, pu), 3),
            "wind_avg": W(o["wind_avg"]),
            "wind_gust": W(o["wind_gust"]),
            "wind_lull": W(o["wind_lull"]),
            "wind_dir": wx.rnd(o["wind_dir"], 0),
            "wind_compass": wx.compass(o["wind_dir"]),
            "beaufort": wx.beaufort(o["wind_avg"]),
            "uv": wx.rnd(o["uv"], 1),
            "uv_category": wx.uv_category(o["uv"]),
            "solar": wx.rnd(o["solar"], 0),
            "lux": wx.rnd(o["lux"], 0),
            "rain_rate": R(rain_rate),
            "rain_intensity": wx.rain_intensity(rain_rate),
            "rain_today": R(rain_today),
            "rain_yesterday": R(rain_yday),
            "rain_24h": R(rain_24h),
            "rain_month": R(rain_month),
            "rain_year": R(rain_year),
            "precip_type": wx.PRECIP_TYPES.get(o["precip_type"], ""),
            "strikes_1h": strikes_1h_n,
            "strikes_3h": strikes_3h_n,
            "strikes_today": int(today_ext["strikes"] or 0),
            "last_strike_distance": D(last_strike["distance"]) if last_strike else None,
            "last_strike_time": last_strike["time"] if last_strike else None,
            "today": {
                "temp_high": T(today_ext["tmax"]), "temp_high_time": today_ext.get("tmax_time"),
                "temp_low": T(today_ext["tmin"]), "temp_low_time": today_ext.get("tmin_time"),
                "humidity_high": wx.rnd(today_ext["hmax"], 0),
                "humidity_low": wx.rnd(today_ext["hmin"], 0),
                "pressure_high": P(wx.sea_level_pressure(today_ext["pmax"], elev)),
                "pressure_low": P(wx.sea_level_pressure(today_ext["pmin"], elev)),
                "gust_high": W(today_ext["gust"]), "gust_high_time": today_ext.get("gust_time"),
                "uv_high": wx.rnd(today_ext["uv"], 1),
                "solar_high": wx.rnd(today_ext["solar"], 0),
            },
            "battery": wx.rnd(o["battery"], 2),
            "status": self.status(),
            "metric": {   # raw metric values for feeds
                "temp_c": temp, "humidity": rh, "dew_point_c": dew, "feels_like_c": fl,
                "pressure_slp_mb": slp, "pressure_station_mb": o["pressure"],
                "pressure_change_3h_mb": trend_mb,
                "wind_avg_ms": o["wind_avg"], "wind_gust_ms": o["wind_gust"],
                "wind_lull_ms": o["wind_lull"], "wind_dir": o["wind_dir"],
                "rain_rate_mmhr": rain_rate, "rain_today_mm": rain_today,
                "rain_yesterday_mm": rain_yday, "rain_month_mm": rain_month,
                "rain_year_mm": rain_year, "rain_24h_mm": rain_24h, "rain_1h_mm": self.store.rain_between(now - 3600),
                "temp_high_c": today_ext["tmax"], "temp_low_c": today_ext["tmin"],
                "gust_high_ms": today_ext["gust"],
                "uv": o["uv"], "solar": o["solar"], "lux": o["lux"],
            },
        }

    def wind_display(self, ev):
        u = self.units()["wind"]
        return {"time": ev["time"], "speed": wx.rnd(wx.conv_wind(ev["speed"], u), 1),
                "dir": ev["dir"], "compass": wx.compass(ev["dir"]) if ev["speed"] else "Calm"}

    def strike_display(self, ev):
        u = self.units()["distance"]
        return {"time": ev["time"], "distance": wx.rnd(wx.conv_dist(ev["distance"], u), 1),
                "energy": ev["energy"]}

    def status(self):
        now = time.time()
        d, h = self.device, self.hub_status
        return {
            "listening": self.listening,
            "listen_error": self.listen_error,
            "packets": self.packets,
            "last_packet_age": None if not self.last_packet else int(now - self.last_packet),
            "online": bool(self.last_packet and now - self.last_packet < 180),
            "station_serial": d.get("serial"),
            "station_voltage": d.get("voltage"),
            "station_rssi": d.get("rssi"),
            "station_uptime": d.get("uptime"),
            "station_firmware": d.get("firmware"),
            "sensor_problems": d.get("sensor_problems", []),
            "hub_serial": h.get("serial"),
            "hub_rssi": h.get("rssi"),
            "hub_firmware": h.get("firmware"),
            "hub_uptime": h.get("uptime"),
            "forecast_error": self.forecast_error,
            "lightning_source": "Tempest cloud (validated)" if self.lightning.active() else "Local sensor (raw, unfiltered)",
            "lightning_error": self.lightning.error,
            "raw_strikes_seen": self.raw_strikes_seen,
        }

    def forecast_display(self):
        f = self.forecast
        if not f:
            return None
        daily = (f.get("forecast") or {}).get("daily") or []
        hourly = (f.get("forecast") or {}).get("hourly") or []
        cc = f.get("current_conditions") or {}
        return {
            "conditions": cc.get("conditions"),
            "icon": cc.get("icon"),
            "daily": [{
                "time": d.get("day_start_local"),
                "conditions": d.get("conditions"), "icon": d.get("icon"),
                "high": d.get("air_temp_high"), "low": d.get("air_temp_low"),
                "precip_probability": d.get("precip_probability"),
                "precip_type": d.get("precip_type"),
                "sunrise": d.get("sunrise"), "sunset": d.get("sunset"),
            } for d in daily[:10]],
            "hourly": [{
                "time": h.get("time"), "conditions": h.get("conditions"),
                "icon": h.get("icon"), "temp": h.get("air_temperature", h.get("air_temp")),
                "precip_probability": h.get("precip_probability"),
                "wind_avg": h.get("wind_avg"), "wind_dir": h.get("wind_direction_cardinal"),
                "feels_like": h.get("feels_like"),
            } for h in hourly[:24]],
        }

    # ------------------------------------------------------------- alerts --
    def _alert(self, key, title, message, category="alert", cooldown=True, push=True):
        a = self.cfg["alerts"]
        if not a.get("enabled") and category == "alert":
            return
        now = time.time()
        if cooldown and now - self._alert_last.get(key, 0) < int(a.get("cooldown_minutes", 30)) * 60:
            return
        self._alert_last[key] = now
        self.store.add_event(now, "alert", f"{title}: {message}")
        self.hub.publish("alert", {"title": title, "message": message, "time": int(now),
                                   "category": category})
        if a.get("desktop_notifications"):
            notify(title, message)
        if push:
            self.pusher.send(f"{self.cfg['station']['name']}: {title}", message, category)

    def check_alerts(self, s):
        a, u = self.cfg["alerts"], s["units"]
        def num(k):
            try:
                return float(a.get(k))
            except (TypeError, ValueError):
                return None
        gust, tb, ta, rr = num("gust_over"), num("temp_below"), num("temp_above"), num("rain_rate_over")
        if gust is not None and s["wind_gust"] is not None and s["wind_gust"] >= gust:
            self._alert("gust", "High wind", f"Gust {s['wind_gust']} {u['wind']} from {s['wind_compass']}")
        if tb is not None and s["temp"] is not None and s["temp"] <= tb:
            self._alert("cold", "Low temperature", f"Temperature {s['temp']}{u['temp']}")
        if ta is not None and s["temp"] is not None and s["temp"] >= ta:
            self._alert("heat", "High temperature", f"Temperature {s['temp']}{u['temp']}")
        if rr is not None and s["rain_rate"] is not None and s["rain_rate"] >= rr:
            self._alert("rain", "Heavy rain", f"Rain rate {s['rain_rate']} {u['rain']}/hr")

    def check_strike_alert(self, ev):
        a = self.cfg["alerts"]
        du = self.units()["distance"]
        try:
            limit = float(a.get("lightning_within"))
        except (TypeError, ValueError):
            return
        dist = wx.conv_dist(ev["distance"], du)
        if dist is not None and dist <= limit:
            self._alert("lightning", "Lightning nearby",
                        f"Strike detected {dist:.0f} {wx.UNIT_LABELS['distance'][du]} away")


def notify(title, message):
    """Windows toast notification if available; silently ignored otherwise."""
    try:
        from plyer import notification
        notification.notify(title=title, message=message,
                            app_name="Tempest Console", timeout=10)
    except Exception as e:
        log.info("Notification (%s): %s - %s", e.__class__.__name__, title, message)
