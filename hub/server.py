#!/usr/bin/env python3
"""Cloud Gaming Fleet hub — NUC side. Serves the picker page + catalog.

Local 127.0.0.1:8130, exposed tailnet-only via Tailscale Serve :8490.
The page talks straight to the PC agent (freehpgamer :8491) for status,
launch/stop, and the gyro WebSocket; video is MoonlightWeb on the PC.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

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
        if self.path in ("/", "/index.html"):
            self._send(open(os.path.join(ROOT, "index.html"), encoding="utf-8").read(),
                       "text/html; charset=utf-8")
        elif self.path == "/catalog.json":
            self._send(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8").read(),
                       "application/json")
        elif self.path == "/health":
            catalog = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
            self._send(json.dumps({"ok": True, "version": catalog["version"],
                                   "systems": len(catalog["systems"])}), "application/json")
        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    print(f"cloud-gaming hub on 127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
