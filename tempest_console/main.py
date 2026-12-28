"""Tempest Console entry point.

    TempestConsole.exe              open the app window
    TempestConsole.exe --background run without a window (dashboard in browser)
"""
import argparse
import logging
import logging.handlers
import os
import sys
import threading
import time
import urllib.request
import webbrowser

from .config import Config, app_dir
from .engine import Engine
from .feeds import FeedManager
from .web import create_app
from .wd.publisher import Publisher
from .importer import Importer
from .services import ServiceManager


def setup_logging(folder):
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fh = logging.handlers.RotatingFileHandler(os.path.join(folder, "tempest_console.log"),
                                              maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    fh.setFormatter(fmt)
    root.addHandler(fh)
    if sys.stdout:
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        root.addHandler(sh)


def serve(app, host, port):
    try:
        from waitress import serve as wserve
        wserve(app, host=host, port=port, threads=12, channel_timeout=3600)
    except ImportError:
        app.run(host=host, port=port, threaded=True, use_reloader=False)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Tempest Console")
    ap.add_argument("--background", action="store_true", help="run without opening a window")
    ap.add_argument("--browser", action="store_true", help="open in the default browser instead of an app window")
    args = ap.parse_args(argv)

    folder = app_dir()
    setup_logging(folder)
    cfg = Config()
    port = int(cfg["network"].get("web_port") or 8650)
    url = f"http://127.0.0.1:{port}/"

    if already_running(url):
        # Another copy (e.g. the background one) is collecting data: just show it.
        if args.background:
            return
        open_window(cfg, url, args.browser, keep_alive=False)
        return

    engine = Engine(cfg, os.path.join(folder, "weather.db"))
    feeds = FeedManager(engine, os.path.join(folder, "feeds"))
    publisher = Publisher(engine, os.path.join(folder, "website"), os.path.join(folder, "wd_templates"))
    engine.wddata = publisher.data
    engine.start()
    feeds.start()
    publisher.start()

    importer = Importer(engine, publisher.data)
    services = ServiceManager(engine)
    services.start()
    app = create_app(engine, feeds, publisher, importer, services)
    lan = cfg["network"].get("allow_lan") or os.environ.get("TEMPEST_ALLOW_LAN") == "1"
    host = "0.0.0.0" if lan else "127.0.0.1"
    logging.info("Data folder: %s", folder)
    logging.info("Dashboard: %s", url)

    if args.background:
        serve(app, host, port)
        return

    threading.Thread(target=serve, args=(app, host, port), daemon=True).start()
    time.sleep(0.8)
    open_window(cfg, url, args.browser, keep_alive=True)


def already_running(url):
    try:
        with urllib.request.urlopen(url + "api/status", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def open_window(cfg, url, use_browser, keep_alive):
    if not use_browser:
        try:
            import webview  # pywebview
            webview.create_window(cfg["station"]["name"] + " - Tempest Console", url,
                                  width=1440, height=920, min_size=(900, 600),
                                  background_color="#0d1117")
            webview.start()
            return  # closing the window exits this copy of the app
        except Exception as e:
            logging.warning("App window unavailable (%s); opening browser instead", e)
    webbrowser.open(url)
    if keep_alive:
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
