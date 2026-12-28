"""Send alerts off the PC: ntfy (phone app) and webhooks (Discord, Telegram, any URL).

A message carries only a title, body and category. It never contains the
Tempest token, station ID, FTP details or any network key.
Idea from StormDesk (MIT, github.com/d4vid87/stormdesk); written fresh for this app.
"""
import logging
import threading
import time
import urllib.parse

import requests

from . import __version__

log = logging.getLogger("tempest.push")
UA = {"User-Agent": f"TempestConsole/{__version__}"}

# ntfy priorities: 1 min .. 5 max
PRIORITY = {"info": 3, "alert": 4, "Minor": 3, "Moderate": 4, "Severe": 5, "Extreme": 5}


def webhook_request(url, title, body, category):
    """(json_body, params) in the shape the target service accepts."""
    host = urllib.parse.urlparse(url).hostname or ""
    if host.endswith("discord.com") or host.endswith("discordapp.com"):
        return {"content": f"**{title}**\n{body}"[:1990]}
    if host == "api.telegram.org":
        return {"text": f"{title}\n{body}"[:4000]}      # chat_id stays in the URL's query
    return {"title": title, "body": body, "category": category, "t": int(time.time())}


class Pusher:
    def __init__(self, cfg):
        self.cfg = cfg
        self.last = {}          # channel -> {"ok": ts, "error": msg}

    @property
    def conf(self):
        return self.cfg.data.setdefault("push", {})

    def channels(self):
        c = self.conf
        out = []
        if c.get("ntfy_topic"):
            out.append("ntfy")
        if c.get("webhook_url"):
            out.append("webhook")
        return out

    def _ntfy(self, title, body, category):
        # JSON publishing keeps non-ASCII titles intact (HTTP headers can't carry them)
        c = self.conf
        server = (c.get("ntfy_server") or "https://ntfy.sh").rstrip("/")
        headers = dict(UA)
        if c.get("ntfy_token"):
            headers["Authorization"] = f"Bearer {c['ntfy_token']}"
        msg = {"topic": c["ntfy_topic"].strip(), "title": title, "message": body,
               "priority": PRIORITY.get(category, 4), "tags": ["cloud_with_lightning_and_rain"]}
        r = requests.post(server, json=msg, headers=headers, timeout=20)
        if not r.ok:
            raise RuntimeError(f"ntfy HTTP {r.status_code}: {r.text[:150]}")

    def _webhook(self, title, body, category):
        url = self.conf["webhook_url"].strip()
        r = requests.post(url, json=webhook_request(url, title, body, category), headers=UA, timeout=20)
        if not r.ok:
            raise RuntimeError(f"webhook HTTP {r.status_code}: {r.text[:150]}")

    def send(self, title, body, category="alert", wait=False):
        """Send to every configured channel. Returns {channel: "ok"|error}."""
        if not self.conf.get("enabled"):
            return {}
        results = {}

        def run():
            for ch in self.channels():
                try:
                    getattr(self, "_" + ch)(title, body, category)
                    self.last[ch] = {"ok": int(time.time()), "error": None}
                    results[ch] = "ok"
                except Exception as e:  # network trouble must never stop the app
                    msg = str(e)
                    for secret in (self.conf.get("ntfy_token"), self.conf.get("webhook_url")):
                        if secret:
                            msg = msg.replace(secret, "***")
                    self.last[ch] = {"ok": self.last.get(ch, {}).get("ok"), "error": msg}
                    results[ch] = msg
                    log.warning("Push via %s failed: %s", ch, msg)
        if wait:
            run()
        else:
            threading.Thread(target=run, daemon=True, name="push").start()
        return results
