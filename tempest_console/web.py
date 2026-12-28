"""Local web server: dashboard UI + JSON API + live event stream."""
import calendar
import copy
import datetime as dt
import json
import os
import queue
import time

from flask import Flask, Response, abort, jsonify, render_template, request

from . import wx
from .feeds import MIN_INTERVAL, flatten, render as render_template_text
from .store import local_midnight

MASK = "********"
SECRET_PATHS = [("station", "api_token"), ("push", "ntfy_token"), ("push", "webhook_url")]


def create_app(engine, feeds, publisher=None, importer=None, services=None):
    here = os.path.dirname(__file__)
    app = Flask(__name__, template_folder=os.path.join(here, "templates"),
                static_folder=os.path.join(here, "static"))
    cfg = engine.cfg

    trust_lan = os.environ.get("TEMPEST_TRUST_LAN") == "1"   # Docker: settings from the LAN

    def is_local():
        return trust_lan or request.remote_addr in ("127.0.0.1", "::1")

    def local_only():
        if not is_local():
            abort(403, "Settings can only be changed on this computer.")

    # ---------------------------------------------------------------- pages
    @app.route("/")
    def index():
        from . import __version__
        return render_template("index.html", station=cfg["station"]["name"],
                               is_local=is_local(), version=__version__)

    # ------------------------------------------------------------ live data
    @app.route("/api/current")
    def current():
        snap = engine.snapshot()
        if engine.wind:
            snap["rapid_wind"] = engine.wind_display(engine.wind)
        return jsonify(snap)

    @app.route("/api/stream")
    def stream():
        q = engine.hub.subscribe()

        def gen():
            try:
                yield "retry: 3000\n\n"
                while True:
                    try:
                        msg = q.get(timeout=20)
                        yield f"data: {json.dumps(msg)}\n\n"
                    except queue.Empty:
                        yield ": keep-alive\n\n"
            finally:
                engine.hub.unsubscribe(q)

        return Response(gen(), mimetype="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.route("/api/forecast")
    def forecast():
        return jsonify({"forecast": engine.forecast_display(),
                        "error": engine.forecast_error,
                        "configured": bool(cfg["station"]["station_id"] and cfg["station"]["api_token"])})

    @app.route("/api/status")
    def status():
        return jsonify(engine.status())

    @app.route("/api/nws")
    def nws_alerts():
        return jsonify(engine.nws.display())

    @app.route("/api/sync/status")
    def sync_status():
        return jsonify(engine.sync.status())

    @app.route("/api/push/test", methods=["POST"])
    def push_test():
        local_only()
        p = engine.pusher
        if not p.conf.get("enabled"):
            return jsonify({"ok": False, "message": "Turn on 'Send alerts to my phone' and save first."})
        if not p.channels():
            return jsonify({"ok": False, "message": "Enter an ntfy topic or a webhook URL and save first."})
        res = p.send(f"{cfg['station']['name']}: test alert",
                     "If you can read this, Tempest Console can reach you.", "info", wait=True)
        ok = all(v == "ok" for v in res.values())
        return jsonify({"ok": ok, "message": "; ".join(f"{k}: {v}" for k, v in res.items())})

    @app.route("/api/events")
    def events():
        return jsonify(engine.store.recent_events(100))

    # -------------------------------------------------------------- history
    RANGES = {"6h": (6 * 3600, 300), "24h": (86400, 600), "3d": (3 * 86400, 1800),
              "7d": (7 * 86400, 3600), "30d": (30 * 86400, 3 * 3600),
              "1y": (365 * 86400, 86400)}

    @app.route("/api/history")
    def history():
        rng = request.args.get("range", "24h")
        span, bucket = RANGES.get(rng, RANGES["24h"])
        end = int(time.time()) + 60
        rows = engine.store.series(end - span, end, bucket)
        u = cfg["units"]
        elev = float(cfg["station"].get("elevation_m") or 0)
        out = []
        for r in rows:
            out.append({
                "t": r["t"],
                "temp": wx.rnd(wx.conv_temp(r["temp"], u["temp"]), 1),
                "dew": wx.rnd(wx.conv_temp(wx.dew_point(r["temp"], r["humidity"]), u["temp"]), 1),
                "humidity": wx.rnd(r["humidity"], 0),
                "pressure": wx.rnd(wx.conv_pressure(
                    wx.sea_level_pressure(r["pressure"], elev, r["temp"]), u["pressure"]),
                    wx.DECIMALS["pressure"][u["pressure"]]),
                "wind_avg": wx.rnd(wx.conv_wind(r["wind_avg"], u["wind"]), 1),
                "wind_gust": wx.rnd(wx.conv_wind(r["wind_gust"], u["wind"]), 1),
                "wind_dir": wx.rnd(r["wind_dir"], 0),
                "solar": wx.rnd(r["solar"], 0),
                "uv": wx.rnd(r["uv"], 1),
                "rain": wx.rnd(wx.conv_rain(r["rain"], u["rain"]), 3),
                "strikes": r["strikes"] or 0,
            })
        return jsonify({"range": rng, "bucket": bucket, "rows": out,
                        "units": {k: wx.UNIT_LABELS[k][v] for k, v in u.items()}})

    # -------------------------------------------------------------- reports
    def convert_day(d):
        u = cfg["units"]
        elev = float(cfg["station"].get("elevation_m") or 0)
        return {
            "date": d.get("date"), "n": d["n"],
            "temp_high": wx.rnd(wx.conv_temp(d["tmax"], u["temp"]), 1),
            "temp_high_time": d.get("tmax_time"),
            "temp_low": wx.rnd(wx.conv_temp(d["tmin"], u["temp"]), 1),
            "temp_low_time": d.get("tmin_time"),
            "temp_avg": wx.rnd(wx.conv_temp(d["tavg"], u["temp"]), 1),
            "rain": wx.rnd(wx.conv_rain(d["rain"], u["rain"]), 2),
            "wind_avg": wx.rnd(wx.conv_wind(d["wavg"], u["wind"]), 1),
            "gust": wx.rnd(wx.conv_wind(d["gust"], u["wind"]), 1),
            "gust_time": d.get("gust_time"),
            "pressure_high": wx.rnd(wx.conv_pressure(wx.sea_level_pressure(d["pmax"], elev), u["pressure"]), 2),
            "pressure_low": wx.rnd(wx.conv_pressure(wx.sea_level_pressure(d["pmin"], elev), u["pressure"]), 2),
            "humidity_high": wx.rnd(d["hmax"], 0), "humidity_low": wx.rnd(d["hmin"], 0),
            "uv": wx.rnd(d["uv"], 1), "strikes": int(d["strikes"] or 0),
        }

    @app.route("/api/report/month")
    def report_month():
        today = dt.date.today()
        y = int(request.args.get("year", today.year))
        m = int(request.args.get("month", today.month))
        start = int(dt.datetime(y, m, 1).timestamp())
        last_day = calendar.monthrange(y, m)[1]
        end = int(dt.datetime(y, m, last_day).timestamp())
        days = [convert_day(d) for d in engine.store.daily_summaries(start, end)]
        nxt = dt.datetime(y + (m == 12), m % 12 + 1, 1)
        total = convert_day(engine.store.extremes(start, int(nxt.timestamp())))
        return jsonify({"year": y, "month": m, "days": days, "total": total,
                        "units": {k: wx.UNIT_LABELS[k][v] for k, v in cfg["units"].items()},
                        "first_data": engine.store.first_time()})

    @app.route("/api/report/year")
    def report_year():
        y = int(request.args.get("year", dt.date.today().year))
        months = []
        for m in range(1, 13):
            s = int(dt.datetime(y, m, 1).timestamp())
            e = int(dt.datetime(y + (m == 12), m % 12 + 1, 1).timestamp())
            row = convert_day(engine.store.extremes(s, e))
            row["month"] = m
            months.append(row)
        total = convert_day(engine.store.extremes(
            int(dt.datetime(y, 1, 1).timestamp()), int(dt.datetime(y + 1, 1, 1).timestamp())))
        return jsonify({"year": y, "months": months, "total": total,
                        "units": {k: wx.UNIT_LABELS[k][v] for k, v in cfg["units"].items()}})

    # ------------------------------------------------------------- settings
    def masked_settings():
        data = copy.deepcopy(cfg.data)
        for a, b in SECRET_PATHS:
            if (data.get(a) or {}).get(b):
                data[a][b] = MASK
        from .services import BY_KEY
        for key, sc in (data.get("services") or {}).items():
            for f, _l, sec, _p in getattr(BY_KEY.get(key), "fields", []):
                if sec and sc.get(f):
                    sc[f] = MASK
        for f in data.get("feeds", []) + [data.get("wd") or {}]:
            t = f.get("transport") or {}
            if t.get("password"):
                t["password"] = MASK
        return data

    @app.route("/api/settings", methods=["GET"])
    def get_settings():
        local_only()
        return jsonify(masked_settings())

    @app.route("/api/settings", methods=["POST"])
    def save_settings():
        local_only()
        new = request.get_json(force=True)
        old = cfg.data
        for a, b in SECRET_PATHS:
            if (new.get(a) or {}).get(b) == MASK:
                new[a][b] = (old.get(a) or {}).get(b, "")
        old_feeds = {f.get("name"): f for f in old.get("feeds", [])}
        old_list = old.get("feeds", [])
        for i, f in enumerate(new.get("feeds", []) or []):
            t = f.setdefault("transport", {})
            if t.get("password") == MASK:
                prev = old_feeds.get(f.get("name")) or (old_list[i] if i < len(old_list) else {})
                t["password"] = (prev.get("transport") or {}).get("password", "")
            f["interval_seconds"] = max(MIN_INTERVAL, int(f.get("interval_seconds") or MIN_INTERVAL))
        nt = (new.get("wd") or {}).get("transport") or {}
        if nt.get("password") == MASK:
            nt["password"] = ((old.get("wd") or {}).get("transport") or {}).get("password", "")
        from .services import BY_KEY
        for key, sc in (new.get("services") or {}).items():
            for f, _l, sec, _p in getattr(BY_KEY.get(key), "fields", []):
                if sec and sc.get(f) == MASK:
                    sc[f] = ((old.get("services") or {}).get(key) or {}).get(f, "")
        restart_needed = (new.get("network") != old.get("network"))
        if "feeds" in new:
            cfg.data["feeds"] = new.pop("feeds")
        cfg.update(new)
        if cfg["forecast"].get("enabled"):
            engine.refresh_forecast_async()
        return jsonify({"ok": True, "restart_needed": restart_needed})

    # ---------------------------------------------------------------- feeds
    @app.route("/api/feeds/status")
    def feeds_status():
        return jsonify(feeds.state)

    @app.route("/api/feeds/template", methods=["GET", "POST"])
    def feed_template():
        local_only()
        name = os.path.basename(request.args.get("file", ""))
        if not name:
            abort(400)
        path = os.path.join(feeds.feeds_dir, name)
        if request.method == "POST":
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(request.get_data(as_text=True))
            return jsonify({"ok": True})
        if not os.path.exists(path):
            return Response("", mimetype="text/plain")
        with open(path, "r", encoding="utf-8") as f:
            return Response(f.read(), mimetype="text/plain")

    @app.route("/api/feeds/templates")
    def feed_templates():
        local_only()
        return jsonify(sorted(n for n in os.listdir(feeds.feeds_dir)
                              if not n.startswith("last_")))

    @app.route("/api/feeds/preview", methods=["POST"])
    def feed_preview():
        local_only()
        body = request.get_json(force=True)
        text = render_template_text(body.get("template", ""), engine.snapshot(),
                                    body.get("missing", "--"))
        return Response(text, mimetype="text/plain")

    @app.route("/api/feeds/run", methods=["POST"])
    def feed_run():
        local_only()
        name = request.get_json(force=True).get("name")
        for f in cfg["feeds"]:
            if f.get("name") == name:
                ok, msg = feeds.run_feed(f)
                return jsonify({"ok": ok, "message": msg})
        abort(404)

    # ------------------------------------------------- WD-format website
    @app.route("/api/wd/status")
    def wd_status():
        local_only()
        pub = publisher
        return jsonify({"state": pub.state, "out_dir": pub.out_dir,
                        "template_dir": pub.template_dir,
                        "testtags": bool(pub.testtags and pub.testtags.available())})

    @app.route("/api/wd/run", methods=["POST"])
    def wd_run():
        local_only()
        kind = request.get_json(force=True).get("kind")
        if kind not in ("realtime", "standard", "daily"):
            abort(400)
        ok, msg = publisher.run(kind)
        return jsonify({"ok": ok, "message": msg})

    @app.route("/api/wd/preview/<name>")
    def wd_preview(name):
        local_only()
        path = os.path.join(publisher.out_dir, os.path.basename(name))
        if not os.path.exists(path):
            abort(404)
        with open(path, "rb") as f:
            data = f.read()
        mt = "image/gif" if name.endswith(".gif") else "text/plain; charset=iso-8859-1"
        return Response(data, mimetype=mt)

    # --------------------------------------------------------- import
    @app.route("/api/import/status")
    def import_status():
        return jsonify(importer.status)

    @app.route("/api/import/wd", methods=["POST"])
    def import_wd():
        local_only()
        body = request.get_json(force=True)
        folder = body.get("folder", "").strip().strip('"')
        if not os.path.isdir(folder):
            return jsonify({"ok": False, "message": "Folder not found"}), 400
        if not importer.find_wd_logs(folder):
            return jsonify({"ok": False, "message": "No Weather Display log files (like 112026lg.txt) in that folder"}), 400
        since = body.get("since")
        since = dt.date.fromisoformat(since) if since else None
        importer.run_async(importer.import_wd, folder, None, since)
        return jsonify({"ok": True})

    @app.route("/api/import/cloud", methods=["POST"])
    def import_cloud():
        local_only()
        body = request.get_json(force=True)
        start = dt.date.fromisoformat(body["start"])
        end = dt.date.fromisoformat(body["end"]) if body.get("end") else None
        importer.run_async(importer.import_cloud, start, end)
        return jsonify({"ok": True})

    # ------------------------------------------------- weather networks
    @app.route("/api/services")
    def services_list():
        local_only()
        return jsonify(services.describe())

    @app.route("/api/services/send", methods=["POST"])
    def services_send():
        local_only()
        key = request.get_json(force=True).get("key")
        ok, msg = services.send(key)
        return jsonify({"ok": ok, "message": msg})

    @app.route("/api/tags")
    def tags():
        snap = engine.snapshot()
        flat = flatten({k: v for k, v in snap.items() if k != "status"})
        flat["now"] = int(time.time())
        return jsonify(flat)

    return app
