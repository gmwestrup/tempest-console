"""Filtered lightning from the Tempest cloud.

The hub's local UDP data is the raw sensor output, which includes false strikes
from electrical interference (furnace igniters, appliances, LED drivers...).
WeatherFlow validates every strike on their servers and drops the false ones,
so when a Station ID + token are configured, lightning comes from the cloud:

  * every 2 minutes: station observation -> strikes last 1 h / 3 h, last strike
    time and distance (new strikes are logged and can raise an alert)
  * every 10 minutes: the device's 1-minute history for the last 3 hours ->
    replaces strike count/distance in the local database with validated values
  * once, on first run: the same clean-up for all data recorded so far
"""
import datetime as dt
import logging
import threading
import time

import requests

log = logging.getLogger("tempest.lightning")
API = "https://swd.weatherflow.com/swd/rest"


class CloudLightning:
    def __init__(self, engine):
        self.engine = engine
        self.summary = None          # latest validated summary from the cloud
        self.error = None
        self._last_epoch = None
        self._stop = threading.Event()

    # -------------------------------------------------------------- config --
    def active(self):
        st = self.engine.cfg["station"]
        src = self.engine.cfg.data.get("lightning", {}).get("source", "cloud")
        return src == "cloud" and bool(st.get("station_id") and st.get("api_token"))

    def _get(self, path, **params):
        params["token"] = self.engine.cfg["station"]["api_token"]
        r = requests.get(f"{API}/{path}", params=params, timeout=30)
        r.raise_for_status()
        return r.json()

    def device_id(self):
        st = self.engine.cfg["station"]
        if st.get("device_id"):
            return st["device_id"]
        data = self._get(f"stations/{st['station_id']}")
        for dev in (data.get("stations") or [{}])[0].get("devices", []):
            if dev.get("device_type") == "ST":
                self.engine.cfg.update({"station": {"device_id": dev["device_id"]}})
                return dev["device_id"]
        raise RuntimeError("No Tempest (ST) device found on this station")

    # ---------------------------------------------------------------- loop --
    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="cloud-lightning").start()

    def _loop(self):
        last_reconcile = 0
        while not self._stop.wait(5):
            if not self.active():
                self.summary = None
                self._stop.wait(55)
                continue
            try:
                self.refresh_summary()
                if not self.engine.cfg.data.get("lightning", {}).get("cleaned"):
                    first = self.engine.store.first_time() or time.time()
                    self.reconcile(max(first, time.time() - 60 * 86400), time.time())
                    self.engine.cfg.update({"lightning": {"cleaned": True}})
                    last_reconcile = time.time()
                elif time.time() - last_reconcile >= 600:
                    self.reconcile(time.time() - 3 * 3600, time.time())
                    last_reconcile = time.time()
                self.error = None
            except Exception as e:
                self.error = str(e).replace(self.engine.cfg["station"].get("api_token") or "\0", "***")
                log.warning("Cloud lightning update failed: %s", self.error)
            self._stop.wait(115)

    def refresh_summary(self):
        st = self.engine.cfg["station"]
        data = self._get(f"observations/station/{st['station_id']}")
        ob = (data.get("obs") or [{}])[0]
        self.summary = {
            "count_1h": ob.get("lightning_strike_count_last_1hr") or 0,
            "count_3h": ob.get("lightning_strike_count_last_3hr") or 0,
            "last_distance_km": ob.get("lightning_strike_last_distance"),
            "last_epoch": ob.get("lightning_strike_last_epoch"),
            "updated": int(time.time()),
        }
        ep = self.summary["last_epoch"]
        if ep and self._last_epoch is not None and ep > self._last_epoch:
            ev = {"time": ep, "distance": self.summary["last_distance_km"], "energy": None}
            self.engine.store.add_strike(ev)
            self.engine.store.add_event(ep, "strike", f"{ev['distance']} km (validated)")
            self.engine.hub.publish("strike", self.engine.strike_display(ev))
            self.engine.check_strike_alert(ev)
        if ep:
            self._last_epoch = max(ep, self._last_epoch or 0)

    def reconcile(self, start, end):
        """Overwrite strike count/distance in the local database with the
        cloud's validated values between start and end (epoch seconds)."""
        dev = self.device_id()
        store = self.engine.store
        t = int(start)
        first_day = dt.date.fromtimestamp(t)
        while t < end:
            chunk_end = min(int(end), t + 86400)
            data = self._get(f"observations/device/{dev}", time_start=t, time_end=chunk_end)
            cloud = {}
            for ob in data.get("obs") or []:
                if len(ob) > 15 and ob[0]:
                    cloud[int(ob[0]) // 60] = (ob[15] or 0, ob[14] if ob[15] else None)
            store.replace_lightning(t, chunk_end, cloud)
            t = chunk_end
            time.sleep(0.7)
        pub = getattr(self.engine, "wddata", None)
        if pub is not None:
            pub.invalidate(first_day)
        log.info("Lightning reconciled with Tempest cloud from %s", first_day)
