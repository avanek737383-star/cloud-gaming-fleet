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
import threading
import time
import urllib.request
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
VM_STREAM_URL = os.environ.get("VM_STREAM_URL", "http://127.0.0.1:8494")


def _vm_json(path, payload=None, timeout=5):
    req = urllib.request.Request(
        VM_STREAM_URL + path,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"},
        method="POST" if payload is not None else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read() or b"{}")


def _set_claim_detail(detail):
    with _claim_lock:
        if _claim_job["state"] == "running":
            _claim_job["detail"] = detail


def claim_pc():
    """Mutual exclusion (Andrew Dec 30, 2026): switching to Android
    suspends the Windows VM immediately, whatever stage it is at;
    the 5-minute idle rule only governs whichever tenant is left
    living. Suspend (not hard stop) preserves Windows state.
    Returns (ok, detail). Unknown Windows state fails closed so we
    never stack emulator + VM and wedge FREEHPGAMER again."""
    windows = None
    _set_claim_detail("checking Windows VM")
    for _ in range(30):
        try:
            status = _vm_json("/api/status", timeout=3)
        except Exception as exc:
            return False, f"could not check Windows VM ({exc})"
        windows = (status.get("vms") or {}).get("windows")
        if windows is not None:
            break
        time.sleep(1)  # first status refresh still landing
    if windows is None:
        return False, "Windows VM status unknown — not stacking Android on it"
    if not (windows.get("running") or windows.get("vncListening")):
        return True, "Windows VM already stopped"
    _set_claim_detail("suspending Windows VM")
    try:
        result = _vm_json("/api/control",
                          {"vm": "windows", "action": "suspend"},
                          timeout=160)
    except Exception as exc:
        return False, f"could not suspend Windows VM ({exc})"
    if result.get("ok"):
        return True, "Windows VM suspended"
    return False, result.get("error") or "Windows VM would not suspend"



# Single-flight async claim job (Andrew Dec 30, 2026): suspending the
# Windows VM can take ~40s+ (vmrun hard suspend writing state), and a
# blocking POST through Tailscale Serve timed out as HTTP 504 while
# repeated Launch clicks stacked more suspend attempts. Now POST
# /api/claim starts (or joins) ONE job and returns immediately; the
# page polls /api/claim/status and shows truthful elapsed progress.
_claim_job = {"state": "idle", "detail": "", "started": 0.0,
              "finished": 0.0, "ok": None}
_claim_lock = threading.Lock()


def _run_claim_job():
    try:
        ok, detail = claim_pc()
    except Exception as exc:  # claim_pc is fail-closed; belt+braces
        ok, detail = False, f"could not suspend Windows VM ({exc})"
    with _claim_lock:
        _claim_job.update(state="done", ok=ok, detail=detail,
                          finished=time.time())


def start_claim_job():
    with _claim_lock:
        if _claim_job["state"] == "running":
            return dict(_claim_job)
        _claim_job.update(state="running", ok=None,
                          detail="checking Windows VM",
                          started=time.time(), finished=0.0)
        snapshot = dict(_claim_job)
    threading.Thread(target=_run_claim_job, daemon=True).start()
    return snapshot


def claim_job_status():
    with _claim_lock:
        snap = dict(_claim_job)
    end = snap["finished"] or time.time()
    snap["elapsed"] = round(end - snap["started"], 1) if snap["started"] else 0
    return snap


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
        elif path == "/api/claim/status":
            self._send(json.dumps(claim_job_status()), "application/json")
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

    def do_POST(self):
        if urlparse(self.path).path != "/api/claim":
            self.send_response(404)
            self.end_headers()
            return
        self._send(json.dumps(start_claim_job()), "application/json")


if __name__ == "__main__":
    print(f"modern-android-vm on 127.0.0.1:{PORT} v{VERSION}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
