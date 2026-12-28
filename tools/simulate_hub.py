"""Fake Tempest hub: broadcasts realistic UDP packets so you can test the
console without a station.  Usage:  python tools/simulate_hub.py [--fast] [--backfill HOURS]

--backfill writes HOURS of past one-minute observations first (sent quickly),
so history graphs and reports have something to show.
"""
import argparse
import json
import math
import random
import socket
import time

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="255.255.255.255")
ap.add_argument("--port", type=int, default=50222)
ap.add_argument("--fast", action="store_true", help="observation every 5s instead of 60s")
ap.add_argument("--backfill", type=float, default=0, help="hours of history to send first")
a = ap.parse_args()

sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
SN, HUB = "ST-00012345", "HB-00067890"

def send(d):
    d.setdefault("serial_number", SN)
    d.setdefault("hub_sn", HUB)
    sock.sendto(json.dumps(d).encode(), (a.host, a.port))

def obs(ts):
    lt = time.localtime(ts)
    day = (lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec) / 86400
    temp = 8 + 7 * math.sin((day - 0.35) * 2 * math.pi) + random.uniform(-.3, .3)
    rh = max(20, min(100, 70 - 20 * math.sin((day - 0.35) * 2 * math.pi) + random.uniform(-2, 2)))
    wind = max(0, 3 + 2.5 * math.sin(ts / 5000) + random.uniform(-1, 1))
    wdir = (220 + 40 * math.sin(ts / 7000) + random.uniform(-15, 15)) % 360
    sun = max(0, math.sin((day - 0.25) * 2 * math.pi))
    rain = 0.15 if (ts // 3600) % 9 == 0 and random.random() < .7 else 0.0
    strikes = random.choice([0] * 30 + [1, 2]) if rain else 0
    return [ts, max(0, wind - 1.2), wind, wind + random.uniform(1, 4), round(wdir), 3,
            1012 + 6 * math.sin(ts / 40000), round(temp, 2), round(rh, 1),
            round(90000 * sun), round(8 * sun, 2), round(800 * sun), rain,
            1 if rain else 0, random.randint(5, 30) if strikes else 0, strikes, 2.61, 1]

if a.backfill:
    now = int(time.time())
    start = now - int(a.backfill * 3600)
    print(f"Backfilling {a.backfill} hours…")
    for ts in range(start - start % 60, now, 60):
        send({"type": "obs_st", "obs": [obs(ts)], "firmware_revision": 179})
        time.sleep(0.002)

send({"type": "hub_status", "serial_number": HUB, "firmware_revision": "177", "uptime": 123456,
      "rssi": -48, "timestamp": int(time.time()), "reset_flags": "BOR,PIN,POR", "seq": 1})
print("Broadcasting live data… Ctrl+C to stop")
last_obs, i = 0, 0
interval = 5 if a.fast else 60
while True:
    now = int(time.time())
    o = obs(now)
    send({"type": "rapid_wind", "ob": [now, round(max(0, o[2] + random.uniform(-1, 1)), 2), (o[4] + random.randint(-20, 20)) % 360]})
    if now - last_obs >= interval:
        send({"type": "obs_st", "obs": [o], "firmware_revision": 179})
        send({"type": "device_status", "timestamp": now, "uptime": 99999, "voltage": 2.61,
              "firmware_revision": 179, "rssi": -62, "hub_rssi": -58, "sensor_status": 0, "debug": 0})
        last_obs = now
    if random.random() < 0.01:
        send({"type": "evt_strike", "evt": [now, random.randint(5, 40), random.randint(1000, 9000)]})
    time.sleep(3)
