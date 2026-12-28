"""Builds the Weather Display file set and uploads it by FTP on three schedules:

  realtime  (every 15-60 s)   clientraw.txt
  standard  (every 5+ min)    testtags.php, clientrawhour.txt, clientrawdaily.txt,
                              curr24hourgraph.gif, curr72hourgraph.gif, monthtodate.gif,
                              dailynoaareport.htm, noaahtm1.txt, dailynoaareportMYYYY.htm, dailyreport.htm
  daily     (just after midnight)  YYYYMMDD.gif for yesterday, <Month><YYYY>.htm,
                              dailynoaareportMMYYYY.htm for yesterday's month

Every file is also written to a local folder (default %APPDATA%\\TempestConsole\\website)
so you can see exactly what was sent.
"""
import calendar
import datetime as dt
import logging
import os
import threading
import time

from ..feeds import upload_ftp_many
from . import graphs, reports
from .clientraw import ClientRaw
from .data import WDData

log = logging.getLogger("tempest.wd")

DEFAULTS = {
    "enabled": False,
    "station_name": "",          # clientraw field 32, e.g. "Springfield, IL"
    "noaa_name": "", "noaa_city": "", "noaa_state": "",
    "realtime_seconds": 30,      # clientraw.txt (15-60)
    "standard_minutes": 5,       # everything else (5+)
    "transport": {"type": "ftp", "host": "", "port": 21, "username": "", "password": "",
                  "remote_dir": "", "passive": True, "tls": False},
    "upload_hour_files": True,   # clientrawhour/daily
    "upload_graphs": True,
    "upload_reports": True,
    "testtags_template": "testtags.txt",   # in the data folder's wd_templates
}


class Publisher:
    def __init__(self, engine, out_dir, template_dir):
        self.engine = engine
        self.data = WDData(engine)
        self.cr = ClientRaw(self.data)
        self.out_dir = out_dir
        self.template_dir = template_dir
        os.makedirs(out_dir, exist_ok=True)
        os.makedirs(template_dir, exist_ok=True)
        self.state = {"realtime": {}, "standard": {}, "daily": {}}
        self._last_daily_date = None
        self._stop = threading.Event()
        from .testtags import TestTags
        self.testtags = TestTags(self)

    @property
    def cfg(self):
        wd = self.engine.cfg.data.setdefault("wd", {})
        for k, v in DEFAULTS.items():
            wd.setdefault(k, v)
        return wd

    # ----------------------------------------------------------- builders --
    def realtime_files(self):
        s = self.cr.build()
        return [("clientraw.txt", s.encode("latin-1"))] if s else []

    def standard_files(self):
        c, cfg = self.cfg, self.engine.cfg
        today = dt.date.today()
        files = []
        if self.testtags.available():
            txt = self.testtags.render()
            if txt:
                files.append(("testtags.php", txt.encode("latin-1", "replace")))
        if c.get("upload_hour_files", True):
            for name, fn in (("clientrawhour.txt", self.cr.build_hour),
                             ("clientrawdaily.txt", self.cr.build_daily)):
                s = fn()
                if s:
                    files.append((name, s.encode("latin-1")))
        if c.get("upload_graphs", True):
            files.append(("curr24hourgraph.gif", graphs.rolling_graph(cfg, self.data, 24)))
            files.append(("curr48hourgraph.gif", graphs.rolling_graph(cfg, self.data, 48)))
            files.append(("curr72hourgraph.gif", graphs.rolling_graph(cfg, self.data, 72)))
            files.append(("monthtodate.gif", graphs.month_graph(cfg, self.data, today.year, today.month)))
        if c.get("upload_reports", True):
            noaa = reports.noaa_month_htm(cfg, self.data, today.year, today.month).encode("latin-1", "replace")
            files.append(("dailynoaareport.htm", noaa))
            files.append((f"dailynoaareport{today.month}{today.year}.htm", noaa))
            files.append(("dailyreport.htm", reports.daily_table_htm(cfg, self.data, today.year, today.month)
                          .encode("latin-1", "replace")))
            files.append(("noaahtm1.txt", reports.noaa_month_text(cfg, self.data, today.year, today.month)
                          .encode("latin-1", "replace")))
        return files

    def daily_files(self, day=None):
        """Files for a finished day (default: yesterday)."""
        cfg = self.engine.cfg
        day = day or (dt.date.today() - dt.timedelta(days=1))
        files = []
        if self.cfg.get("upload_graphs", True):
            g = graphs.day_graph(cfg, self.data, day)
            files.append((day.strftime("%Y%m%d") + ".gif", g))
            files.append(("yesterdaygraph.gif", g))
        if self.cfg.get("upload_reports", True):
            mname = calendar.month_name[day.month]
            files.append((f"{mname}{day.year}.htm",
                          reports.month_report_htm(cfg, self.data, day.year, day.month)
                          .encode("latin-1", "replace")))
            files.append((f"dailynoaareport{day.month}{day.year}.htm",
                          reports.noaa_month_htm(cfg, self.data, day.year, day.month)
                          .encode("latin-1", "replace")))
        return files

    # ------------------------------------------------------------- upload --
    def publish(self, kind, files):
        st = self.state[kind]
        st["last_run"] = int(time.time())
        if not files:
            st["last_error"] = "No station data yet"
            return False, st["last_error"]
        for name, data in files:
            with open(os.path.join(self.out_dir, name), "wb") as f:
                f.write(data)
        t = self.cfg.get("transport") or {}
        try:
            if self.cfg.get("enabled") and t.get("host"):
                upload_ftp_many(t, files)
                msg = f"Uploaded {len(files)} file(s)"
            else:
                msg = f"Saved {len(files)} file(s) locally (upload off)"
            st.update(last_ok=int(time.time()), last_error=None, files=[n for n, _ in files])
            return True, msg
        except Exception as e:
            st["last_error"] = str(e)
            log.warning("Website upload (%s) failed: %s", kind, e)
            self.engine.store.add_event(time.time(), "feed_error", f"Website {kind}: {e}")
            return False, str(e)

    def run(self, kind):
        try:
            files = {"realtime": self.realtime_files, "standard": self.standard_files,
                     "daily": self.daily_files}[kind]()
        except Exception as e:
            log.exception("Building %s files failed", kind)
            self.state[kind]["last_error"] = f"Build failed: {e}"
            return False, str(e)
        return self.publish(kind, files)

    # ------------------------------------------------------------ schedule --
    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="wd-publisher").start()

    def _loop(self):
        while not self._stop.wait(5):
            if not self.engine.store.latest_obs():
                continue
            c, now = self.cfg, time.time()
            rt = min(60, max(15, int(c.get("realtime_seconds") or 30)))
            sd = max(5, int(c.get("standard_minutes") or 5)) * 60
            if now - self.state["realtime"].get("last_run", 0) >= rt:
                self.run("realtime")
            if now - self.state["standard"].get("last_run", 0) >= sd:
                self.run("standard")
            today = dt.date.today()
            if self._last_daily_date is None:
                self._last_daily_date = today
            elif today != self._last_daily_date and dt.datetime.now().minute >= 2:
                self._last_daily_date = today
                self.run("daily")
