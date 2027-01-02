#!/usr/bin/env python3
"""Cloud Gaming Fleet — PC agent (FREEHPGAMER).

Tailnet-only HTTP/WebSocket agent:
  GET  /status   processes, GPU, game files present, gyro clients
  POST /launch   {"system": "dolphin", "game": "mkwii"}
  POST /stop     kill the running emulator/game, release the GPU flag
  POST /autopair mint a MoonlightWeb pairing PIN (tailnet-only agent;
                 overlay validates it behind the curtain, Andrew never
                 sees or types a PIN -- Dec 17, 2026 preference)
  WS   /gyro     iPhone devicemotion JSON -> DSU (Cemuhook) UDP for emulators

GUI apps must run in the interactive desktop session, not SSH session 0,
so launches go through a scheduled task ("CloudGamingLaunch") that runs
launcher.ps1 in Owner's session. The agent only writes launch-request.json
and starts the task.
"""
import base64
import binascii
import hashlib
import json
import os
import re
import socket
import ssl
import struct
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.abspath(__file__))
CATALOG = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
PORT = 8491
DSU_PORT = 26760
GPU_FLAG = r"C:\AI\gpu-busy.flag"
REQUEST = os.path.join(ROOT, "launch-request.json")
READINESS = os.path.join(ROOT, "readiness.json")
STATE_FILE = os.path.join(ROOT, "state.json")
LAUNCH_LOCK = threading.Lock()
LAUNCH_GEN = [0]  # newer launch supersedes an in-flight lifecycle
STATE = {"running": None, "since": None, "gyro_clients": 0, "gyro_packets": 0,
         "recovery": {"state": "idle", "detail": None, "at": None, "attempts": 0},
         "last_activity": None, "last_activity_reason": None,
         "idle_stop": None, "adopted": False,
         "repair": {"state": "idle", "detail": None, "at": None,
                    "attempts": 0}}
# Idle auto-stop (Andrew Dec 29, 2026): the Modern Android emulator
# must shut down 5 minutes after last activity. It never did before
# v1.0.51 -- no idle timer existed at all; the only 5-minute thing
# was the monitor sleep restored at session end, and the display
# hold capped at 6 h. Dec 29 the emulator ran 2:12 PM -> night with
# no stream attached, holding gpu-busy.flag and pausing Folding@home.
IDLE_STOP_SECONDS = 300
IDLE_STOP_SYSTEMS = ("android",)
# Established TCP = a live stream. The real browser path is Caddy
# :8492 -> MoonlightWeb HTTPS :443 (WebSocket there), plus Sunshine
# RTSP :48010. Watching only obsolete :8080 idle-killed Andrew's
# actively viewed Android at 2:44 PM on Dec 30, 2026, exposing the
# host desktop/Teams in the stream.
STREAM_PORTS = (8492, 443, 48010, 8080)

LAUNCH = {
    "dolphin": {"exe": r"C:\Users\Owner\Desktop\Dolphin-x64\Dolphin.exe",
                "args": ["--batch", "--exec", "{path}"], "proc": "Dolphin"},
    "cemu": {"exe": r"C:\Users\Owner\Desktop\Cemu_2.6\Cemu.exe",
             "args": ["-g", "{path}", "-f"], "proc": "Cemu"},
    "azahar": {"exe": r"C:\Program Files\Azahar\azahar.exe",
               "args": ["{path}"], "proc": "azahar"},
    "epic": {"exe": r"C:\Program Files\Epic Games\Launcher\Portal\Binaries\Win64\EpicGamesLauncher.exe",
             "args": [], "proc": "EpicGamesLauncher"},
    "android": {"exe": r"C:\AI\cloud-gaming-fleet\android-launch.cmd",
                "args": [], "proc": "qemu-system-x86_64"},
    "android-legacy": {"exe": r"C:\Program Files\Oracle\VirtualBox\VirtualBoxVM.exe",
                       "args": ["--startvm", "Android-2.3-Legacy"], "proc": "VirtualBoxVM"},
    "steam": {"exe": r"C:\Program Files (x86)\Steam\Steam.exe",
              "args": ["-bigpicture"], "proc": "steam"},
    "steam/terraria": {"exe": r"C:\Program Files (x86)\Steam\Steam.exe",
                       "args": ["-applaunch", "105600"], "proc": "steam"},
    "steam/tmodloader": {"exe": r"C:\Program Files (x86)\Steam\Steam.exe",
                         "args": ["-applaunch", "1281930"], "proc": "steam"},
}
# Steam deliberately NOT in KILL: Stop game releases the GPU flag but
# leaves Steam running so downloads/updates are not interrupted.
KILL = ["Dolphin", "Cemu", "azahar", "VirtualBoxVM",
        "qemu-system-x86_64", "emulator"]


def find_game(system_id, game_id):
    for system in CATALOG["systems"]:
        if system["id"] == system_id:
            for game in system["games"]:
                if game["id"] == game_id:
                    return system, game
    return None, None


def proc_state(name):
    """True/False, or None when the probe itself failed.

    Dec 31, 2026 5:47 PM false-stopped: a tasklist probe that timed
    out under load returned False, status() cleared Android ownership,
    readiness() synthesized "Android stopped" at 82%, and the overlay
    latched that error even after Android reached ready. Unknown is
    not dead: only an explicit False may declare a process gone.
    """
    try:
        out = subprocess.run(["tasklist", "/FI", f"IMAGENAME eq {name}.exe", "/NH"],
                             capture_output=True, text=True, timeout=10).stdout
        return name.lower() in out.lower()
    except Exception:
        return None


def proc_running(name):
    return proc_state(name) is True


_gpu_cache = {"at": 0.0, "value": None}
def gpu_info():
    # Cached (Jan 1, 2027): /status is the auto-launch gate; nvidia-smi
    # + Steam scan + pnputil under load made the first fetch reject
    # and auto-launch never fired. Heavy parts cache 30 s.
    if _gpu_cache["value"] is not None and time.time() - _gpu_cache["at"] < 30:
        return _gpu_cache["value"]
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=name,utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader"], capture_output=True, text=True, timeout=10).stdout.strip()
        _gpu_cache.update(at=time.time(), value=out)
        return out
    except Exception as exc:
        return _gpu_cache["value"] or f"unknown ({exc})"


STEAM_ROOT = r"C:\Program Files (x86)\Steam"
STEAM_SKIP = {"228980"}  # Steamworks Common Redistributables


def steam_library_apps():
    """steamapps dirs for every Steam library, from libraryfolders.vdf
    (both copies), always including the install-dir library."""
    roots = [STEAM_ROOT]
    for vdf in (os.path.join(STEAM_ROOT, "steamapps", "libraryfolders.vdf"),
                os.path.join(STEAM_ROOT, "config", "libraryfolders.vdf")):
        try:
            text = open(vdf, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        for path in re.findall(r'"path"\s+"([^"]+)"', text):
            root = path.replace(chr(92)*2, chr(92))
            if root not in roots:
                roots.append(root)
    return [os.path.join(r, "steamapps") for r in roots]


_steam_cache = {"at": 0.0, "value": None}
def steam_games():
    if _steam_cache["value"] is not None and time.time() - _steam_cache["at"] < 30:
        return _steam_cache["value"]
    result = _steam_games_scan()
    _steam_cache.update(at=time.time(), value=result)
    return result


def _steam_games_scan():
    """Installed Steam games from appmanifests across all libraries —
    hub renders one launch button per game, so new installs (and
    library moves, e.g. C:->Y: Dec 16, 2026) appear automatically."""
    games, seen = [], set()
    for apps in steam_library_apps():
        try:
            names = os.listdir(apps)
        except OSError:
            continue
        for fn in names:
            if not (fn.startswith("appmanifest_") and fn.endswith(".acf")):
                continue
            try:
                text = open(os.path.join(apps, fn), encoding="utf-8",
                            errors="ignore").read()
            except OSError:
                continue
            appid = re.search(r'"appid"\s+"(\d+)"', text)
            name = re.search(r'"name"\s+"([^"]+)"', text)
            if (appid and name and appid.group(1) not in STEAM_SKIP
                    and appid.group(1) not in seen):
                seen.add(appid.group(1))
                games.append({"appid": appid.group(1), "name": name.group(1)})
    return sorted(games, key=lambda g: g["name"].lower())


# Same-host stream origin (Dec 22, 2026): the hub/launcher live on
# nucwol3-ssd, so the stream is served under that same host (NUC
# Tailscale Serve :8502 -> FREEHPGAMER Caddy :8492). Framed
# cross-host, Safari dropped MoonlightWeb's SameSite=Strict
# mw_session cookie: validate succeeded server-side every cycle
# but status stayed unauthenticated and the overlay reload-looped
# minting PINs. Same host = same-site = cookie + storage stick.
STREAM_BASE = "https://nucwol3-ssd.taile72a68.ts.net:8502"
MW_LOCAL = "https://127.0.0.1"  # MoonlightWeb direct: localhost = local privilege, no session/PIN
_MW_TLS = ssl._create_unverified_context()  # MoonlightWeb self-signed cert on loopback
_stream_cache = {"url": None, "at": 0.0}
_app_link_cache = {}


def _mw_json(path, body=None):
    # Direct to MoonlightWeb on loopback (Dec 17, 2026): the proxy no
    # longer injects a shared session (MW-BIND binds it to one browser),
    # and loopback requests get local privilege without a session.
    req = urllib.request.Request(
        MW_LOCAL + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"},
        method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=5, context=_MW_TLS) as resp:
        return json.load(resp)


def stream_url():
    """Fresh #go= app link for Display 1, resolved by name.

    MoonlightWeb app ids churn when displays change (Display 1 was id 1
    when the catalog alias was minted, id 2 on Dec 16, 2026 — the stale
    alias resolved state=missing and Andrew landed on the app picker).
    Resolving by name at status time keeps one-tap auto-start working.
    Cached 60 s; falls back to the catalog URL on any failure.
    """
    return app_link("Display 1") or CATALOG["pc"]["stream_url"]


def app_link(name):
    """Fresh #go= app link for a MoonlightWeb app, resolved by name
    (ids churn when displays change). Cached 60 s, None on failure."""
    now = time.time()
    hit = _app_link_cache.get(name)
    if hit and now - hit[1] < 60:
        return hit[0]
    try:
        apps = _mw_json("/api/hosts/moonlightweb-native-host/apps")["apps"]
        app = next(a for a in apps if a["name"] == name)
        alias = _mw_json("/api/app-links", {
            "host_uuid": "moonlightweb-native-host",
            "app_id": app["id"]})["alias"]
        url = f"{STREAM_BASE}/#go={alias}"
        _app_link_cache[name] = (url, now)
        return url
    except Exception:
        return None



# Auto-pair (Dec 17, 2026): Andrew wants no PIN anywhere. MoonlightWeb
# fundamentally pairs each browser (MW-BIND key registered at PIN login),
# so the fleet automates that pairing behind the loading curtain: this
# tailnet-only agent mints a PIN via the localhost admin API, the overlay
# immediately validates it with this browser's own pairing key, and the
# page reloads signed in. Admin itself stays localhost-only (proxy blocks
# admin keys/writes); this endpoint can only mint a single pairing PIN,
# rate-limited, and is reachable only via Tailscale Serve on the tailnet.
def _autopair_log(msg):
    # Diagnosable pairing attempts (never the PIN itself).
    try:
        with open(os.path.join(ROOT, "autopair.log"), "a",
                  encoding="utf-8") as f:
            f.write("%s %s\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except OSError:
        pass


_AUTOPAIR_LOCK = threading.Lock()
_AUTOPAIR_TIMES = []

def autopair_pin():
    note_activity("autopair")
    now = time.time()
    with _AUTOPAIR_LOCK:
        _AUTOPAIR_TIMES[:] = [t for t in _AUTOPAIR_TIMES if now - t < 60]
        # Server-side floor (Dec 22, 2026): even a stale cached
        # overlay with zero working storage cannot mint-storm --
        # one mint per 10 s globally, retry_after tells it to wait.
        if _AUTOPAIR_TIMES and now - _AUTOPAIR_TIMES[-1] < 10:
            retry = max(1, int(11 - (now - _AUTOPAIR_TIMES[-1])))
            _autopair_log("rate-limited retry_after=%ds" % retry)
            return {"ok": False, "error": "rate limited",
                    "retry_after": retry}, 429
        if len(_AUTOPAIR_TIMES) >= 12:  # legit multi-device/reload headroom; overlay backoff is the real guard
            retry = max(1, int(61 - (now - _AUTOPAIR_TIMES[0])))
            _autopair_log("rate-limited retry_after=%ds" % retry)
            return {"ok": False, "error": "rate limited",
                    "retry_after": retry}, 429
        _AUTOPAIR_TIMES.append(now)
    try:
        token = _mw_json("/api/admin/token")["token"]
        req = urllib.request.Request(
            MW_LOCAL + "/api/admin/pin/generate", data=b"{}",
            headers={"Content-Type": "application/json",
                     "X-MW-Admin-Key": token}, method="POST")
        with urllib.request.urlopen(req, timeout=5, context=_MW_TLS) as resp:
            pin = json.load(resp)["pin"]
        if not re.fullmatch(r"\d{6}", str(pin)):
            raise ValueError("bad pin")
        _autopair_log("minted")
        return {"ok": True, "pin": pin}, 200
    except Exception as e:
        _autopair_log("mint failed: %s" % e)
        return {"ok": False, "error": str(e)}, 502

_vd_cache = {"at": 0.0, "value": None}


def virtual_display():
    """MoonlightWeb Virtual Display readiness for borderless,
    client-aspect streaming (iPhone especially: 16:9 capture
    pillarboxes on a 19.5:9 screen, letterboxes in portrait).
    The VDD driver was DISABLED (CM_PROB_DISABLED) until Andrew
    approved enabling it on Dec 16, 2026; the device node is now
    Started and C:\\VirtualDisplayDriver\\vdd_settings.xml carries
    iPhone modes 2556x1179 + 1179x2556 alongside the 16:9 modes
    (backup vdd_settings.xml.bak-20261216-pre-iphone; rollback is
    pnputil /disable-device ROOT\\DISPLAY\\0000). MoonlightWeb
    attaches the virtual display per stream at the client's size
    and restores the physical layout after; the hub uses the
    virtual display link only when ready is True, otherwise
    Display 1 exactly as before. arrange-android.ps1 centers the
    emulator on a portrait (virtual) screen when one is attached,
    so Android fills the iPhone-shaped capture."""
    now = time.time()
    if _vd_cache["value"] is not None and now - _vd_cache["at"] < 60:
        return _vd_cache["value"]
    # Dec 17, 2026 live test: MoonlightWeb disables the VD device
    # between streams (enabled=false, active=false, can_manage=true)
    # and enables it when the VD app launches. Gating the hub link
    # on "Started" was chicken-and-egg: disabled -> hub fell back to
    # landscape Display 1 -> portrait preset letterboxed the desktop,
    # emulator small center. Installed + app present IS ready.
    ready, detail = False, "virtual display driver not found"
    enabled = False
    try:
        out = subprocess.run(
            ["pnputil", "/enum-devices", "/instanceid",
             r"ROOT\DISPLAY\0000"],
            capture_output=True, text=True, timeout=15).stdout
        if "Started" in out:
            ready, enabled = True, True
            detail = "virtual display driver started"
        elif "Disabled" in out:
            ready = True
            detail = ("virtual display installed, disabled between "
                      "streams; MoonlightWeb enables it on VD launch")
        elif out.strip():
            ready = True
            detail = "virtual display driver present, not started"
    except Exception as exc:
        detail = f"virtual display check failed: {exc}"
    resolutions = []
    try:
        xml = open(r"C:\VirtualDisplayDriver\vdd_settings.xml",
                   encoding="utf-8", errors="ignore").read()
        resolutions = [f"{w}x{h}" for w, h in re.findall(
            r"<width>(\d+)</width>\s*<height>(\d+)</height>", xml)]
    except OSError:
        pass
    value = {"ready": ready, "enabled": enabled, "detail": detail,
             "resolutions": resolutions,
             "iphone_modes": all(m in resolutions for m in
                                 ("2556x1179", "1179x2556")),
             "stream_url": app_link("MoonlightWeb Virtual Display")
             if ready else None}
    _vd_cache.update(at=now, value=value)
    return value


def write_readiness(system_id, game_id, stage, percent, ready,
                    error=None, at=None, rect=None):
    data = {"system": system_id, "game": game_id, "stage": stage,
            "percent": 100 if ready else min(int(percent), 95),
            "ready": bool(ready), "error": error,
            "at": at or time.time(), "updated": time.time()}
    if rect:
        data["rect"] = rect
    try:
        tmp = READINESS + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh)
        os.replace(tmp, READINESS)
    except OSError:
        pass
    return data


def _read_readiness_raw():
    # utf-8-sig (Dec 30, 2026 19% stall): arrange-android.ps1 writes
    # readiness.json with a UTF-8 BOM; plain utf-8 json.load threw,
    # readiness() reported idle, the overlay gate stage stayed empty
    # and its percent parked at the load-phase cap (~19%) forever
    # even though the file said android ready with a rect.
    try:
        return json.load(open(READINESS, encoding="utf-8-sig"))
    except Exception:
        return None


def adoption_decision(running, health):
    """Pure: adopt an orphaned emulator only when nothing else owns
    the session and the guest provably finished booting."""
    return bool(not running and health
                and health.get("qemu_running")
                and health.get("boot_completed"))


def maybe_adopt_android(reason, health=None):
    """Adopt an orphaned, boot-completed emulator (Dec 30, 2026).

    Root of the 19% stall: qemu was up and boot_completed, but the
    agent's running/state.json were null (agent restart / lifecycle
    never recorded it), so readiness/running disagreed, the idle
    watchdog never owned it (idle 1586 s+, no GPU flag, Folding@home
    competing), and every retry just reloaded the iframe. Adoption
    makes the agent own it again: running/since persisted, GPU flag
    restored, a fresh activity grace so idle-stop cannot kill it
    before Andrew reattaches, readiness reconciled to ready with
    the arrange rect preserved. The emulator is never touched."""
    if STATE["running"]:
        return False
    if health is None:
        health = android_health()
    if not adoption_decision(STATE["running"], health):
        return False
    raw = _read_readiness_raw() or {}
    rect = raw.get("rect") if raw.get("system") == "android" else None
    since = raw.get("at") if raw.get("system") == "android" else None
    STATE["running"] = "android/android16"
    STATE["since"] = since or time.time()
    STATE["adopted"] = True
    _persist_state()
    try:
        os.makedirs(os.path.dirname(GPU_FLAG) or ".", exist_ok=True)
        with open(GPU_FLAG, "w") as fh:
            fh.write("cloud-gaming\n")
    except OSError:
        pass
    note_activity("adopted-orphan-emulator")
    write_readiness("android", "android16", "ready", 100, True,
                    at=STATE["since"], rect=rect)
    try:
        with open(os.path.join(ROOT, "adoption.log"), "a",
                  encoding="utf-8") as fh:
            fh.write("%s adopted orphaned emulator (%s)\n" % (
                time.strftime("%Y-%m-%d %H:%M:%S"), reason))
    except OSError:
        pass
    return True


def reconcile_readiness(health=None):
    """Running Android + boot_completed must not report idle/stale
    readiness. Only repairs missing/idle/foreign readiness; an
    in-flight arrange (android, not ready) is left to finish."""
    if STATE["running"] != "android/android16":
        return
    if health is None:
        health = android_health()
    if not (health.get("qemu_running") and health.get("boot_completed")):
        return
    raw = _read_readiness_raw()
    if raw and raw.get("system") == "android" and raw.get("ready"):
        return
    if raw and raw.get("system") == "android" and not raw.get("ready") \
            and not STATE["adopted"]:
        return  # arrange still driving a fresh launch
    rect = raw.get("rect") if raw and raw.get("system") == "android" \
        else None
    write_readiness("android", "android16", "ready", 100, True,
                    at=STATE["since"] or time.time(), rect=rect)


def readiness():
    """Launch lifecycle milestones for the loading-overlay gate.

    Single-active-session lifecycle (Dec 16, 2026): launching while
    another system runs stops the previous one, verifies it is gone,
    cools down, then starts the next — percent reflects those real
    phases (stopping-previous -> cooldown -> launching -> ready) and
    is capped below 100 until ready, for EVERY system, so the
    overlay never vanishes early or reveals desktop clutter. Idle /
    stale state reports ready so desktop streaming is never blocked
    by an old launch. The rect (Android phone window, fractions of
    the capture) drives client-side input confinement.
    """
    maybe_adopt_android("readiness-poll")
    reconcile_readiness()
    data = _read_readiness_raw()
    if data and data.get("system") == "android" and data.get("ready") \
            and proc_state("qemu-system-x86_64") is False:
        # Emulator died/was idle-stopped after readiness said ready:
        # never keep reporting ready, or the overlay leaves a live
        # host-desktop stream where Android used to be.
        return {"ok": True, "system": "android", "game": "android16",
                "ready": False, "percent": 0, "stage": "stopped",
                "at": time.time(),
                "error": "Android stopped — tap Retry to launch it again."}
    if data is None:
        return {"ok": True, "ready": True, "percent": 100, "stage": "idle"}
    if not data.get("system") or data.get("ready"):
        data.setdefault("percent", 100)
        return {"ok": True, **data}
    age = time.time() - float(data.get("at") or 0)
    if age > 360:  # stale failed launch must not block the desktop
        return {"ok": True, "ready": True, "percent": 100,
                "stage": "stale", "error": data.get("error")}
    data["percent"] = min(int(data.get("percent") or 0), 95)
    return {"ok": True, **data}


# ---------------- session/capture recovery watchdog ----------------
# Dec 16, 2026: Andrew closed Windows App (RDP) mid-stream. His Owner
# session stayed behind as a disconnected RDP session while Sunshine
# captured the console session (logon desktop) — stutter, then black.
# The game never died; capture and game were in different sessions.
# Recovery is tscon <owner-session> /dest:console, which moves the
# disconnected session onto the physical console without killing
# anything in it; SunshineService then respawns Sunshine inside it
# (verified live that night). This watchdog makes that automatic:
# detect the split during an active stream, rebind, verify Sunshine
# landed in the console session, restart SunshineService once if it
# did not, and report truthfully in /status the whole time. Bounded
# attempts with cooldown — never a silent hang or a retry storm.
SESSION_USER = "Owner"
_KNOWN_SESSIONS = {"console", "services", "rdp-tcp"}


def parse_qwinsta(text):
    """qwinsta output -> [{name, user, id, state}]. Pure, for tests."""
    sessions = []
    for line in text.splitlines():
        tokens = line.replace(">", " ").split()
        if len(tokens) < 3 or not tokens[-2].isdigit():
            continue
        sid, state = int(tokens[-2]), tokens[-1]
        head = tokens[:-2]
        if len(head) >= 2:
            name, user = head[0], head[1]
        elif head and (head[0] in _KNOWN_SESSIONS
                       or head[0].startswith("rdp-tcp")):
            name, user = head[0], None
        elif head:
            name, user = None, head[0]
        else:
            name, user = None, None
        sessions.append({"name": name, "user": user, "id": sid,
                         "state": state})
    return sessions


def recovery_decision(sessions, stream_active):
    """What to do about the session topology. Pure, for tests.

    Returns ("ok"|"warn-rdp"|"tscon"|"idle", session_id_or_None).
    Never yanks a session Andrew is actively RDP'd into — that gets a
    truthful warning instead; recovery fires once he disconnects.
    """
    console = next((x for x in sessions if x["name"] == "console"), None)
    owner = next((x for x in sessions if x["user"] == SESSION_USER), None)
    if console and console["user"] == SESSION_USER \
            and console["state"] == "Active":
        return ("ok", console["id"])
    if not stream_active or owner is None:
        return ("idle", None)
    if owner["state"] == "Active":
        return ("warn-rdp", owner["id"])
    return ("tscon", owner["id"])


def _sessions():
    out = subprocess.run(["qwinsta"], capture_output=True, text=True,
                         timeout=10).stdout
    return parse_qwinsta(out)


def _sunshine_session():
    """Session id Sunshine is running in, or None."""
    try:
        out = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq sunshine.exe", "/V",
             "/FO", "CSV", "/NH"], capture_output=True, text=True,
            timeout=10).stdout
        for line in out.splitlines():
            parts = [c.strip('"') for c in line.split('","')]
            # CSV /V columns: Image, PID, Session Name, Session#, ...
            if len(parts) > 3 and parts[0].lower() == "sunshine.exe" \
                    and parts[3].isdigit():
                return int(parts[3])
    except Exception:
        pass
    return None


def _stream_active():
    return bool(STATE["running"] or os.path.exists(GPU_FLAG)
                or any(proc_running(n) for n in KILL))


def _set_recovery(state, detail, attempts=None):
    STATE["recovery"] = {
        "state": state, "detail": detail, "at": time.time(),
        "attempts": STATE["recovery"]["attempts"]
        if attempts is None else attempts}


def _recover(sid):
    """tscon the disconnected Owner session to console; verify
    Sunshine follows. Returns True when capture is rebound."""
    _set_recovery("recovering",
                  f"Stream session split from console — rebinding "
                  f"session {sid} to the console (game keeps running)…",
                  STATE["recovery"]["attempts"] + 1)
    run = subprocess.run(["tscon", str(sid), "/dest:console"],
                         capture_output=True, text=True, timeout=20)
    if run.returncode != 0:
        _set_recovery("failed",
                      f"Session rebind failed (tscon exit "
                      f"{run.returncode}). Close Windows App, then "
                      f"reopen the stream; if still black, restart "
                      f"the session from the hub.")
        return False
    deadline = time.time() + 25
    restarted = False
    while time.time() < deadline:
        sessions = _sessions()
        action, console_id = recovery_decision(sessions, True)
        if action == "ok" and _sunshine_session() == console_id:
            _set_recovery("recovered",
                          "Stream recovered — session rebound to the "
                          "console, Sunshine capturing it again. "
                          "Refresh the stream tab if it stays black.")
            return True
        if action == "ok" and not restarted \
                and time.time() > deadline - 15:
            # Console is right but Sunshine did not follow: restart
            # the service once (game/session untouched).
            restarted = True
            subprocess.run(["net", "stop", "SunshineService"],
                           capture_output=True, text=True, timeout=30)
            subprocess.run(["net", "start", "SunshineService"],
                           capture_output=True, text=True, timeout=30)
        time.sleep(2)
    _set_recovery("failed",
                  "Session rebound but Sunshine did not come back "
                  "within 25 s. Refresh the stream; if still black, "
                  "restart Sunshine from the PC.")
    return False


def session_watchdog():
    fails = 0
    while True:
        try:
            action, sid = recovery_decision(_sessions(), _stream_active())
            if action == "ok":
                if STATE["recovery"]["state"] in ("warn-rdp",):
                    _set_recovery("idle", None, 0)
                fails = 0
            elif action == "warn-rdp":
                _set_recovery(
                    "warn-rdp",
                    "Windows App (RDP) is connected — it steals the "
                    "display/audio from the stream (double audio, "
                    "black capture). Close Windows App and the "
                    "stream recovers automatically.", 0)
            elif action == "tscon" and fails < 3:
                if _recover(sid):
                    fails = 0
                else:
                    fails += 1
                    time.sleep(60)  # cooldown, no retry storm
            elif action == "tscon":
                time.sleep(300)
                fails = 0
        except Exception:
            pass
        time.sleep(5)



def note_activity(reason):
    STATE["last_activity"] = time.time()
    STATE["last_activity_reason"] = reason


def stream_client_connected(netstat_text=None):
    """True when a Moonlight stream is actually attached.

    An active session always holds an established TCP connection to
    MoonlightWeb (:8080, the browser WebSocket) and/or Sunshine RTSP
    (:48010). No connection = nobody is watching, however long the
    emulator process has been alive."""
    if netstat_text is None:
        try:
            netstat_text = subprocess.run(
                ["netstat", "-ano"], capture_output=True, text=True,
                timeout=10).stdout
        except Exception:
            return False
    for line in netstat_text.splitlines():
        parts = line.split()
        if len(parts) < 4 or parts[0] != "TCP" or parts[3] != "ESTABLISHED":
            continue
        local = parts[1].rsplit(":", 1)[-1]
        if local.isdigit() and int(local) in STREAM_PORTS:
            return True
    return False


def idle_decision(running, last_activity, now, stream_connected):
    """Pure decision for tests: 'activity' | 'stop' | 'wait'."""
    if not running or running.split("/")[0] not in IDLE_STOP_SYSTEMS:
        return "wait"
    if stream_connected:
        return "activity"
    if last_activity is None:
        return "wait"
    if now - last_activity >= IDLE_STOP_SECONDS:
        return "stop"
    return "wait"


def idle_watchdog():
    while True:
        try:
            if not STATE["running"]:
                # An orphan must come under idle ownership even if
                # nobody polls /status (adoption grants the grace).
                maybe_adopt_android("idle-watchdog")
            running = STATE["running"]
            if running and running.split("/")[0] in IDLE_STOP_SYSTEMS:
                decision = idle_decision(
                    running, STATE["last_activity"], time.time(),
                    stream_client_connected())
                if decision == "activity":
                    note_activity("stream-connected")
                elif decision == "stop":
                    idle_for = int(time.time() - STATE["last_activity"])
                    result = stop()
                    STATE["idle_stop"] = {
                        "at": time.time(), "system": running,
                        "idle_for_s": idle_for, "result": result}
                    try:
                        with open(os.path.join(ROOT, "idle-stop.log"),
                                  "a", encoding="utf-8") as fh:
                            fh.write("%s idle-stop %s after %ds idle "
                                     "(last activity: %s) -> %s\n" % (
                                         time.strftime("%Y-%m-%d %H:%M:%S"),
                                         running, idle_for,
                                         STATE["last_activity_reason"],
                                         json.dumps(result)))
                    except OSError:
                        pass
        except Exception:
            pass
        time.sleep(15)


# Android truthful health (Andrew Dec 29, 2026): the emulator/AVD
# live on Y:, a USB Sabrent SSD. If that SSD is unplugged, or the
# guest restored a frozen snapshot and never finished booting
# (Dec 27 guest clock, Digital Wellbeing ANR, still "running"
# Dec 29), /status must say hung/storage-missing, never plain
# running. boot_completed via adb is the guest-alive proof;
# cached so /status stays cheap, bounded so a hung guest cannot
# hang the agent.
ANDROID_AVD = r"Y:\Android\avd\AndrewAndroid.avd"
ANDROID_ADB = r"Y:\Android\Sdk\platform-tools\adb.exe"
_health_cache = {"at": 0, "value": None}


def android_health():
    now = time.time()
    if _health_cache["value"] and now - _health_cache["at"] < 10:
        return _health_cache["value"]
    storage = os.path.isdir(ANDROID_AVD)
    qemu = proc_state("qemu-system-x86_64")
    boot = None
    if qemu is not False and storage and os.path.exists(ANDROID_ADB):
        try:
            out = subprocess.run(
                [ANDROID_ADB, "shell", "getprop", "sys.boot_completed"],
                capture_output=True, text=True, timeout=6).stdout.strip()
            boot = out == "1"
        except Exception:
            boot = False
    since = STATE["since"] or 0
    age = now - since if since else 0
    if not storage:
        state = "storage-missing"
        detail = "Y: SSD / AVD not visible"
    elif qemu is False:
        state, detail = "off", None
    elif boot:
        state, detail = "running", None
    elif qemu is None:
        state, detail = "booting", "process probe timed out; guest not proven dead"
    elif age > 360:
        state = "hung"
        detail = f"boot_completed not set after {int(age // 60)} min"
    else:
        state, detail = "booting", None
    value = {"state": state, "storage_present": storage,
             "qemu_running": qemu, "boot_completed": boot,
             "detail": detail}
    _health_cache.update(at=now, value=value)
    return value


# Bounded stream-session repair (Dec 30, 2026): when auth + host
# readiness are fine but no video frame ever arrives, reloading the
# iframe alone cannot fix a wedged Sunshine/MoonlightWeb session.
# /repair relaunches that session layer WITHOUT killing the
# emulator: adopt/reconcile first, restart SunshineService, start
# MoonlightWeb via its task only if it is down, verify both plus
# qemu afterwards. Capped (3 per 10 min, 20 s dedupe) so parent +
# overlay watchdogs together cannot restart-storm the PC.
REPAIR_CAP = 3
REPAIR_WINDOW_SECONDS = 600
REPAIR_MIN_INTERVAL_SECONDS = 20
_REPAIR_LOCK = threading.Lock()
_REPAIR_TIMES = []


def repair_decision(times, now):
    """Pure: ('repair'|'recent'|'capped', retry_after_s)."""
    recent = [t for t in times if now - t < REPAIR_WINDOW_SECONDS]
    if recent and now - recent[-1] < REPAIR_MIN_INTERVAL_SECONDS:
        return "recent", max(
            1, int(REPAIR_MIN_INTERVAL_SECONDS - (now - recent[-1])))
    if len(recent) >= REPAIR_CAP:
        return "capped", max(
            1, int(REPAIR_WINDOW_SECONDS - (now - recent[0])))
    return "repair", 0


def repair(reason="retry"):
    adopted = maybe_adopt_android("repair")
    reconcile_readiness()
    if proc_state("qemu-system-x86_64") is False:
        # Restarting Sunshine cannot revive a stopped emulator and
        # must not claim success over a host-desktop stream; the
        # parent relaunches Android instead.
        return {"ok": False, "android_stopped": True,
                "adopted": adopted or STATE["adopted"],
                "running": STATE["running"], "qemu_running": False,
                "error": "Android is stopped — relaunch it instead "
                         "of repairing the stream."}, 409
    note_activity("repair")
    now = time.time()
    with _REPAIR_LOCK:
        decision, retry_after = repair_decision(_REPAIR_TIMES, now)
        if decision == "repair":
            _REPAIR_TIMES[:] = [t for t in _REPAIR_TIMES
                                if now - t < REPAIR_WINDOW_SECONDS]
            _REPAIR_TIMES.append(now)
        attempts = len([t for t in _REPAIR_TIMES
                        if now - t < REPAIR_WINDOW_SECONDS])
    base = {"adopted": adopted or STATE["adopted"],
            "running": STATE["running"], "attempts": attempts,
            "qemu_running": proc_running("qemu-system-x86_64")}
    if decision == "recent":
        # Parent + overlay both firing is one repair, not two.
        return {**base, "ok": True, "deduped": True,
                "retry_after": retry_after,
                "detail": "Repair already ran seconds ago; "
                          "reconnecting to the relaunched session."}, 200
    if decision == "capped":
        STATE["repair"] = {
            "state": "capped",
            "detail": "Stream repair cap reached (3 per 10 min) — "
                      "not restarting Sunshine again. Check "
                      "FREEHPGAMER, or wait and retry.",
            "at": now, "attempts": attempts}
        return {**base, "ok": False, "capped": True,
                "retry_after": retry_after,
                "error": STATE["repair"]["detail"]}, 429
    actions = []
    STATE["repair"] = {"state": "repairing",
                       "detail": "Relaunching Sunshine/MoonlightWeb "
                                 "session (emulator untouched)…",
                       "at": now, "attempts": attempts}
    if attempts <= 1 and proc_running("sunshine") and \
            proc_running("MoonlightWeb"):
        # First repair is reload-only (Dec 31, 2026): the stream runs
        # through MoonlightWeb's native host, not Sunshine, and
        # restarting SunshineService marked the host offline + tore
        # down the virtual display while the page was relaunching.
        # The overlay reload (now keeping its #go= alias) is the fix;
        # a second repair in the window still restarts Sunshine.
        actions.append("session-healthy-reload-only")
    else:
        # SunshineService respawns Sunshine in the console session;
        # the emulator/game processes are never in this path.
        subprocess.run(["net", "stop", "SunshineService"],
                       capture_output=True, text=True, timeout=30)
        run = subprocess.run(["net", "start", "SunshineService"],
                             capture_output=True, text=True, timeout=30)
        actions.append("sunshine-service-restarted"
                       if run.returncode == 0 else
                       f"sunshine-service-start-exit-{run.returncode}")
    if not proc_running("MoonlightWeb"):
        run = subprocess.run(["schtasks", "/run", "/tn", "MoonlightWeb"],
                             capture_output=True, text=True, timeout=20)
        actions.append("moonlightweb-task-started"
                       if run.returncode == 0 else
                       f"moonlightweb-task-exit-{run.returncode}")
    deadline = time.time() + 15
    while time.time() < deadline and not (
            proc_running("sunshine") and proc_running("MoonlightWeb")):
        time.sleep(1)
    _health_cache.update(at=0, value=None)
    health = android_health()
    sunshine = proc_running("sunshine")
    moonlightweb = proc_running("MoonlightWeb")
    ok = sunshine and moonlightweb
    STATE["repair"] = {
        "state": "repaired" if ok else "failed",
        "detail": ("Stream session relaunched; emulator kept "
                   "running. Reconnecting…" if ok else
                   "Repair ran but Sunshine/MoonlightWeb did not "
                   "both come back within 15 s. Check FREEHPGAMER."),
        "at": time.time(), "attempts": attempts}
    try:
        with open(os.path.join(ROOT, "repair.log"), "a",
                  encoding="utf-8") as fh:
            fh.write("%s repair (%s) actions=%s sunshine=%s mw=%s "
                     "qemu=%s boot=%s\n" % (
                         time.strftime("%Y-%m-%d %H:%M:%S"), reason,
                         ",".join(actions), sunshine, moonlightweb,
                         health["qemu_running"],
                         health["boot_completed"]))
    except OSError:
        pass
    return {**base, "ok": ok, "actions": actions,
            "sunshine": sunshine, "moonlightweb": moonlightweb,
            "qemu_running": health["qemu_running"],
            "boot_completed": health["boot_completed"],
            "readiness": readiness(),
            "detail": STATE["repair"]["detail"]}, (200 if ok else 502)


def status():
    games = []
    for system in CATALOG["systems"]:
        for game in system["games"]:
            path = game.get("path") or ""
            size = os.path.getsize(path) if path and os.path.exists(path) else 0
            expected = game.get("size_bytes") or 0
            games.append({"system": system["id"], "game": game["id"],
                          "present": bool(path) and size > 0 and size >= expected,
                          "size": size, "expected": expected})
    health = android_health()
    if STATE["running"] == "android/android16" and health["qemu_running"] is False:
        # Process gone (killed/crashed/SSD yanked): state must not
        # keep claiming Android is running.
        STATE["running"] = None
        STATE["since"] = None
        STATE["adopted"] = False
        _persist_state()
        try:
            os.remove(GPU_FLAG)
        except OSError:
            pass
    # Orphaned boot-completed emulator: adopt so running/readiness/
    # idle/GPU-flag agree again (Dec 30, 2026 19% stall).
    maybe_adopt_android("status-poll", health)
    reconcile_readiness(health)
    return {"ok": True, "version": CATALOG["version"], "gpu": gpu_info(),
            "android_health": health, "adopted": STATE["adopted"],
            "repair": STATE["repair"],
            "running": STATE["running"], "since": STATE["since"],
            "gpu_flag": os.path.exists(GPU_FLAG),
            "gyro_clients": STATE["gyro_clients"], "gyro_packets": STATE["gyro_packets"],
            "idle": {"timeout_s": IDLE_STOP_SECONDS,
                     "last_activity": STATE["last_activity"],
                     "last_activity_reason": STATE["last_activity_reason"],
                     "idle_for_s": (int(time.time() - STATE["last_activity"])
                                    if STATE["last_activity"] else None),
                     "last_idle_stop": STATE["idle_stop"]},
            "steam_games": steam_games(), "stream_url": stream_url(),
            "virtual_display": virtual_display(),
            "readiness": readiness(), "recovery": STATE["recovery"],
            "moonlightweb": proc_running("MoonlightWeb"),
            "sunshine": proc_running("sunshine"),
            "games": games}


def _persist_state():
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as fh:
            json.dump({"running": STATE["running"],
                       "since": STATE["since"]}, fh)
    except OSError:
        pass


def _load_state():
    """Agent restart must not forget a live session (status mismatch
    Dec 16, 2026: emulator/Cemu alive, agent said something else)."""
    try:
        data = json.load(open(STATE_FILE, encoding="utf-8-sig"))
    except Exception:
        data = {}
    running = data.get("running")
    if running:
        system_id = running.split("/")[0]
        spec = LAUNCH.get(running) or LAUNCH.get(system_id) or {}
        if spec.get("proc") and proc_running(spec["proc"]):
            STATE["running"] = running
            STATE["since"] = data.get("since")
            # Idle-stop grace: a restored session gets a full
            # 5 minutes to reattach a stream after agent restart.
            note_activity("agent-restart-grace")
            reconcile_readiness()
            return
    # state.json null/missing but the emulator is alive and booted:
    # adopt it at startup instead of orphaning it (Dec 30, 2026).
    maybe_adopt_android("agent-startup")


def kill_and_verify(names, timeout=15):
    """taskkill each name, then VERIFY the process is actually gone
    (termination-incomplete bug Dec 16, 2026: MK8 survived an MK7
    launch and sat under the Azahar window). Returns (killed,
    still_running)."""
    killed = []
    for name in names:
        if not proc_running(name):
            continue
        run = subprocess.run(["taskkill", "/IM", f"{name}.exe", "/F"],
                             capture_output=True, text=True, timeout=15)
        if run.returncode == 0:
            killed.append(name)
    deadline = time.time() + timeout
    still = [n for n in names if proc_running(n)]
    while still and time.time() < deadline:
        time.sleep(0.5)
        still = [n for n in names if proc_running(n)]
    if still:  # one retry, then report truthfully
        for name in still:
            subprocess.run(["taskkill", "/IM", f"{name}.exe", "/F"],
                           capture_output=True, text=True, timeout=15)
        deadline = time.time() + 5
        while still and time.time() < deadline:
            time.sleep(0.5)
            still = [n for n in names if proc_running(n)]
    return killed, still


def prepare_azahar_config():
    """3DS = ONE display with both screens embedded (Andrew, Dec 16,
    2026), never two separate windows: enforce single-window mode +
    fullscreen in qt-config.ini before launch. Azahar rewrites the
    config on clean exit; force-kill lifecycle preserves ours."""
    cfg = os.path.join(os.path.expanduser("~"), "AppData", "Roaming",
                       "Azahar", "config", "qt-config.ini")
    try:
        text = open(cfg, encoding="utf-8", errors="ignore").read()
    except OSError:
        return
    new = re.sub(r"(?m)^singleWindowMode=false$", "singleWindowMode=true", text)
    new = re.sub(r"(?m)^fullscreen=false$", "fullscreen=true", new)
    if new != text:
        try:
            with open(cfg + ".bak-fleet", "w", encoding="utf-8") as fh:
                fh.write(text)
            with open(cfg, "w", encoding="utf-8") as fh:
                fh.write(new)
        except OSError:
            pass


def launch(system_id, game_id, cold=False):
    system, game = find_game(system_id, game_id)
    if system_id == "steam" and game_id.startswith("app") and game_id[3:].isdigit():
        # Dynamic per-game button for any installed Steam title.
        system = {"id": "steam"}
        game = {"id": game_id, "path": ""}
        spec = {"exe": r"C:\Program Files (x86)\Steam\Steam.exe",
                "args": ["-applaunch", game_id[3:]], "proc": "steam"}
    elif not system:
        return {"ok": False, "error": f"unknown system/game {system_id}/{game_id}"}
    else:
        spec = LAUNCH.get(f"{system_id}/{game_id}", LAUNCH[system_id])
    path = game.get("path") or ""
    if path and (not os.path.exists(path)
                 or os.path.getsize(path) < (game.get("size_bytes") or 0)):
        return {"ok": False, "error": f"game file still copying to PC: {path}"}
    if not os.path.exists(spec["exe"]):
        return {"ok": False, "error": f"launcher exe missing: {spec['exe']}"}
    if system_id == "android" and not os.path.isdir(ANDROID_AVD):
        return {"ok": False, "error": (
            "Android storage missing: Y: SSD with the emulator/AVD "
            "is not visible on FREEHPGAMER. Replug it and retry.")}
    if system_id == "android" and not cold:
        # Already-booted emulator (owned or orphaned): resume it.
        # Relaunching the wrapper over a live qemu is how the
        # Dec 30, 2026 orphan state got created/kept.
        health = android_health()
        if maybe_adopt_android("launch-resume", health) or (
                STATE["running"] == "android/android16"
                and health["boot_completed"]):
            note_activity("launch-resume")
            # Fast resume (Jan 1, 2027 evening): backing out and
            # re-entering reset readiness to 55% and re-ran the
            # whole arrange, so resume "took forever" and the
            # percent restarted. If readiness is already ready
            # with a rect and the guard updated it recently, the
            # session is still confined -- resume instantly.
            raw = _read_readiness_raw() or {}
            if (raw.get("system") == "android" and raw.get("ready")
                    and raw.get("rect")
                    and time.time() - (raw.get("updated") or 0) < 180):
                return {"ok": True, "launched": "android/android16",
                        "adopted": STATE["adopted"], "resumed": True,
                        "fast_resume": True,
                        "note": "Android already running, booted and "
                                "confined — instant resume."}
            # Re-arm arrange/confinement: the old guard may have
            # exited (4-min bound, crash, idle-stop race) leaving a
            # stale rect and an unconfined host desktop. launcher.ps1
            # sees qemu already running, skips the exe, and starts a
            # fresh arrange guard for the current capture topology.
            resume_at = time.time()
            # Fresh not-ready gate BEFORE the page opens the stream:
            # stale ready=100 from the last topology revealed the
            # host desktop on Jan 1, 2027 while the emulator sat on
            # the physical panel. Arrange re-verifies capture fill,
            # focus and confinement, then flips ready.
            write_readiness("android", "android16", "starting", 55,
                            False, at=resume_at)
            try:
                with open(REQUEST, "w", encoding="utf-8") as fh:
                    json.dump({"exe": spec["exe"], "args": [],
                               "system": "android", "game": "android16",
                               "at": resume_at,
                               "proc": spec["proc"]}, fh)
                subprocess.run(["schtasks", "/run", "/tn",
                                "CloudGamingLaunch"],
                               capture_output=True, text=True, timeout=20)
            except Exception:
                pass
            return {"ok": True, "launched": "android/android16",
                    "adopted": STATE["adopted"], "resumed": True,
                    "note": "Android already running and booted — "
                            "resuming the live emulator."}
    with LAUNCH_LOCK:
        LAUNCH_GEN[0] += 1
        gen = LAUNCH_GEN[0]
    launch_at = time.time()
    note_activity("launch")
    write_readiness(system_id, game_id, "stopping-previous", 10, False,
                    at=launch_at)
    threading.Thread(target=_launch_lifecycle,
                     args=(gen, system_id, game_id, spec, path, launch_at,
                           cold),
                     daemon=True).start()
    return {"ok": True, "launched": f"{system_id}/{game_id}",
            "note": "Stopping previous, cooldown, then launching — "
                    "watch the loading percent."}


def _launch_lifecycle(gen, system_id, game_id, spec, path, launch_at, cold=False):
    """Single-active-session enforcement: stop previous -> verify
    gone -> cooldown -> start next -> verify process -> ready (the
    focus-guard / arrange script flips ready when the game window
    is foreground-verified; Android arrange drives boot percent)."""
    def superseded():
        return gen != LAUNCH_GEN[0]

    target = f"{system_id}/{game_id}"
    already = (STATE["running"] == target
               and proc_running(spec["proc"]))
    # Stop every other emulator/game (Steam deliberately survives:
    # downloads must not be interrupted; a Steam target still stops
    # the emulators so only one session owns the GPU/screen).
    others = [n for n in KILL if n != spec["proc"]]
    if cold and system_id == "android":
        # Hung guest: kill the emulator itself, then cold-boot
        # without restoring the frozen snapshot.
        others = list(KILL)
        already = False
    killed, still = kill_and_verify(others)
    if superseded():
        return
    if still:
        write_readiness(system_id, game_id, "error", 20, False,
                        error=("Previous session would not stop: "
                               + ", ".join(still)
                               + ". Tap Stop game, then relaunch."),
                        at=launch_at)
        return
    write_readiness(system_id, game_id, "cooldown", 30, False,
                    at=launch_at)
    time.sleep(2)  # cooldown: GPU/display settle before next start
    if superseded():
        return
    write_readiness(system_id, game_id, "launching", 50, False,
                    at=launch_at)
    if system_id == "azahar":
        prepare_azahar_config()
    args = [a.format(path=path) for a in spec["args"]]
    if cold and system_id == "android":
        args = ["cold"]
    with open(REQUEST, "w", encoding="utf-8") as fh:
        json.dump({"exe": spec["exe"], "args": args, "system": system_id,
                   "game": game_id, "at": launch_at,
                   "proc": spec["proc"]}, fh)
    os.makedirs(r"C:\AI", exist_ok=True)
    with open(GPU_FLAG, "w") as fh:  # Folding@home watchdog yields the GPU
        fh.write("cloud-gaming\n")
    run = subprocess.run(["schtasks", "/run", "/tn", "CloudGamingLaunch"],
                         capture_output=True, text=True, timeout=20)
    if run.returncode != 0:
        write_readiness(system_id, game_id, "error", 55, False,
                        error=f"scheduled task failed: {run.stdout} {run.stderr}",
                        at=launch_at)
        return
    STATE["running"] = target
    STATE["since"] = time.time()
    STATE["adopted"] = False
    _persist_state()
    # Verify the process actually appears (truthful percent).
    deadline = time.time() + 60
    while time.time() < deadline and not superseded():
        if proc_running(spec["proc"]):
            break
        time.sleep(0.5)
    else:
        if not superseded():
            write_readiness(system_id, game_id, "error", 70, False,
                            error=(f"{spec['proc']} did not start within "
                                   "60 seconds. Check FREEHPGAMER."),
                            at=launch_at)
        return
    if superseded():
        return
    if system_id == "android":
        return  # arrange-android.ps1 drives 55->100 + rect + guard
    if system_id in ("steam", "epic"):
        # No confinement for desktop-class sessions; process-verified
        # is ready. (Input confinement applies to game systems.)
        write_readiness(system_id, game_id, "ready", 100, True,
                        at=launch_at)
        return
    write_readiness(system_id, game_id, "window-wait", 80, False,
                    at=launch_at)
    # focus-guard.ps1 flips ready when the window is foreground.
    # Backstop: if the guard never reports, say so honestly instead
    # of faking 100 (overlay shows the error + show-anyway).
    deadline = time.time() + 90
    while time.time() < deadline and not superseded():
        try:
            data = _read_readiness_raw() or {}
        except Exception:
            data = {}
        if data.get("ready") and data.get("at") == launch_at:
            return
        if not proc_running(spec["proc"]):
            write_readiness(system_id, game_id, "error", 85, False,
                            error=f"{spec['proc']} exited during launch.",
                            at=launch_at)
            STATE["running"] = None
            STATE["since"] = None
            STATE["adopted"] = False
            _persist_state()
            return
        time.sleep(1)
    if not superseded():
        write_readiness(system_id, game_id, "error", 90, False,
                        error=("Game is running but its window was not "
                               "focus-verified within 90 seconds."),
                        at=launch_at)


def stop():
    with LAUNCH_LOCK:
        LAUNCH_GEN[0] += 1  # cancel any in-flight lifecycle
    killed, still = kill_and_verify(KILL)
    if still:
        write_readiness(STATE["running"].split("/")[0]
                        if STATE["running"] else None,
                        None, "error", 50, False,
                        error=("Stop incomplete — still running: "
                               + ", ".join(still)))
        return {"ok": False, "killed": killed, "still_running": still}
    try:
        os.remove(GPU_FLAG)
    except OSError:
        pass
    # Session-scoped display wake (Andrew Dec 17): VIDEOIDLE was
    # zeroed only for the session; restore normal 5-min sleep so
    # the display sleeps at night (no bathroom blinding). Wake
    # script also restores; this covers it being killed.
    for kind in ("ac", "dc"):
        subprocess.run(["powercfg", "/change",
                        f"monitor-timeout-{kind}", "5"],
                       capture_output=True, timeout=15)
    STATE["running"] = None
    STATE["since"] = None
    STATE["adopted"] = False
    _persist_state()
    write_readiness(None, None, "idle", 100, True)
    return {"ok": True, "killed": killed, "still_running": []}


# ---------------- DSU (Cemuhook) gyro bridge ----------------
class DSU:
    """Listens on UDP 26760 for emulator requests; streams motion data back."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("0.0.0.0", DSU_PORT))
        self.clients = {}  # addr -> last request time
        self.counter = 0
        self.lock = threading.Lock()
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        while True:
            try:
                data, addr = self.sock.recvfrom(2048)
            except OSError:
                return
            if len(data) >= 20 and data[:4] == b"DSUC":
                with self.lock:
                    self.clients[addr] = time.time()
                    STATE["gyro_clients"] = len(self.clients)

    def send_motion(self, ax, ay, az, gx, gy, gz):
        """Accel in g, gyro in deg/s (phone axes remapped for landscape)."""
        with self.lock:
            now = time.time()
            self.clients = {a: t for a, t in self.clients.items() if now - t < 10}
            addrs = list(self.clients)
            STATE["gyro_clients"] = len(addrs)
        if not addrs:
            return
        self.counter += 1
        payload = struct.pack("<I", 0x100002)          # data message
        payload += bytes([0, 2, 2, 1])                  # slot, connected, full gyro, USB
        payload += b"\x00\x11\x22\x33\x44\x55"          # MAC
        payload += bytes([5, 1])                        # battery full, active
        payload += struct.pack("<I", self.counter)
        payload += bytes(4)                             # buttons1/2, PS, touch
        payload += bytes([128, 128, 128, 128])          # sticks centered
        payload += bytes(12)                            # analog dpad/buttons
        payload += bytes(12)                            # two touch points (inactive)
        payload += struct.pack("<Q", int(time.time() * 1_000_000))
        payload += struct.pack("<fff", ax, ay, az)
        payload += struct.pack("<fff", gx, gy, gz)
        header = b"DSUS" + struct.pack("<HHI", 1001, len(payload), 0)
        header += struct.pack("<I", 0xC10D6A11)         # server id
        packet = header + payload
        crc = binascii.crc32(packet) & 0xFFFFFFFF
        packet = packet[:8] + struct.pack("<I", crc) + packet[12:]
        for addr in addrs:
            try:
                self.sock.sendto(packet, addr)
                STATE["gyro_packets"] += 1
            except OSError:
                pass



class EmulatorSensors:
    """Phone gravity -> Android emulator accelerometer (Dec 16, 2026).

    Andrew: mobile-to-mobile is the point ("essentially having a 2 in 1
    phone"), so rotating the phone should rotate Android. The emulator
    console accepts `sensor set acceleration x:y:z`; Android's own
    auto-rotate then decides per app, so landscape-locked games keep
    their lock and portrait apps follow the phone. iOS reports gravity
    pointing down (-9.8 on the down axis); Android's accelerometer
    reports the reaction force (+9.8 up), hence the negation.
    Throttled to 10 Hz; silently absent when no emulator is running.
    """
    def __init__(self):
        self.sock = None
        self.last = 0.0
        self.lock = threading.Lock()

    def _connect(self):
        token_path = os.path.join(os.path.expanduser("~"),
                                  ".emulator_console_auth_token")
        token = open(token_path, encoding="utf-8").read().strip()
        sock = socket.create_connection(("127.0.0.1", 5554), timeout=3)
        sock.recv(4096)
        sock.sendall(f"auth {token}\n".encode())
        sock.recv(4096)
        self.sock = sock

    def send_gravity(self, ax, ay, az):
        now = time.time()
        if now - self.last < 0.1:
            return
        self.last = now
        with self.lock:
            try:
                if self.sock is None:
                    self._connect()
                self.sock.sendall(
                    f"sensor set acceleration {-ax:.3f}:{-ay:.3f}:{-az:.3f}\n".encode())
                self.sock.settimeout(0.05)
                try:
                    self.sock.recv(4096)
                except OSError:
                    pass
            except OSError:
                self.sock = None


EMULATOR_SENSORS = EmulatorSensors()


DSU_BRIDGE = None  # created in main; tests import packet builder via class


# ---------------- HTTP + minimal WebSocket ----------------
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self):
        if self.path == "/android-state":
            # Lightweight mutual-exclusion probe (Andrew Dec 30):
            # full /status scans GPU/Steam/displays and can time
            # out under load, which blocked Windows VM start.
            # This is one tasklist check; qemu is the truth.
            qemu = proc_state("qemu-system-x86_64")
            self._json({"ok": True, "running": STATE["running"],
                        "qemu_running": qemu,
                        "android_health": {
                            "state": ("running" if qemu else
                                      "off" if qemu is False else "booting"),
                            "qemu_running": qemu}})
        elif self.path == "/status":
            self._json(status())
        elif self.path == "/readiness":
            self._json(readiness())
        elif self.path == "/gyro" and self.headers.get("Upgrade", "").lower() == "websocket":
            self._gyro_ws()
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            body = {}
        if self.path == "/launch":
            # Explicit-intent gate (Andrew Dec 30, 2026): a stale
            # restored page/watchdog must never boot Android. Only
            # a Launch/Resume/Retry click sends explicit=true.
            if body.get("system") == "android" and body.get("explicit") is not True:
                self._json({"ok": False, "error": "Android launch requires an explicit Launch/Retry click"}, 403)
            else:
                self._json(launch(body.get("system", ""), body.get("game", ""), bool(body.get("cold"))))
        elif self.path == "/stop":
            self._json(stop())
        elif self.path == "/autopair":
            obj, code = autopair_pin()
            self._json(obj, code)
        elif self.path == "/repair":
            # Bounded no-frame recovery: relaunch Sunshine/MW
            # session, never kill the emulator (Dec 30, 2026).
            obj, code = repair(str(body.get("reason") or "retry")[:40])
            self._json(obj, code)
        elif self.path == "/diag":
            # Overlay diagnostic beacon (Dec 17, 2026 white page):
            # Andrew's iPhone loaded the stream shell but no stream
            # session ever started and no auth fetch reached
            # MoonlightWeb, so server logs alone could not say where
            # the page stalled. The overlay beacons its own state
            # here; bounded fields only, never credentials/PINs.
            try:
                if body.get("ev") == "heartbeat" and body.get("done") \
                        and (body.get("videoW") or 0) > 0:
                    note_activity("overlay-heartbeat")
                elif body.get("streamReady"):
                    note_activity("overlay-stream-ready")
                keep = {k: body.get(k) for k in (
                    "ev", "ver", "system", "authOk", "done",
                    "streamReady", "mwBooted", "videoW", "videoH",
                    "readyState", "pinVisible", "gateStage",
                    "gateFailures", "display", "rect",
                    "autopairWhy", "attempts", "pct", "ua",
                    "noFrameMs", "repairAttempts")
                    if k in body}
                with open(os.path.join(ROOT, "overlay-diag.log"),
                          "a", encoding="utf-8") as f:
                    f.write("%s %s\n" % (
                        time.strftime("%Y-%m-%d %H:%M:%S"),
                        json.dumps(keep)[:600]))
            except OSError:
                pass
            self._json({"ok": True})
        else:
            self._json({"ok": False, "error": "not found"}, 404)

    def _gyro_ws(self):
        key = self.headers.get("Sec-WebSocket-Key", "")
        accept = base64.b64encode(hashlib.sha1(
            (key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()
        bias = {"gx": 0.0, "gy": 0.0, "gz": 0.0}
        while True:
            frame = self._read_frame()
            if frame is None:
                return
            note_activity("gyro")
            try:
                msg = json.loads(frame)
            except ValueError:
                continue
            if msg.get("calibrate"):
                bias = {"gx": msg.get("gx", 0), "gy": msg.get("gy", 0), "gz": msg.get("gz", 0)}
                continue
            # Phone gravity also drives the Android emulator's
            # accelerometer, so rotating the phone rotates Android
            # (per-app locks still win inside Android).
            EMULATOR_SENSORS.send_gravity(
                msg.get("ax", 0), msg.get("ay", 0), msg.get("az", 0))
            if DSU_BRIDGE:
                # Phone portrait axes -> controller axes, landscape play.
                # Sign/order tuning happens live per emulator; see README.
                DSU_BRIDGE.send_motion(
                    msg.get("ax", 0) / 9.81, msg.get("az", 0) / 9.81, -msg.get("ay", 0) / 9.81,
                    msg.get("gx", 0) - bias["gx"], msg.get("gz", 0) - bias["gz"],
                    -(msg.get("gy", 0) - bias["gy"]))

    def _read_frame(self):
        head = self.rfile.read(2)
        if len(head) < 2:
            return None
        opcode = head[0] & 0x0F
        masked = head[1] & 0x80
        length = head[1] & 0x7F
        if length == 126:
            length = struct.unpack(">H", self.rfile.read(2))[0]
        elif length == 127:
            length = struct.unpack(">Q", self.rfile.read(8))[0]
        mask = self.rfile.read(4) if masked else b"\x00" * 4
        payload = bytearray(self.rfile.read(length))
        for i in range(len(payload)):
            payload[i] ^= mask[i % 4]
        if opcode == 8:  # close
            return None
        if opcode == 9:  # ping -> pong
            self.wfile.write(bytes([0x8A, 0]))
            return self._read_frame()
        return payload.decode("utf-8", "replace")


if __name__ == "__main__":
    DSU_BRIDGE = DSU()
    _load_state()
    threading.Thread(target=session_watchdog, daemon=True).start()
    threading.Thread(target=idle_watchdog, daemon=True).start()
    print(f"cloud-gaming agent on 127.0.0.1:{PORT}, DSU udp/{DSU_PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
