"""Smoke tests for Tempest Console.

Run either way:
    python tests/test_smoke.py
    python -m pytest tests

Everything runs against a throw-away data folder with simulated Tempest packets;
no network access, no real station and no FTP server are needed.
"""
import datetime as dt
import json
import math
import os
import pathlib
import sys
import tempfile
import time
from unittest import mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
HOME = tempfile.mkdtemp(prefix="tempest-test-")
os.environ["TEMPEST_CONSOLE_HOME"] = HOME

from tempest_console import __version__, wx                      # noqa: E402
from tempest_console.config import Config                         # noqa: E402
from tempest_console.engine import Engine                         # noqa: E402
from tempest_console.feeds import FeedManager, render             # noqa: E402
from tempest_console.importer import Importer                     # noqa: E402
from tempest_console.services import BY_KEY, ServiceManager       # noqa: E402
from tempest_console.wd import reports                            # noqa: E402
from tempest_console.wd.publisher import Publisher                # noqa: E402
from tempest_console.web import create_app                        # noqa: E402

_APP = {}


def app():
    """One engine/app for the whole run, filled with 3 days of fake minutes."""
    if _APP:
        return _APP
    cfg = Config()
    cfg.update({"station": {"name": "Test Station", "latitude": 39.78, "longitude": -89.65,
                            "elevation_m": 180}})
    eng = Engine(cfg, os.path.join(HOME, "weather.db"))
    now = int(time.time()) // 60 * 60
    for i in range(3 * 1440, 0, -1):
        ts = now - i * 60
        day = (ts % 86400) / 86400
        pkt = {"type": "obs_st", "serial_number": "ST-TEST", "obs": [[
            ts, 1.0, 2.0 + math.sin(i / 50), 4.0, (200 + i) % 360, 3, 1000.0,
            10 + 6 * math.sin(day * 2 * math.pi), 70, 20000, 3.0, 300,
            0.2 if i % 700 == 0 else 0.0, 0, 0, 0, 2.6, 1]]}
        eng.handle_packet(json.dumps(pkt).encode())
    pub = Publisher(eng, os.path.join(HOME, "website"), os.path.join(HOME, "wd_templates"))
    eng.wddata = pub.data
    feeds = FeedManager(eng, os.path.join(HOME, "feeds"))
    imp = Importer(eng, pub.data)
    svc = ServiceManager(eng)
    flask_app = create_app(eng, feeds, pub, imp, svc)
    _APP.update(cfg=cfg, eng=eng, pub=pub, feeds=feeds, svc=svc, client=flask_app.test_client())
    return _APP


# ------------------------------------------------------------------ parsing --
def test_version_is_semver():
    parts = __version__.split(".")
    assert len(parts) == 3 and all(p.isdigit() for p in parts), __version__


def test_decode_udp_messages():
    obs = wx.decode({"type": "obs_st", "serial_number": "ST-1",
                     "obs": [[1700000000, 0.5, 1.2, 2.3, 180, 3, 1001.2, 21.5, 55, 9000, 2.1,
                              120, 0.1, 1, 12, 3, 2.6, 1]]})[0]
    assert obs["kind"] == "obs" and obs["temp"] == 21.5 and obs["strike_count"] == 3
    wind = wx.decode({"type": "rapid_wind", "serial_number": "ST-1", "ob": [1700000000, 3.4, 270]})[0]
    assert wind["speed"] == 3.4 and wind["dir"] == 270
    strike = wx.decode({"type": "evt_strike", "evt": [1700000000, 14, 3848]})[0]
    assert strike["distance"] == 14
    status = wx.decode({"type": "device_status", "sensor_status": 0b10, "voltage": 2.6})[0]
    assert status["sensor_problems"] == ["Lightning noise"]
    assert wx.decode({"type": "unknown"}) is None


def test_derived_values():
    assert abs(wx.dew_point(20, 50) - 9.3) < 0.2
    assert wx.compass(0) == "N" and wx.compass(225) == "SW"
    assert abs(wx.c_to_f(100) - 212) < 1e-9
    assert wx.beaufort(0.2) == 0 and wx.beaufort(40) == 12
    slp = wx.sea_level_pressure(1000, 180, 15)
    assert 1020 < slp < 1023


# ------------------------------------------------------------------- engine --
def test_snapshot_has_live_values():
    s = app()["eng"].snapshot()
    assert s["has_data"] and s["temp"] is not None and s["units"]["temp"] == "°F"
    assert s["today"]["temp_high"] >= s["today"]["temp_low"]


def test_feed_template_render():
    snap = app()["eng"].snapshot()
    out = render("t={{metric.temp_c:.1f}} h={{humidity}} at {{time:%H:%M}} x={{nope}}", snap)
    assert out.startswith("t=") and "x=--" in out and "{{" not in out


# ----------------------------------------------------- Weather Display files --
def test_clientraw_field_counts():
    cr = app()["pub"].cr
    assert len(cr.build().split()) == 178
    assert len(cr.build_hour().split()) == 674
    assert len(cr.build_daily().split()) == 443


def test_testtags_renders_without_errors():
    tt = app()["pub"].testtags
    assert tt.available(), "bundled testtags.txt template missing"
    out = tt.render()
    assert out and "$temperature" in out
    assert "%temp%" not in out and "%maxtemp%" not in out


def test_reports_and_graphs():
    a = app()
    today = dt.date.today()
    noaa = reports.noaa_month_text(a["cfg"], a["pub"].data, today.year, today.month)
    assert "MONTHLY CLIMATOLOGICAL SUMMARY" in noaa
    files = dict(a["pub"].standard_files())
    assert files["curr24hourgraph.gif"][:6] in (b"GIF87a", b"GIF89a")
    assert "dailynoaareport.htm" in files and "testtags.php" in files
    daily = dict(a["pub"].daily_files())
    assert any(n.endswith(".gif") and n[:8].isdigit() for n in daily)


def test_wd_log_import(tmp_path=None):
    folder = pathlib.Path(tmp_path or tempfile.mkdtemp())
    lines = ["day month year hour minute temperature humidity dewpoint barometer windspeed "
             "gustspeed direction rainlastmin dailyrain monthlyrain yearlyrain heatindex"]
    for m in range(60):
        lines.append(f"1 1 2020 10 {m} 50.0 60 36.0 30.01 3.0 5.0 180 0.000 "
                     f"{0.01 * (m // 10):.3f} 0.10 1.00 50.0")
    (folder / "12020lg.txt").write_text("\n".join(lines))
    eng = app()["eng"]
    Importer(eng, app()["pub"].data).import_wd(str(folder))
    rows = eng.store.rows(int(dt.datetime(2020, 1, 1).timestamp()), int(dt.datetime(2020, 1, 2).timestamp()))
    assert len(rows) == 60
    assert abs(rows[0]["temp"] - 10.0) < 0.01
    assert abs(sum(r["rain_1min"] for r in rows) - 0.05 * 25.4) < 0.01


# --------------------------------------------------------- weather networks --
def test_network_upload_formats():
    svc = app()["svc"]
    creds = {"wu": {"station_id": "KTEST1", "password": "s"}, "pws": {"station_id": "T", "password": "s"},
             "windy": {"api_key": "k"}, "awekas": {"username": "u", "password": "p"},
             "cwop": {"callsign": "FW1234"}, "owm": {"station_id": "abc", "api_key": "k"},
             "weathercloud": {"wid": "w", "key": "k"}, "meteomap": {"station_id": "m", "password": "p"},
             "wow": {"site_id": "1", "auth_key": "123456"},
             "custom": {"url": "https://example.test/u?t={{metric.temp_c:.1f}}"}}
    for k, c in creds.items():
        svc.conf(k).update(c)
    sent = []

    def fake_get(url, params=None, headers=None, timeout=None):
        sent.append(url)
        return mock.Mock(ok=True, status_code=200, text="200" if "weathercloud" in url else "success OK")

    class Sock:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def settimeout(self, t): pass
        def recv(self, n): return b"# server"
        def sendall(self, b): sent.append(b.decode())

    with mock.patch("requests.get", side_effect=fake_get), \
            mock.patch("requests.post", return_value=mock.Mock(status_code=204, text="")), \
            mock.patch("socket.create_connection", return_value=Sock()), mock.patch("time.sleep"):
        for k in creds:
            ok, msg = svc.send(k)
            assert ok, f"{BY_KEY[k].name}: {msg}"
    packet = [s for s in sent if s.startswith("FW1234>APRS")][0]
    assert "3946.80N/08939.00W_" in packet, packet


# ------------------------------------------------------------- v1.1 features --
def test_merge_never_double_counts():
    eng = app()["eng"]
    t0 = int(dt.datetime(2019, 6, 1, 12, 0, 7).timestamp())        # local reading at :07
    eng.store.add_obs({"time": t0, "serial": "local", "temp": 20, "rain_1min": 1.0})
    cloud = [{"time": t0 + 5, "temp": 21, "rain_1min": 1.0},       # same minute, 5 s later
             {"time": t0 + 60, "temp": 21, "rain_1min": 0.5}]       # a missing minute
    assert eng.store.merge_obs(cloud, replace=False) == 1
    assert abs(eng.store.rain_between(t0 - 60, t0 + 120) - 1.5) < 1e-9
    assert eng.store.merge_obs(cloud, replace=True) == 2           # 'Fill from cloud' wins
    assert abs(eng.store.rain_between(t0 - 60, t0 + 120) - 1.5) < 1e-9


def test_cloud_catch_up_fills_gaps_only():
    from tempest_console.cloudsync import CloudSync
    eng = app()["eng"]
    eng.cfg.data["station"].update(station_id="1", api_token="tok", device_id=7)
    sync = CloudSync(eng)
    now = int(time.time()) // 60 * 60
    # make a 20-minute hole in the recent data
    with eng.store._lock:
        eng.store.conn.execute("DELETE FROM obs WHERE time > ? AND time < ?", (now - 3600, now - 2400))
        eng.store.conn.commit()
    holes = sync.gaps(now)
    assert any(b - a >= 1100 for a, b in holes), holes
    before = len(eng.store.times_between(now - 4000, now))

    def fake_get(url, params=None, timeout=None):
        a, b = params["time_start"], params["time_end"]
        obs = [[t, 1, 2, 3, 90, 3, 1000, 15, 60, 100, 1, 50, 0, 0, 0, 0, 2.6, 1] for t in range(a - a % 60 + 60, b, 60)]
        return mock.Mock(status_code=200, ok=True, raise_for_status=lambda: None, json=lambda: {"obs": obs})

    with mock.patch("requests.get", side_effect=fake_get), mock.patch("time.sleep"):
        added = sync.catch_up(now)
    after = len(eng.store.times_between(now - 4000, now))
    assert after - before >= 18 and added >= after - before   # the hole is filled (plus any older gaps)
    with mock.patch("requests.get", side_effect=fake_get), mock.patch("time.sleep"):
        passes = 0
        while sync.catch_up(now):                            # 20 gaps per pass; repeat until done
            passes += 1
            assert passes < 50
        assert sync.gaps(now) == []                          # nothing left to fill
    eng.cfg.data["station"].update(station_id="", api_token="")


def test_backfill_walks_back_to_registration():
    from tempest_console.cloudsync import CloudSync
    eng = app()["eng"]
    eng.cfg.data["station"].update(station_id="1", api_token="tok", device_id=7)
    for k in ("backfill_cursor", "backfill_done", "station_created"):
        eng.store.meta_set(k, None)
    first = eng.store.first_time()
    created = first - 2 * 86400 - 3600                        # registered ~2 days before our data

    def fake_get(url, params=None, timeout=None):
        if "/stations/" in url:
            body = {"stations": [{"created_epoch": created, "devices": [{"device_id": 7, "device_type": "ST"}]}]}
        else:
            a, b = params["time_start"], params["time_end"]
            body = {"obs": [[t, 1, 2, 3, 90, 3, 1000, 15, 60, 100, 1, 50, 0, 0, 0, 0, 2.6, 1]
                            for t in range(a - a % 3600 + 3600, b, 3600)]}
        return mock.Mock(status_code=200, raise_for_status=lambda: None, json=lambda: body)

    sync = CloudSync(eng)
    with mock.patch("requests.get", side_effect=fake_get):
        steps = 0
        while sync.backfill_step():
            steps += 1
            assert steps < 10
    assert steps == 3 and sync.status()["backfill_done"]
    assert eng.store.first_time() < first and eng.store.first_time() >= created
    eng.cfg.data["station"].update(station_id="", api_token="")


def test_nws_parse_and_announce_once():
    from tempest_console.nws import NWSAlerts, parse
    future = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=2)).isoformat()
    past = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)).isoformat()
    feed = {"features": [
        {"properties": {"id": "a1", "event": "Tornado Warning", "severity": "Extreme", "status": "Actual",
                        "headline": "Tornado Warning until 3 PM", "ends": future, "instruction": "Take shelter now."}},
        {"properties": {"id": "a2", "event": "Wind Advisory", "severity": "Moderate", "status": "Actual", "ends": future}},
        {"properties": {"id": "a3", "event": "Old Warning", "severity": "Severe", "status": "Actual", "ends": past}},
        {"properties": {"id": "a4", "event": "Test", "severity": "Severe", "status": "Test", "ends": future}}]}
    alerts = parse(feed)
    assert [a["id"] for a in alerts] == ["a1", "a2"]
    eng = app()["eng"]
    eng.cfg.data["station"].update(latitude=39.78, longitude=-89.65)
    n = NWSAlerts(eng)
    sent = []
    with mock.patch("requests.get", return_value=mock.Mock(status_code=200, raise_for_status=lambda: None, json=lambda: feed)), \
            mock.patch.object(eng, "_alert", side_effect=lambda *a, **k: sent.append(a[1])):
        n.refresh()
        n.refresh()
        NWSAlerts(eng).refresh()                              # a restart must not repeat it
    assert sent == ["Tornado Warning"]                        # once, and Moderate not pushed
    assert n.headline_tag() == "TORNADO WARNING"


def test_push_message_shapes():
    from tempest_console.push import Pusher, webhook_request
    assert "content" in webhook_request("https://discord.com/api/webhooks/1/x", "T", "B", "alert")
    assert "text" in webhook_request("https://api.telegram.org/bot1:x/sendMessage?chat_id=5", "T", "B", "alert")
    assert webhook_request("https://example.test/hook", "T", "B", "alert")["title"] == "T"
    cfg = Config()
    cfg.data["push"] = {"enabled": True, "ntfy_server": "https://ntfy.example", "ntfy_topic": "topic",
                        "ntfy_token": "", "webhook_url": "https://example.test/hook"}
    posts = []
    with mock.patch("requests.post", side_effect=lambda url, **k: posts.append((url, k.get("json"))) or mock.Mock(ok=True)):
        res = Pusher(cfg).send("Station: Tornado Warning", "Take shelter", "Extreme", wait=True)
    assert res == {"ntfy": "ok", "webhook": "ok"}
    assert posts[0][0] == "https://ntfy.example" and posts[0][1]["priority"] == 5
    for url, body in posts:
        assert "tok" not in str(body)


# ---------------------------------------------------------------- web app --
def test_web_endpoints():
    c = app()["client"]
    assert c.get("/").status_code == 200
    for url in ("/api/current", "/api/history?range=24h", "/api/report/month", "/api/report/year",
                "/api/events", "/api/status", "/api/settings", "/api/services", "/api/wd/status",
                "/api/forecast", "/api/tags", "/api/nws", "/api/sync/status"):
        r = c.get(url)
        assert r.status_code == 200, url


def test_secrets_are_masked():
    a = app()
    a["svc"].conf("wu").update(password="supersecret")
    body = a["client"].get("/api/settings").get_data(as_text=True)
    assert "supersecret" not in body


def test_no_personal_data_in_repo():
    """Guard against committing someone's real station details."""
    bad = ["@gmail.", "PASSWORD=", "api_key=", "token="]
    for p in ROOT.rglob("*"):
        if p.is_file() and p.suffix in (".py", ".html", ".js", ".md", ".yml", ".json") \
                and "vendor" not in p.parts and ".git" not in p.parts and p.name != "test_smoke.py":
            text = p.read_text(encoding="utf-8", errors="ignore")
            for b in bad:
                assert b not in text, f"{b!r} found in {p.relative_to(ROOT)}"


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS  {name}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {name}: {e!r}")
    print(f"\n{len(tests) - failed}/{len(tests)} passed")
    sys.exit(1 if failed else 0)
