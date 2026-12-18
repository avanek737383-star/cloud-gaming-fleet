#!/usr/bin/env python3
"""Cloud Gaming Fleet hub — NUC side. Serves the picker page + catalog.

Local 127.0.0.1:8130, exposed tailnet-only via Tailscale Serve :8490.
The page talks straight to the PC agent (freehpgamer :8491) for status,
launch/stop, and the gyro WebSocket; video is MoonlightWeb on the PC.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = 8130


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
        # Ignore query strings: the Service Launcher cache-busts every
        # service open with ?_fresh=<ts> (Dec 17, 2026), and exact-path
        # matching 404'd the hub to a blank white page on Andrew's iPhone.
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send(open(os.path.join(ROOT, "index.html"), encoding="utf-8").read(),
                       "text/html; charset=utf-8")
        elif path == "/manifest.json":
            self._send(json.dumps({
                "name": "Cloud Gaming", "short_name": "Cloud Gaming",
                "start_url": "/", "scope": "/", "display": "standalone",
                "orientation": "any", "background_color": "#0b0b14",
                "theme_color": "#0b0b14",
                "icons": [{"src": "icon.svg", "sizes": "any",
                           "type": "image/svg+xml", "purpose": "any"}]}),
                "application/manifest+json")
        elif path == "/icon.svg":
            self._send('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">'
                       '<rect width="512" height="512" rx="96" fill="#141424"/>'
                       '<text x="256" y="340" font-size="280" text-anchor="middle">\U0001F3AE</text></svg>',
                       "image/svg+xml")
        elif path == "/catalog.json":
            self._send(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8").read(),
                       "application/json")
        elif path == "/health":
            catalog = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
            self._send(json.dumps({"ok": True, "version": catalog["version"],
                                   "systems": len(catalog["systems"])}), "application/json")
        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    print(f"cloud-gaming hub on 127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
