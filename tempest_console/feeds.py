"""Website data feeds: render a template file from current conditions and
upload it by FTP (or FTPS) on a schedule of 5 minutes or more.

Template tags look like {{temp}} or {{metric.temp_c:.1f}} or {{time:%H:%M}}.
  - Any key from the live snapshot can be used (see /api/tags for the list).
  - After the colon, give a Python format spec (".1f", "03.0f") or, for
    time/date values, a strftime pattern ("%Y-%m-%d %H:%M").
  - Missing values render as the feed's "missing" text (default "--").
"""
import datetime as dt
import ftplib
import io
import logging
import os
import re
import threading
import time

log = logging.getLogger("tempest.feeds")

MIN_INTERVAL = 300  # 5 minutes

SAMPLE_TEMPLATE = """station={{station}}
updated={{time:%Y-%m-%d %H:%M:%S}}
temp={{temp}}
feels_like={{feels_like}}
humidity={{humidity}}
dew_point={{dew_point}}
pressure={{pressure}}
pressure_trend={{pressure_trend}}
wind_avg={{wind_avg}}
wind_gust={{wind_gust}}
wind_dir={{wind_dir}}
wind_compass={{wind_compass}}
rain_today={{rain_today}}
rain_rate={{rain_rate}}
uv={{uv}}
solar={{solar}}
temp_high={{today.temp_high}}
temp_low={{today.temp_low}}
strikes_today={{strikes_today}}
"""
TAG = re.compile(r"\{\{\s*([A-Za-z0-9_\.]+)\s*(?::([^}]*))?\}\}")
TIME_KEYS = {"time", "now", "last_strike_time", "today.temp_high_time",
             "today.temp_low_time", "today.gust_high_time"}


def flatten(d, prefix=""):
    out = {}
    for k, v in d.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        elif not isinstance(v, list):
            out[key] = v
    return out


def render(template, snapshot, missing="--"):
    values = flatten(snapshot)
    values["now"] = int(time.time())

    def sub(m):
        key, fmt = m.group(1), m.group(2)
        v = values.get(key)
        if v is None:
            return missing
        if key in TIME_KEYS or key.endswith("_time"):
            ts = dt.datetime.fromtimestamp(v)
            return ts.strftime(fmt or "%Y-%m-%d %H:%M:%S")
        if fmt:
            try:
                return format(v, fmt)
            except (ValueError, TypeError):
                return str(v)
        return str(v)

    return TAG.sub(sub, template)


def upload_ftp(transport, filename, content_bytes):
    upload_ftp_many(transport, [(filename, content_bytes)])


def upload_ftp_many(transport, files):
    """Upload [(remote_name, bytes), ...] in one FTP session."""
    host = transport["host"]
    port = int(transport.get("port") or 21)
    use_tls = bool(transport.get("tls"))
    ftp = ftplib.FTP_TLS() if use_tls else ftplib.FTP()
    ftp.connect(host, port, timeout=30)
    ftp.login(transport.get("username", ""), transport.get("password", ""))
    if use_tls:
        ftp.prot_p()
    ftp.set_pasv(transport.get("passive", True))
    try:
        remote_dir = transport.get("remote_dir") or ""
        if remote_dir:
            ftp.cwd(remote_dir)
        for filename, content_bytes in files:
            # upload under a temp name, then rename, so the site never reads half a file
            tmp = filename + ".tmp"
            ftp.storbinary(f"STOR {tmp}", io.BytesIO(content_bytes))
            try:
                ftp.delete(filename)
            except ftplib.error_perm:
                pass
            ftp.rename(tmp, filename)
    finally:
        try:
            ftp.quit()
        except Exception:
            ftp.close()


class FeedManager:
    def __init__(self, engine, feeds_dir):
        self.engine = engine
        self.feeds_dir = feeds_dir
        os.makedirs(feeds_dir, exist_ok=True)
        sample = os.path.join(feeds_dir, "sample_feed.txt")
        if not os.path.exists(sample):
            with open(sample, "w", encoding="utf-8") as f:
                f.write(SAMPLE_TEMPLATE)
        self.state = {}       # feed name -> {"last_run", "last_ok", "last_error"}
        self._stop = threading.Event()

    def feeds(self):
        return self.engine.cfg["feeds"]

    def template_path(self, feed):
        t = feed.get("template", "")
        return t if os.path.isabs(t) else os.path.join(self.feeds_dir, t)

    def build(self, feed):
        with open(self.template_path(feed), "r", encoding="utf-8") as f:
            tpl = f.read()
        return render(tpl, self.engine.snapshot(), feed.get("missing", "--"))

    def run_feed(self, feed):
        name = feed.get("name", "feed")
        st = self.state.setdefault(name, {})
        st["last_run"] = int(time.time())
        try:
            snap = self.engine.snapshot()
            if not snap.get("has_data"):
                raise RuntimeError("No station data yet")
            text = self.build(feed)
            data = text.encode(feed.get("encoding", "utf-8"))
            # always keep a local copy for checking
            with open(os.path.join(self.feeds_dir, "last_" + feed["output_name"]), "wb") as f:
                f.write(data)
            t = feed.get("transport") or {}
            if t.get("type", "ftp") == "ftp" and t.get("host"):
                upload_ftp(t, feed["output_name"], data)
            st["last_ok"] = int(time.time())
            st["last_error"] = None
            log.info("Feed '%s' uploaded (%d bytes)", name, len(data))
            return True, f"Uploaded {len(data)} bytes"
        except Exception as e:
            st["last_error"] = str(e)
            log.warning("Feed '%s' failed: %s", name, e)
            self.engine.store.add_event(time.time(), "feed_error", f"{name}: {e}")
            return False, str(e)

    def start(self):
        threading.Thread(target=self._loop, daemon=True, name="feeds").start()

    def _loop(self):
        while not self._stop.wait(15):
            now = time.time()
            for feed in self.feeds():
                if not feed.get("enabled"):
                    continue
                interval = max(MIN_INTERVAL, int(feed.get("interval_seconds") or MIN_INTERVAL))
                last = self.state.get(feed.get("name"), {}).get("last_run", 0)
                if now - last >= interval:
                    self.run_feed(feed)
