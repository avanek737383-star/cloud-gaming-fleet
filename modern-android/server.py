#!/usr/bin/env python3
"""Modern Android VM — standalone Aero app (Andrew, Dec 28, 2026).

Split out of the Cloud Gaming hub: this service owns only the modern
Android 16 emulator (AVD AndrewAndroid on FREEHPGAMER, state untouched
on Y:\\Android). The PC agent still does launch/stop/status and the
MoonlightWeb stream; this page is just its own front door.

Local 127.0.0.1:8143, exposed tailnet-only via Tailscale Serve :8531.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 8143
VERSION = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
CONFIG = {
    "agent_url": "https://freehpgamer.taile72a68.ts.net:8491",
    # Fallback only; the agent /status resolves the fresh Display 1 /
    # virtual-display stream link (app ids churn when displays change).
    "stream_url": "https://nucwol3-ssd.taile72a68.ts.net:8502/#go=c0cXDKWDU2",
    "system": "android",
    "game": "android16",
    "version": VERSION,
}
ICON = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
        '<rect width="512" height="512" rx="96" fill="#0d2818"/>'
        '<text x="256" y="340" font-size="280" text-anchor="middle">'
        '\U0001F916</text></svg>')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, body, content_type):
        if isinstance(body, str):
            body = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        # Ignore query strings: the launcher cache-busts opens with
        # ?_fresh=<ts> (same lesson as the Cloud Gaming hub).
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send(open(os.path.join(ROOT, "index.html"),
                            encoding="utf-8").read(),
                       "text/html; charset=utf-8")
        elif path == "/config.json":
            self._send(json.dumps(CONFIG), "application/json")
        elif path == "/health":
            self._send(json.dumps({"ok": True, "service": "modern-android-vm",
                                   "version": VERSION}),
                       "application/json")
        elif path == "/manifest.json":
            self._send(json.dumps({
                "name": "Modern Android VM", "short_name": "Android VM",
                "start_url": "/", "scope": "/", "display": "standalone",
                "orientation": "portrait", "background_color": "#07130c",
                "theme_color": "#07130c",
                "icons": [{"src": "icon.svg", "sizes": "any",
                           "type": "image/svg+xml", "purpose": "any"}]}),
                "application/manifest+json")
        elif path == "/icon.svg":
            self._send(ICON, "image/svg+xml")
        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    print(f"modern-android-vm on 127.0.0.1:{PORT} v{VERSION}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
