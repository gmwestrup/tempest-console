"""Automatic history from the Tempest cloud.

Two jobs, both only *fill missing minutes* and never overwrite or double-count
what the local listener recorded:

  catch-up  every 15 minutes, looks at the last 7 days for gaps longer than
            5 minutes (the PC was off, Wi-Fi dropped, a Windows update) and
            fills them from the cloud.
  backfill  walks backwards one day at a time, from the oldest reading on
            this PC to the day the station was registered (or the "Keep
            history" limit), so the archive covers the station's whole life.
            Progress is saved, so it resumes after a restart.

Needs Station ID + token. Settings → Import history → "Automatically fill
history from the Tempest cloud" turns it off. Idea from StormDesk (MIT,
github.com/d4vid87/stormdesk); written fresh for this app.
"""
import datetime as dt
import logging
import threading
import time

import requests

from .importer import cloud_rows

log = logging.getLogger("tempest.sync")
API = "https://swd.weatherflow.com/swd/rest"
DAY = 86400
GAP = 300               # a gap is > 5 minutes without a reading
LOOKBACK = 7 * DAY      # how far back catch-up looks for gaps
CATCHUP_EVERY = 900
BACKFILL_PAUSE = 3      # seconds between backfill requests (API rate limit is 100/min)


class CloudSync:
    def __init__(self, engine):
        self.engine = engine
        self.store = engine.store
        self.error = None
        self.last_catchup = None
        self.filled_recent = 0
        self.filled_backfill = 0
        self._empty = set()      # gaps the cloud had nothing for (don't re-ask every cycle)
        self._stop = threading.Event()

    # ------------------------------------------------------------ config --
    def active(self):
        st = self.engine.cfg["station"]
        return bool(self.engine.cfg["history"].get("auto_sync", True)
                    and st.get("station_id") and st.get("api_token"))

    def _get(self, path, **params):
        params["token"] = self.engine.cfg["station"]["api_token"]
        r = requests.get(f"{API}/{path}", params=params, timeout=60)
        if r.status_code == 429:
            raise RuntimeError("Tempest API rate limit - will retry")
        r.raise_for_status()
        return r.json()

    def station_created(self):
        v = self.store.meta_get("station_created")
        if v:
            return int(v)
        data = self._get(f"stations/{self.engine.cfg['station']['station_id']}")
        created = int((data.get("stations") or [{}])[0].get("created_epoch") or 0)
        if created:
            self.store.meta_set("station_created", created)
        return created

    def fetch(self, start, end):
        """Cloud rows for [start, end), in chunks of at most one day."""
        dev = self.engine.lightning.device_id()
        rows, t = [], int(start)
        while t < end:
            e = min(int(end), t + DAY)
            rows += cloud_rows(self._get(f"observations/device/{dev}", time_start=t, time_end=e - 1))
            t = e
        return rows

    def _invalidate(self, start, end):
        wd = getattr(self.engine, "wddata", None)
        if wd is not None:
            wd.invalidate_range(dt.date.fromtimestamp(start), dt.date.fromtimestamp(end))

    # ---------------------------------------------------------- catch-up --
    def gaps(self, now=None):
        now = int(now or time.time())
        first = self.store.first_time()
        if not first:
            return []
        start = max(first, now - LOOKBACK)
        times = self.store.times_between(start, now + 60)
        out, prev = [], start
        for t in times + [now]:
            if t - prev > GAP:
                out.append((prev + 30, t - 30))
            prev = t
        return out

    def catch_up(self, now=None):
        added = 0
        for a, b in self.gaps(now)[-20:]:            # newest gaps matter most
            if (a, b) in self._empty:
                continue
            rows = self.fetch(a, b)
            n = self.store.merge_obs(rows, replace=False)
            if n:
                self._invalidate(a, b)
                added += n
            elif b < time.time() - 2 * 3600:          # cloud has nothing and never will
                self._empty.add((a, b))
            time.sleep(0.5)
        self.filled_recent += added
        self.last_catchup = int(time.time())
        if added:
            log.info("History catch-up: filled %d missing minutes from the Tempest cloud", added)
        return added

    # ---------------------------------------------------------- backfill --
    def backfill_limit(self):
        limit = self.station_created()
        keep = int(self.engine.cfg["history"].get("keep_days") or 0)
        if keep:
            limit = max(limit, int(time.time()) - keep * DAY)
        return limit

    def backfill_step(self):
        """Fill one more day backwards. Returns False when finished."""
        if self.store.meta_get("backfill_done"):
            return False
        limit = self.backfill_limit()
        cursor = int(self.store.meta_get("backfill_cursor") or 0)
        if not cursor:
            cursor = int(self.store.first_time() or time.time())
        if not limit or cursor <= limit:
            self.store.meta_set("backfill_done", 1)
            log.info("History backfill complete")
            return False
        start = max(limit, cursor - DAY)
        n = self.store.merge_obs(self.fetch(start, cursor), replace=False)
        if n:
            self._invalidate(start, cursor)
            self.filled_backfill += n
        self.store.meta_set("backfill_cursor", start)
        return True

    # -------------------------------------------------------------- loop --
    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="cloud-sync").start()

    def _loop(self):
        self._stop.wait(20)          # let the listener and lightning start first
        last_catchup = 0
        while not self._stop.is_set():
            if not self.active() or not self.store.first_time():
                self._stop.wait(60)
                continue
            try:
                if time.time() - last_catchup >= CATCHUP_EVERY:
                    self.catch_up()
                    last_catchup = time.time()
                more = self.backfill_step()
                self.error = None
                self._stop.wait(BACKFILL_PAUSE if more else 60)
            except Exception as e:
                from .nws import friendly_error
                self.error = friendly_error(e, "Tempest cloud").replace(
                    self.engine.cfg["station"].get("api_token") or "\0", "***")
                log.warning("Cloud history sync: %s", self.error)
                self._stop.wait(300)

    def status(self):
        st = {"active": self.active(), "error": self.error, "last_catchup": self.last_catchup,
              "filled_recent": self.filled_recent, "filled_backfill": self.filled_backfill,
              "backfill_done": bool(self.store.meta_get("backfill_done"))}
        cursor = self.store.meta_get("backfill_cursor")
        created = self.store.meta_get("station_created")
        st["back_to"] = dt.date.fromtimestamp(int(cursor)).isoformat() if cursor else None
        st["station_since"] = dt.date.fromtimestamp(int(created)).isoformat() if created else None
        return st
