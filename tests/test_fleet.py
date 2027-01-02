import binascii
import json
import os
import struct
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pc-agent"))


def test_catalog_systems():
    catalog = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
    ids = [s["id"] for s in catalog["systems"]]
    assert ids == ["dolphin", "cemu", "azahar", "epic", "android",
                   "android-legacy", "steam"], ids
    assert "desktop" not in ids  # Andrew Dec 17: no whole-desktop view
    for system in catalog["systems"]:
        assert system["games"], system["id"]


def test_dsu_packet_shape():
    import agent

    class FakeSock:
        def __init__(self):
            self.sent = []

        def sendto(self, packet, addr):
            self.sent.append((packet, addr))

    dsu = agent.DSU.__new__(agent.DSU)
    dsu.sock = FakeSock()
    dsu.clients = {("127.0.0.1", 50000): 9999999999}
    dsu.counter = 0
    import threading
    dsu.lock = threading.Lock()
    dsu.send_motion(0.0, 0.0, 1.0, 10.0, 20.0, 30.0)
    packet, _ = dsu.sock.sent[0]
    assert len(packet) == 100, len(packet)
    assert packet[:4] == b"DSUS"
    version, length = struct.unpack("<HH", packet[4:8])
    assert version == 1001 and length == 84
    crc_stored = struct.unpack("<I", packet[8:12])[0]
    zeroed = packet[:8] + b"\x00\x00\x00\x00" + packet[12:]
    assert binascii.crc32(zeroed) & 0xFFFFFFFF == crc_stored
    assert struct.unpack("<I", packet[16:20])[0] == 0x100002
    accel = struct.unpack("<fff", packet[76:88])
    gyro = struct.unpack("<fff", packet[88:100])
    assert accel == (0.0, 0.0, 1.0) and gyro == (10.0, 20.0, 30.0)


def test_launch_specs_cover_catalog():
    import agent
    catalog = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
    for system in catalog["systems"]:
        assert system["id"] in agent.LAUNCH, system["id"]


def test_hub_no_manual_action_buttons():
    # Andrew Dec 17, 2026: Open stream / Stop game / Gyro are handled
    # automatically (launch/resume/switch-stop in-stream gyro), so the
    # hub shows only status + game cards. Agent APIs stay.
    html = open(os.path.join(ROOT, "hub", "index.html"), encoding="utf-8").read()
    for label in ("Open stream", "Gyro:", "Calibrate gyro", "Stop game"):
        assert label not in html, label
    assert 'id="status"' in html  # status line stays


def test_hub_game_buttons_centered_and_auto_theme():
    html = open(os.path.join(ROOT, "hub", "index.html"), encoding="utf-8").read()
    # Game buttons stretch to fill their card with the label centered.
    assert ".games { display: grid; grid-template-columns: minmax(0, 1fr);" in html
    assert "width: 100%; text-align: center;" in html
    # Automatic light/dark follows the phone appearance.
    assert "color-scheme: light dark;" in html
    assert "@media (prefers-color-scheme: light)" in html
    assert 'media="(prefers-color-scheme: light)"' in html
    assert 'media="(prefers-color-scheme: dark)"' in html
    # No hard-coded dark page background left outside the variables.
    assert "background: var(--bg); color: var(--text);" in html


def test_mario_kart_8_in_all_catalog_copies():
    # MK8 is loose-format (base + update + DLC folders), so the catalog
    # points at Turbo.rpx and size_bytes is the .rpx size the PC agent
    # checks for presence — not the multi-GB base folder.
    copies = []
    for rel in ("catalog.json", os.path.join("hub", "catalog.json"),
                os.path.join("pc-agent", "catalog.json")):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
            copies.append(json.load(fh))
    # Dec 28, 2026: modern Android is a standalone app; the hub catalog
    # drops it, root/pc-agent keep it for the agent launch path.
    assert copies[0] == copies[2], "root/pc-agent catalog copies drifted"
    hub_expected = json.loads(json.dumps(copies[0]))
    hub_expected["systems"] = [s for s in hub_expected["systems"]
                               if s["id"] != "android"]
    assert copies[1] == hub_expected, "hub catalog must be root minus android"
    version = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
    assert copies[0]["version"] == version
    cemu = next(s for s in copies[0]["systems"] if s["id"] == "cemu")
    mk8 = next(g for g in cemu["games"] if g["id"] == "mk8")
    assert mk8["name"] == "Mario Kart 8 (all DLC)"
    assert mk8["path"].endswith(r"Base Games\MARIO KART 8 [AMKE01]\code\Turbo.rpx")
    assert mk8["size_bytes"] == 7097024


def test_android_is_real_google_image():
    import agent
    catalog = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
    android = next(s for s in catalog["systems"] if s["id"] == "android")
    assert android["engine"] == "Official Android Emulator"
    assert [g["id"] for g in android["games"]] == ["android16"]
    assert agent.LAUNCH["android"]["exe"].endswith("android-launch.cmd")
    assert "android/bluestacks" not in agent.LAUNCH
    assert "HD-Player" not in agent.KILL
    assert "qemu-system-x86_64" in agent.KILL
    wrapper = open(os.path.join(ROOT, "pc-agent", "android-launch.cmd"),
                   encoding="utf-8").read()
    assert "-avd AndrewAndroid" in wrapper
    assert r"Y:\Android\avd" in wrapper


def test_stream_auto_launch_no_pin():
    # One tap: hub opens the MoonlightWeb #go= app link and launches
    # the game. Per-device session auto-paired, no PIN anywhere
    # (Dec 17, 2026): cookie carries later taps. The Dec 16 shared injected
    # session broke: MW-BIND binds a session to one browser's key.
    catalog = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
    assert catalog["pc"]["stream_url"].endswith("/#go=c0cXDKWDU2")  # fallback; agent resolves fresh by name
    html = open(os.path.join(ROOT, "hub", "index.html"), encoding="utf-8").read()
    assert "window.open(fleetUrl" in html
    assert "no PIN, pairing happens automatically" in html
    caddy = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy", "Caddyfile"),
                 encoding="utf-8").read()
    assert "session.caddy" not in caddy
    assert "header_down -Set-Cookie" not in caddy
    assert "header_up -X-MW-Admin-Key" in caddy
    assert "@adminkey path /api/admin/token" in caddy
    assert "@adminwrite" in caddy
    mint = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                             "mint-session.ps1"), encoding="utf-8").read()
    assert "api/admin/pin/generate" in mint
    assert "api/auth/validate" not in mint
    # Agent talks to MoonlightWeb on loopback, no shared session.
    agent = open(os.path.join(ROOT, "pc-agent", "agent.py"),
                 encoding="utf-8").read()
    assert 'MW_LOCAL = "https://127.0.0.1"' in agent
    assert "MW_PROXY" not in agent
    # Overlay lifts the curtain on pairing refusal instead of
    # sitting at the 95% cap (Dec 17, 2026 live failure).
    overlay = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                                "loading-overlay.js"),
                   encoding="utf-8").read()
    assert "checkRefusal" in overlay
    assert "refused this browser" in overlay



def test_legacy_android_and_loading_overlay():
    import agent
    catalog = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
    legacy = next(s for s in catalog["systems"] if s["id"] == "android-legacy")
    assert legacy["status"] == "ready"
    assert legacy["name"] == "Android 2.3 (legacy)"
    assert legacy["games"][0]["path"].endswith(r"Android-2.3-Legacy\disk.vdi")
    assert agent.LAUNCH["android-legacy"]["args"] == ["--startvm", "Android-2.3-Legacy"]
    assert "VirtualBoxVM" in agent.KILL
    overlay = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                                "loading-overlay.js"), encoding="utf-8").read()
    assert "Loading stream" in overlay and "95" in overlay
    assert "PerformanceObserver" in overlay and "main-content" in overlay
    assert "Still loading" in overlay  # honest timeout, no fake percent forever
    apply = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                              "apply-loading-overlay.ps1"), encoding="utf-8").read()
    assert "fleet-loading.js" in apply and "bak-fleet-loading" in apply


def test_static_assets_served_by_caddy():
    # Dec 16 evening: proxying the 182-module graph through
    # MoonlightWeb's HTTP server stalled Safari mid-graph twice.
    # Caddy serves a synced pre-gzipped static copy directly.
    caddy = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy", "Caddyfile"),
                 encoding="utf-8").read()
    assert "root * C:/AI/cloud-gaming-fleet/moonlight-proxy/static" in caddy
    assert "precompressed gzip" in caddy
    sync = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                             "sync-static.ps1"), encoding="utf-8").read()
    assert "MoonlightWeb\\frontend" in sync and "GZipStream" in sync


def test_steam_card():
    import agent
    catalog = json.load(open(os.path.join(ROOT, "catalog.json"), encoding="utf-8"))
    steam = next(s for s in catalog["systems"] if s["id"] == "steam")
    assert steam["status"] == "ready"
    assert [g["id"] for g in steam["games"]] == ["bigpicture"]  # rest auto-discovered
    assert agent.LAUNCH["steam"]["args"] == ["-bigpicture"]
    assert agent.LAUNCH["steam/terraria"]["args"] == ["-applaunch", "105600"]
    assert agent.LAUNCH["steam/tmodloader"]["args"] == ["-applaunch", "1281930"]
    assert "steam" not in agent.KILL  # Stop leaves Steam/downloads running
    assert callable(agent.steam_games)
    assert callable(agent.steam_library_apps)  # all libraries, not just C:
    assert "228980" in agent.STEAM_SKIP
    src = open(os.path.join(ROOT, "pc-agent", "agent.py"), encoding="utf-8").read()
    assert '"-applaunch", game_id[3:]' in src  # dynamic per-game launch
    assert "libraryfolders.vdf" in src  # scan every library (Y: move Dec 16)
    html = open(os.path.join(ROOT, "hub", "index.html"), encoding="utf-8").read()
    assert "steamGames" in html and '"app" + g.appid' in html

def test_modern_android_standalone():
    # Andrew Dec 28, 2026: modern Android out of Cloud Gaming, own app.
    hub = json.load(open(os.path.join(ROOT, "hub", "catalog.json"),
                         encoding="utf-8"))
    assert "android" not in [s["id"] for s in hub["systems"]]
    assert "android-legacy" in [s["id"] for s in hub["systems"]]
    html = open(os.path.join(ROOT, "hub", "index.html"),
                encoding="utf-8").read()
    assert 's.id !== "android"' in html
    app = open(os.path.join(ROOT, "modern-android", "index.html"),
               encoding="utf-8").read()
    assert "fleet=android" in app and "/launch" in app
    # Dec 29, 2026: stream embeds in the same Aero window, no new tab;
    # hung/storage-missing states are truthful, cold restart offered.
    assert "window.open" not in app
    # Jan 1, 2027: Launch upper-right in desktop landscape.
    assert "order:-1; justify-content:flex-end" in app
    assert "showStream" in app and "streamWrap" in app
    assert "storage-missing" in app and "hung" in app and "cold" in app
    # Dec 29, 2026 9:47 PM white stream after screen off/on:
    # parent reattaches on visibility return, banner clears only
    # on overlay frame-live, honest manual retry when stuck.
    assert "visibilitychange" in app and "frame-live" in app
    assert "Reconnecting to Android" in app and "reconnectRetry" in app
    server = open(os.path.join(ROOT, "modern-android", "server.py"),
                  encoding="utf-8").read()
    assert "8143" in server and "8531" in server
    assert open(os.path.join(ROOT, "modern-android", "VERSION"),
                encoding="utf-8").read().strip() == "1.0.17"
    caddy = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                              "Caddyfile"), encoding="utf-8").read()
    assert "taile72a68.ts.net:8531" in caddy
    agent_src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
                     encoding="utf-8").read()
    assert "def android_health()" in agent_src
    assert "storage-missing" in agent_src and "boot_completed" in agent_src
    assert "no-snapshot-load" in open(os.path.join(
        ROOT, "pc-agent", "android-launch.cmd"), encoding="utf-8").read()
    nginx = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                              "nuc-stream-nginx.conf"),
                 encoding="utf-8").read()
    assert "SameSite=None; Partitioned" in nginx and "proxy_hide_header Set-Cookie" in nginx


if __name__ == "__main__":
    test_catalog_systems()
    test_dsu_packet_shape()
    test_launch_specs_cover_catalog()
    test_hub_no_manual_action_buttons()
    test_hub_game_buttons_centered_and_auto_theme()
    test_mario_kart_8_in_all_catalog_copies()
    test_android_is_real_google_image()
    test_modern_android_standalone()
    test_stream_auto_launch_no_pin()
    test_legacy_android_and_loading_overlay()
    test_static_assets_served_by_caddy()
    test_steam_card()
    print("12/12 pass")




def test_stream_url_resolved_by_name():
    # Dec 16, 2026: Display 1 app id churned 1 -> 2, catalog alias went
    # state=missing, hub tap landed on the MoonlightWeb picker. The agent
    # must resolve Display 1 by name and the hub must use that fresh URL.
    agent_src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
                     encoding="utf-8").read()
    assert "def stream_url():" in agent_src
    assert "\"Display 1\"" in agent_src
    assert "\"stream_url\": stream_url()" in agent_src
    hub = open(os.path.join(ROOT, "hub", "index.html"), encoding="utf-8").read()
    assert "st.stream_url" in hub
    assert "window.open(fleetUrl" in hub
    overlay = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                                "loading-overlay.js"), encoding="utf-8").read()
    assert "NOT PAIRED" in overlay
    assert "MoonlightWeb Virtual Display" in overlay


def test_phone_rotation_drives_android():
    agent_src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
                     encoding="utf-8").read()
    assert "class EmulatorSensors" in agent_src
    assert "sensor set acceleration" in agent_src
    assert "EMULATOR_SENSORS.send_gravity" in agent_src
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "screen.orientation.angle" in overlay  # in-stream gyro now


def test_hub_cards_responsive_grid():
    html = open(os.path.join(ROOT, "hub", "index.html"), encoding="utf-8").read()
    assert "#cards { display: grid; grid-template-columns: minmax(0, 1fr);" in html
    assert "@media (min-width: 900px)" in html
    assert "#cards { grid-template-columns: repeat(2, minmax(0, 1fr)); }" in html
    assert "@media (min-width: 1400px)" in html
    assert "#cards { grid-template-columns: repeat(3, minmax(0, 1fr)); }" in html
    assert "max-width: 1680px" in html  # no ultra-wide stretch / overflow
    # Desktop polish (Andrew Dec 17 screenshot): equal-height rows,
    # no horizontal cutoff, Steam double-width, 2-col game buttons.
    assert "align-items: stretch" in html
    assert "overflow-x: clip" in html
    assert '.card[data-system="steam"] { grid-column: span 2; }' in html
    assert ".games { grid-template-columns: repeat(2, minmax(0, 1fr)); }" in html
    assert ".games button:only-child { grid-column: 1 / -1; }" in html


def test_android_center_readiness_gate():
    # Dec 16, 2026: stream opened on the full desktop (HP Support
    # Assistant + netsim console + small black emulator). Launch
    # must center/focus the phone, hide clutter, and hold the
    # loading overlay until boot_completed verifies.
    arrange = open(os.path.join(ROOT, "pc-agent", "arrange-android.ps1"),
                   encoding="utf-8").read()
    assert "Android Emulator" in arrange
    assert "minimized clutter" in arrange and "netsim" in arrange
    assert "SetForegroundWindow" in arrange and "WorkingArea" in arrange
    assert "sys.boot_completed" in arrange and "init.svc.bootanim" in arrange
    assert "Superseded" in arrange  # newer launch wins, no focus fight
    assert "240" in arrange  # bounded, clear timeout error
    launcher = open(os.path.join(ROOT, "pc-agent", "launcher.ps1"),
                    encoding="utf-8").read()
    assert "arrange-android.ps1" in launcher
    agent_src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
                     encoding="utf-8").read()
    assert "def readiness():" in agent_src and '"/readiness"' in agent_src
    assert "min(int(data.get" in agent_src  # percent capped <100
    overlay = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                                "loading-overlay.js"), encoding="utf-8").read()
    assert "/readiness" in overlay and "Show stream anyway" in overlay
    assert "maybeFinish" in overlay and "gateError" in overlay


def test_session_recovery_watchdog():
    # Dec 16, 2026: closing Windows App left Owner as a disconnected
    # RDP session while Sunshine captured the console logon desktop
    # (stutter -> black, game alive). Watchdog must detect the split
    # and tscon the session back to console automatically.
    import agent
    broken = agent.parse_qwinsta(
        " SESSIONNAME               USERNAME                 ID  STATE\n"
        ">services                                            0  Disc\n"
        "                           Owner                     2  Disc\n"
        " console                                             3  Conn\n"
        " rdp-tcp                                         65536  Listen\n")
    assert agent.recovery_decision(broken, True) == ("tscon", 2)
    assert agent.recovery_decision(broken, False) == ("idle", None)
    healthy = agent.parse_qwinsta(
        " console                   Owner                     2  Active\n"
        " rdp-tcp                                         65536  Listen\n")
    assert agent.recovery_decision(healthy, True) == ("ok", 2)
    rdp_active = agent.parse_qwinsta(
        " rdp-tcp#1                 Owner                     2  Active\n"
        " console                                             3  Conn\n")
    # Never yank a live RDP session; warn truthfully instead.
    assert agent.recovery_decision(rdp_active, True) == ("warn-rdp", 2)
    src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
               encoding="utf-8").read()
    assert '"/dest:console"' in src and "session_watchdog" in src
    assert "SunshineService" in src  # one bounded service restart
    assert '"recovery": STATE["recovery"]' in src
    hub = open(os.path.join(ROOT, "hub", "index.html"),
               encoding="utf-8").read()
    assert "st.recovery" in hub  # truthful status, no silent hang


def test_virtual_display_borderless_gate():
    # Borders: 16:9 Display 1 capture pillarboxes on iPhone.
    # Virtual display link is used only when its driver is ready
    # (installed but disabled Dec 16, 2026 — enabling is Andrew's
    # driver-level call), never as a blind switch.
    src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
               encoding="utf-8").read()
    assert "def virtual_display():" in src
    assert "MoonlightWeb Virtual Display" in src
    assert "CM_PROB_DISABLED" in src
    hub = open(os.path.join(ROOT, "hub", "index.html"),
               encoding="utf-8").read()
    assert "vd.ready" in hub and "iPhone|iPad" in hub
    # v1.0.19: driver enabled with iPhone modes; agent reports them
    # from vdd_settings.xml, arrange centers on portrait capture.
    assert "2556x1179" in src and "1179x2556" in src
    assert "iphone_modes" in src and "vdd_settings.xml" in src
    arrange = open(os.path.join(ROOT, "pc-agent", "arrange-android.ps1"),
                   encoding="utf-8").read()
    assert "Bounds.Height -gt $_.Bounds.Width" in arrange
    assert "arranged.Bounds" in arrange


def test_single_active_session_lifecycle():
    # Dec 16, 2026: MK8 did not terminate when MK7 launched (Azahar
    # window over Cemu; Android emulator also still alive). Launch
    # must stop previous -> verify gone -> cooldown -> start next,
    # with truthful percent phases; stop must verify gone.
    import agent
    src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
               encoding="utf-8").read()
    for stage in ("stopping-previous", "cooldown", "launching",
                  "window-wait"):
        assert stage in src, stage
    assert "def kill_and_verify" in src and "still_running" in src
    # Lifecycle order with mocked processes: others killed before
    # the launch task runs; readiness phases in order.
    calls = []
    orig = {k: getattr(agent, k) for k in
            ("kill_and_verify", "proc_running", "write_readiness")}
    orig_run = agent.subprocess.run
    phases = []
    try:
        agent.kill_and_verify = lambda names, timeout=15: (
            calls.append(("kill", tuple(names))) or (list(names), []))
        agent.proc_running = lambda name: True
        agent.write_readiness = lambda *a, **kw: phases.append(a[2])
        agent.subprocess.run = lambda *a, **kw: type(
            "R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
        agent.LAUNCH_GEN[0] += 1
        gen = agent.LAUNCH_GEN[0]
        # steam target: ready on process-verified, no guard wait
        agent._launch_lifecycle(gen, "steam", "bigpicture",
                                agent.LAUNCH["steam"], "", 123.0)
    finally:
        for k, v in orig.items():
            setattr(agent, k, v)
        agent.subprocess.run = orig_run
    assert calls and "Cemu" in calls[0][1] and "azahar" in calls[0][1]
    assert "qemu-system-x86_64" in calls[0][1]
    assert phases == ["cooldown", "launching", "ready"], phases


def test_readiness_gate_race_and_confinement():
    # Overlay finished before first /readiness fetch returned
    # (gate null while in flight); hard refresh could not fix it.
    overlay = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                                "loading-overlay.js"), encoding="utf-8").read()
    assert "gateChecked" in overlay
    assert "gateChecked && !gate && !gateError && authOk" in overlay
    assert "stopping-previous" in overlay and "cooldown" in overlay
    # Input confinement: phone-rect clicks + desktop shortcuts.
    assert "pointInPhone" in overlay and "isDesktopShortcut" in overlay
    assert "confinePointer" in overlay and "confineKey" in overlay
    # Cache-bust: hashed overlay URL + no-cache Caddy handle.
    apply = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                              "apply-loading-overlay.ps1"),
                 encoding="utf-8").read()
    assert "Get-FileHash" in apply and "fleet-loading.js?v=" in apply
    caddy = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                              "Caddyfile"), encoding="utf-8").read()
    assert "@fleet path /js/fleet-loading.js" in caddy
    assert 'header Cache-Control "no-cache"' in caddy


def test_focus_guard_and_azahar_single_window():
    guard = open(os.path.join(ROOT, "pc-agent", "focus-guard.ps1"),
                 encoding="utf-8").read()
    assert "ClipCursor" in guard and "Shell_TrayWnd" in guard
    assert "SetForegroundWindow" in guard and "Superseded" in guard
    launcher = open(os.path.join(ROOT, "pc-agent", "launcher.ps1"),
                    encoding="utf-8").read()
    assert "focus-guard.ps1" in launcher
    assert "alreadyRunning" in launcher  # no duplicate instances
    arrange = open(os.path.join(ROOT, "pc-agent", "arrange-android.ps1"),
                   encoding="utf-8").read()
    assert "Get-EmulatorPids" in arrange  # console hide by pid tree
    assert "ClipCursor" in arrange and "Get-RectFractions" in arrange
    src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
               encoding="utf-8").read()
    # 3DS: one display, both screens embedded, never two windows.
    assert "prepare_azahar_config" in src
    assert "singleWindowMode=true" in src and "fullscreen=true" in src


def test_window_pid_not_automatic_variable():
    # $pid is PowerShell's automatic current-process variable;
    # [ref]$pid left every window owned by the guard itself, so
    # focus-guard never matched the game window (Dec 16, 2026).
    for name in ("focus-guard.ps1", "arrange-android.ps1"):
        src = open(os.path.join(ROOT, "pc-agent", name),
                   encoding="utf-8").read()
        assert "ProcessId($h, [ref]$pid)" not in src, name
        assert "[ref]$wpid" in src, name


def test_readiness_write_atomic_and_emu_window_filter():
    # Move-Item -Force delete-then-move let readers see idle/ready
    # mid-launch; 0x0 tool windows matched the emulator title.
    for name in ("focus-guard.ps1", "arrange-android.ps1"):
        src = open(os.path.join(ROOT, "pc-agent", name),
                   encoding="utf-8").read()
        assert "[IO.File]::Replace" in src, name
        assert "Move-Item $tmp $readyPath" not in src, name
    arrange = open(os.path.join(ROOT, "pc-agent", "arrange-android.ps1"),
                   encoding="utf-8").read()
    assert "$_.W -gt 200" in arrange
    overlay = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                                "loading-overlay.js"), encoding="utf-8").read()
    assert "idleStreak" in overlay


def test_autopair_no_pin_anywhere():
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "/autopair" in overlay and "/api/auth/validate" in overlay
    assert "public_key" in overlay  # browser MW-BIND key registered
    agent_src = open(os.path.join(ROOT, "pc-agent/agent.py"),
                     encoding="utf-8").read()
    assert '"/autopair"' in agent_src and "pin/generate" in agent_src
    hub = open(os.path.join(ROOT, "hub/index.html"), encoding="utf-8").read()
    assert "pair this browser once with a PIN" not in hub
    # PIN page never visible (Andrew Dec 17 Mac Safari): curtain
    # requires confirmed auth, PIN page excluded from ready(), and
    # autopair retries behind the curtain instead of lifting it.
    assert "frameLive() || mwSustainedFrame()" in overlay
    assert "pinPageVisible" in overlay
    assert "fleet-autopair-at" not in overlay  # no 2-min lockout
    assert "Retry pairing" in overlay
    # Same-origin mint via Caddy (Mac Safari cross-port fetch to
    # :8491 failed Dec 17, 2026); stage named in retry message;
    # backoff outlasts the 60 s mint rate-limit window.
    assert 'fetch("/fleet/autopair"' in overlay
    assert "8491/autopair" not in overlay
    assert "retryAfter" in overlay and "autopairAttempts < 8" in overlay
    caddy = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/Caddyfile"),
        encoding="utf-8").read()
    assert "/fleet/autopair" in caddy and "127.0.0.1:8491" in caddy
    assert "retry_after" in agent_src and "autopair.log" in agent_src


def test_android_portrait_direct_touch():
    # Andrew live test Dec 17, 2026: landscape desktop, emulator
    # small center, mouse cursor, Teams/widgets/Zoom visible,
    # touch-controls help overlay, stuck 95%.
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "fleetSettingsFor" in overlay
    assert "next.touch_screen = coarse" in overlay  # direct touch, no cursor
    assert "dynamicSize" in overlay  # viewport-aspect stream size
    assert "stream_custom_width" in overlay and "dyn.width" in overlay
    assert "object-fit:contain" in overlay  # no crop, status bar visible
    assert "safe-area-inset-right,0px) + 64px" in overlay  # controls clear of Aero sun/nav
    assert "fleet-gyro-granted" in overlay  # in-stream gyro button
    assert "requestPermission" in overlay
    assert "others_off = true" in overlay
    assert 'touch_pad_mode = "never"' in overlay
    assert ".shortcuts-slide{display:none!important}" in overlay
    assert "videoWidth > 0" in overlay  # reveal on real frame
    hub = open(os.path.join(ROOT, "hub/index.html"), encoding="utf-8").read()
    assert '"fleet=" + encodeURIComponent(system)' in hub
    arrange = open(os.path.join(ROOT, "pc-agent", "arrange-android.ps1"),
                   encoding="utf-8").read()
    assert "Get-Topology" in arrange and "needsFill" in arrange
    assert "capture fill oversize" in arrange
    assert "Sync-AndroidSize" in arrange and "wm size" in arrange
    assert "minimizedOnce" in arrange  # clutter minimized, log once


def test_vd_ready_when_installed_and_android_drag():
    # Dec 17, 2026: MW disables VD between streams; hub must still
    # link VD app (MW enables on launch) or Android letterboxes.
    agent_src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
                     encoding="utf-8").read()
    assert "chicken-and-egg" in agent_src
    assert '"enabled": enabled' in agent_src
    apply_ps = open(os.path.join(
        ROOT, "pc-agent", "moonlight-proxy",
        "apply-loading-overlay.ps1"), encoding="utf-8").read()
    assert "fleet-android-drag" in apply_ps
    assert "_sendMouseButton(1, true)" in apply_ps
    overlay = open(os.path.join(
        ROOT, "pc-agent", "moonlight-proxy", "loading-overlay.js"),
        encoding="utf-8").read()
    assert 'localStorage.setItem("fleet-android-drag", "1")' in overlay
    assert "showFleetControls" in overlay


def test_hub_pwa_standalone():
    hub = open(os.path.join(ROOT, "hub/index.html"), encoding="utf-8").read()
    assert 'rel="manifest"' in hub
    assert "apple-mobile-web-app-capable" in hub
    assert "Add to Home Screen" in hub
    server = open(os.path.join(ROOT, "hub/server.py"), encoding="utf-8").read()
    assert '"/manifest.json"' in server and '"standalone"' in server


def test_standalone_launch_posts_before_navigating():
    # v1.0.30 regression: standalone early-return skipped /launch,
    # blank white stream for every system (Andrew Dec 17, 2026).
    hub = open(os.path.join(ROOT, "hub/index.html"), encoding="utf-8").read()
    assert "if (standalone) { location.href = fleetUrl; return; }" not in hub
    launch = hub[hub.index("async function launch"):]
    assert launch.index('"/launch"') < launch.index("location.href = fleetUrl")
    assert "keepalive: true" in launch


def test_white_frame_curtain_and_wake_v134():
    overlay = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                   "loading-overlay.js"), encoding="utf-8").read()
    # Advancing video alone must not lift curtain (uniform white).
    assert "videoAdvances >= 2) return true" not in overlay
    assert "max - min > 24" in overlay
    wake = open(os.path.join(ROOT, "pc-agent", "wake-display.ps1"),
                encoding="utf-8").read()
    assert "monitor-timeout-ac 0" in wake
    assert "SC_MONITORPOWER" in wake
    assert "monitor-timeout-ac $mins" in wake  # restore, session-scoped
    hub = open(os.path.join(ROOT, "hub", "index.html"), encoding="utf-8").read()
    # v1.0.41: title level with Awake/X, no push-down.
    assert "76px" not in hub
    assert "max-width: min(46vw, 340px)" in hub


def test_autopair_backoff_sticky_no_mint_storm_v138():
    # Dec 17, 2026 Mac MK8 video: watcher restarted autopair during
    # backoff/exhaustion -> ~7 mints/sec -> 429 + flickering text.
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "__fleetLoadingOverlay" in overlay  # single instance
    assert "autopairNextAt" in overlay and "autopairExhausted" in overlay
    assert "Date.now() < autopairNextAt" in overlay
    assert "autopairExhausted = true" in overlay
    assert "max-width:min(560px,90vw)" in overlay
    agent_src = open(os.path.join(ROOT, "pc-agent/agent.py"),
                     encoding="utf-8").read()
    assert "len(_AUTOPAIR_TIMES) >= 12" in agent_src


def test_stream_framing_allowed_in_launcher_iframe():
    # Dec 17, 2026 iPhone white page: MoonlightWeb shell sends
    # X-Frame-Options: DENY + CSP frame-ancestors 'none'; the stream
    # navigates inside the Service Launcher iframe, so Safari refused
    # to render it (white under Awake/X, nothing reached the PC).
    caddy = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/Caddyfile"),
        encoding="utf-8").read()
    assert "header_down -X-Frame-Options" in caddy
    assert "frame-ancestors 'self' " \
        "https://nucwol3-ssd.taile72a68.ts.net:8462 " \
        "https://nucwol3-ssd.taile72a68.ts.net:8490" in caddy
    # Only frame-ancestors is widened: the replace targets the exact
    # upstream 'none' directive, no wholesale CSP override.
    assert 'header_down Content-Security-Policy ' \
        '"frame-ancestors \'none\'"' in caddy
    # Hub cache-busts the shell URL so Safari drops the cached
    # shell + DENY headers.
    hub = open(os.path.join(ROOT, "hub", "index.html"),
               encoding="utf-8").read()
    assert '"_fresh=" + Date.now()' in hub
    assert "freshBase" in hub


def test_hub_ignores_fresh_query_string():
    # Dec 17, 2026: launcher cache-bust ?_fresh=<ts> 404'd the hub
    # (exact-path match) -> blank white page, no PC request at all.
    src = open(os.path.join(ROOT, "hub", "server.py"), encoding="utf-8").read()
    assert "path = urlparse(self.path).path" in src
    assert "self.path ==" not in src and "self.path in" not in src


def test_reload_loop_guard_persistent_v1043():
    # Dec 22, 2026: overlay reload-looped ~1x/sec (hash stripped,
    # sessionStorage guard keyed by changing readiness timestamp),
    # minting 12 pairing PINs in 22 s until rate-limited. Launch
    # state must persist in localStorage + hash, preset reloads
    # cap at 2, autopair backoff/mint-interval survive reloads,
    # and exhaustion shows a truthful Retry instead of looping.
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "fleet-preset-state" in overlay
    assert "fleet-autopair-state" in overlay
    assert "fleet-last-system" in overlay
    assert "PRESET_CAP = 2" in overlay
    assert "presetReloadPending" in overlay
    assert "MINT_MIN_INTERVAL_MS" in overlay
    assert "reloadWithFleet" in overlay
    assert "tap Retry" in overlay
    # The broken guard is gone.
    assert "fleet-preset-\" + d.system" not in overlay
    assert "sessionStorage." not in overlay


def test_same_site_stream_and_static_sync_v1044():
    # Dec 22, 2026 5:21 PM retest: cycle repeated identically.
    # Two stacked causes: (1) apply script updated Program Files
    # but Caddy serves the synced static copy (Dec 17 overlay), so
    # v1.0.43 never reached the phone; (2) framed cross-host,
    # Safari dropped the SameSite=Strict mw_session cookie, so
    # validate succeeded server-side but status never stuck.
    # Fix: stream under the hub/launcher host (NUC serve :8502 ->
    # PC Caddy tailnet bind), apply script syncs static+gz with
    # hash verification, server-side 10 s mint floor, URL-carried
    # preset cap, overlay version in the diag beacon.
    agent_src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
                     encoding="utf-8").read()
    assert 'STREAM_BASE = "https://nucwol3-ssd.taile72a68.ts.net:8502"' in agent_src
    assert "now - _AUTOPAIR_TIMES[-1] < 10" in agent_src
    catalog = json.load(open(os.path.join(ROOT, "catalog.json"),
                             encoding="utf-8"))
    assert catalog["pc"]["stream_url"].startswith(
        "https://nucwol3-ssd.taile72a68.ts.net:8502/#go=")
    caddy = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/Caddyfile"),
        encoding="utf-8").read()
    assert "bind 127.0.0.1 100.64.20.50" in caddy
    apply = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/apply-loading-overlay.ps1"),
        encoding="utf-8").read()
    assert "static\\js" in apply and "fleet-loading.js.gz" in apply
    assert "hash mismatch" in apply
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert 'OVERLAY_VERSION = "1.0.67"' in overlay
    assert "ver: OVERLAY_VERSION" in overlay
    assert "urlPresetCount >= PRESET_CAP" in overlay


def test_mint_429_preserve_last_mint_v1045():
    # Dec 24, 2026: mint succeeded 16:46:32, second mint 16:46:34
    # hit the 10 s server floor. Success deleted fleet-autopair-state
    # (incl. lastMintAt) before reload; an unauthenticated reload had
    # no mint-interval memory. Countdown also froze at retry_after+1
    # while the client interval silently added ~10 s.
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert 'storeDel("fleet-autopair-state")' not in overlay
    assert "preserve lastMintAt" in overlay
    assert "lastMint + MINT_MIN_INTERVAL_MS - Date.now()" in overlay
    assert "autopairRetryUntil" in overlay
    assert "autopairRetryUntil - now" in overlay
    assert open(os.path.join(ROOT, "VERSION"),
                encoding="utf-8").read().strip() == "1.0.67"




def test_ws_origin_host_port_and_autopair_gating_v1050():
    # Dec 29, 2026 2:18 PM: pairing worked, stream WS 403'd on
    # origin/host port mismatch, overlay re-minted in a loop.
    for name in ("nuc-stream-nginx.conf", "nuc-stream-proxy.conf"):
        conf = open(os.path.join(
            ROOT, "pc-agent/moonlight-proxy", name),
            encoding="utf-8").read()
        assert "proxy_set_header Host $http_host;" in conf
        assert "proxy_set_header Host $host;" not in conf
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "if (!authChecked) return;" in overlay
    assert "belongs to another browser" in overlay
    assert "not paired/i" not in overlay
    agent_src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
                     encoding="utf-8").read()
    assert '"autopairWhy", "attempts"' in agent_src


def test_android_idle_stop_v1051():
    # Dec 29, 2026: emulator ran 2:12 PM -> night, no stream,
    # gpu-busy.flag held, Folding@home paused. No idle timer existed.
    import agent
    assert agent.IDLE_STOP_SECONDS == 300
    now = 1_000_000.0
    # No stream + 5 min since activity -> stop.
    assert agent.idle_decision(
        "android/android16", now - 300, now, False) == "stop"
    assert agent.idle_decision(
        "android/android16", now - 9999, now, False) == "stop"
    # Still inside the window -> wait.
    assert agent.idle_decision(
        "android/android16", now - 299, now, False) == "wait"
    # A live stream is activity however old the last note is.
    assert agent.idle_decision(
        "android/android16", now - 9999, now, True) == "activity"
    # Other systems are not idle-stopped (local play has no stream).
    assert agent.idle_decision(
        "dolphin/mkwii", now - 9999, now, False) == "wait"
    assert agent.idle_decision(None, now - 9999, now, False) == "wait"
    # Stream detection parses netstat established rows only.
    live = ("  TCP    100.64.20.50:8080  100.87.81.52:51000  "
            "ESTABLISHED     27812\n")
    listening = ("  TCP    0.0.0.0:8080  0.0.0.0:0  "
                 "LISTENING       27812\n")
    rtsp = ("  TCP    127.0.0.1:48010  127.0.0.1:52000  "
            "ESTABLISHED     13416\n")
    other = ("  TCP    100.64.20.50:22  100.70.18.116:45052  "
             "ESTABLISHED     9960\n")
    assert agent.stream_client_connected(live)
    assert agent.stream_client_connected(rtsp)
    assert not agent.stream_client_connected(listening)
    assert not agent.stream_client_connected(other)
    assert not agent.stream_client_connected("")
    src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
               encoding="utf-8").read()
    assert "threading.Thread(target=idle_watchdog" in src
    assert 'note_activity("launch")' in src
    assert 'note_activity("gyro")' in src
    assert 'note_activity("agent-restart-grace")' in src


def test_orphan_adoption_and_repair_v1053():
    # Dec 30, 2026 19% stall: qemu up + boot_completed, agent
    # running/state.json null, readiness.json android-ready+rect
    # but BOM made json.load fail -> readiness idle, overlay gate
    # stage empty, percent parked at load cap, idle 1586 s with no
    # GPU flag, retries only reloaded the iframe.
    import tempfile
    import time as _time
    import agent
    health = {"state": "running", "storage_present": True,
              "qemu_running": True, "boot_completed": True,
              "detail": None}
    # Pure adoption decision.
    assert agent.adoption_decision(None, health)
    assert not agent.adoption_decision("cemu/mk8", health)
    assert not agent.adoption_decision(
        None, {**health, "boot_completed": False})
    assert not agent.adoption_decision(
        None, {**health, "qemu_running": False})
    # Pure repair cap: dedupe 20 s, cap 3 per 10 min.
    now = 2_000_000.0
    assert agent.repair_decision([], now) == ("repair", 0)
    assert agent.repair_decision([now - 5], now)[0] == "recent"
    assert agent.repair_decision(
        [now - 300, now - 200, now - 100], now)[0] == "capped"
    assert agent.repair_decision(
        [now - 700, now - 650, now - 601], now) == ("repair", 0)

    with tempfile.TemporaryDirectory() as tmp:
        saved = {k: getattr(agent, k) for k in
                 ("STATE_FILE", "READINESS", "GPU_FLAG", "ROOT",
                  "proc_running", "proc_state")}
        saved_state = dict(agent.STATE)
        saved_times = list(agent._REPAIR_TIMES)
        try:
            agent.STATE_FILE = os.path.join(tmp, "state.json")
            agent.READINESS = os.path.join(tmp, "readiness.json")
            agent.GPU_FLAG = os.path.join(tmp, "gpu-busy.flag")
            agent.ROOT = tmp
            agent.proc_running = lambda name: True
            agent.proc_state = lambda name: True
            agent.STATE.update(running=None, since=None, adopted=False,
                               last_activity=now - 1586,
                               last_activity_reason="autopair")
            # BOM readiness exactly like arrange-android.ps1 writes.
            rect = {"x": 0, "y": 0.2408, "w": 1, "h": 0.5179}
            with open(agent.READINESS, "wb") as fh:
                fh.write(b"\xef\xbb\xbf" + json.dumps(
                    {"system": "android", "game": "android16",
                     "stage": "ready", "percent": 100, "ready": True,
                     "error": None, "at": now - 1600,
                     "rect": rect}).encode())
            assert agent._read_readiness_raw()["rect"] == rect
            # Adoption owns it: running/since/flag/grace/readiness.
            assert agent.maybe_adopt_android("test", health)
            assert agent.STATE["running"] == "android/android16"
            assert agent.STATE["adopted"] is True
            assert os.path.exists(agent.GPU_FLAG)
            assert json.load(open(agent.STATE_FILE))["running"] == \
                "android/android16"
            assert _time.time() - agent.STATE["last_activity"] < 5
            ready = agent.readiness()
            assert ready["ready"] and ready["stage"] == "ready"
            assert ready["rect"] == rect  # rect preserved
            # Grace: idle watchdog waits now, stops after 5 min
            # with no stream (adopted session is idle-owned).
            assert agent.idle_decision(
                agent.STATE["running"], agent.STATE["last_activity"],
                agent.STATE["last_activity"] + 299, False) == "wait"
            assert agent.idle_decision(
                agent.STATE["running"], agent.STATE["last_activity"],
                agent.STATE["last_activity"] + 300, False) == "stop"
            # Second adoption is a no-op (already owned).
            assert not agent.maybe_adopt_android("test", health)

            # Repair: Sunshine relaunched, emulator never killed.
            cmds = []
            orig_run, orig_proc = agent.subprocess.run, agent.proc_running
            orig_health = agent.android_health
            try:
                agent._REPAIR_TIMES[:] = []
                agent.subprocess.run = lambda cmd, **kw: (
                    cmds.append(list(cmd)) or type(
                        "R", (), {"returncode": 0, "stdout": "",
                                  "stderr": ""})())
                agent.proc_running = lambda name: True
                agent.android_health = lambda: health
                # First repair is reload-only (Dec 31, 2026: stream
                # runs via MoonlightWeb native host, restarting
                # Sunshine marked the host offline + tore down VD).
                obj, code = agent.repair("test")
                assert code == 200 and obj["ok"], obj
                assert obj["qemu_running"] and obj["boot_completed"]
                assert obj["actions"] == ["session-healthy-reload-only"]
                assert cmds == []
                # Immediate second call dedupes, no restart storm.
                obj2, code2 = agent.repair("test")
                assert code2 == 200 and obj2["deduped"]
                assert len(cmds) == 0
                # Second repair in the window does restart Sunshine.
                agent._REPAIR_TIMES[:] = [_time.time() - 30]
                obj2b, code2b = agent.repair("test")
                assert code2b == 200 and obj2b["ok"], obj2b
                assert ["net", "stop", "SunshineService"] in cmds
                assert ["net", "start", "SunshineService"] in cmds
                assert not any("taskkill" in c[0] for c in cmds)
                assert not any("qemu" in " ".join(c) for c in cmds)
                # Cap: 3 in window -> 429, no commands run.
                agent._REPAIR_TIMES[:] = [_time.time() - 300,
                                          _time.time() - 200,
                                          _time.time() - 100]
                obj3, code3 = agent.repair("test")
                assert code3 == 429 and obj3["capped"]
                assert len(cmds) == 2  # cap ran no new commands
            finally:
                agent.subprocess.run = orig_run
                agent.proc_running = orig_proc
                agent.android_health = orig_health
        finally:
            for k, v in saved.items():
                setattr(agent, k, v)
            agent.STATE.clear()
            agent.STATE.update(saved_state)
            agent._REPAIR_TIMES[:] = saved_times

    # Wiring: endpoint, same-origin route, overlay + parent repair.
    src = open(os.path.join(ROOT, "pc-agent", "agent.py"),
               encoding="utf-8").read()
    assert '"/repair"' in src and "def maybe_adopt_android" in src
    assert 'maybe_adopt_android("agent-startup")' in src
    assert 'maybe_adopt_android("idle-watchdog")' in src
    assert "utf-8-sig" in src
    caddy = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                              "Caddyfile"), encoding="utf-8").read()
    assert "/fleet/repair" in caddy
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert 'fetch("/fleet/repair"' in overlay
    assert "authReadyNoGate" in overlay and "NO_FRAME_MS" in overlay
    assert "Repairing stream session" in overlay
    assert "usually under a minute" in overlay
    assert "usually back in under a minute" in overlay
    parent = open(os.path.join(ROOT, "modern-android", "index.html"),
                  encoding="utf-8").read()
    assert "repairThenReload" in parent and '"/repair"' in parent
    assert 'repairThenReload("parent-watchdog")' in parent
    assert 'repairThenReload("parent-manual-retry")' in parent


def test_phone_only_dynamic_android_v1054():
    # Dec 30, 2026 Mac test: readiness fetch failed cross-host,
    # repair fired during boot, Display 1 desktop/Teams escaped,
    # idle-stop killed the watched stream, emulator death left a
    # live host session. Every layer now fails closed/phone-only.
    import tempfile
    import time as _time
    import agent
    for port in (8492, 443, 48010):
        row = f"  TCP    100.64.20.50:{port}  100.87.81.52:51000  ESTABLISHED  1\n"
        assert agent.stream_client_connected(row), port
    # Stopped emulator never reports ready; repair refuses to claim
    # a stream fix and tells the parent to relaunch Android.
    saved = {k: getattr(agent, k) for k in
             ("READINESS", "proc_running", "proc_state",
              "maybe_adopt_android", "reconcile_readiness")}
    saved_state = dict(agent.STATE)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            agent.READINESS = os.path.join(tmp, "readiness.json")
            json.dump({"system": "android", "game": "android16",
                       "stage": "ready", "percent": 100, "ready": True,
                       "at": _time.time(),
                       "rect": {"x": 0, "y": 0, "w": 1, "h": 1}},
                      open(agent.READINESS, "w"))
            agent.proc_running = lambda name: False
            agent.proc_state = lambda name: False
            agent.maybe_adopt_android = lambda *a, **k: False
            agent.reconcile_readiness = lambda *a, **k: None
            ready = agent.readiness()
            assert ready["stage"] == "stopped" and not ready["ready"]
            obj, code = agent.repair("test")
            assert code == 409 and obj["android_stopped"]
    finally:
        for k, v in saved.items():
            setattr(agent, k, v)
        agent.STATE.clear()
        agent.STATE.update(saved_state)
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert 'fetch("/fleet/readiness"' in overlay
    assert "freehpgamer.taile72a68.ts.net:8491/readiness" not in overlay
    assert 'gateStage === "ready"' in overlay
    assert "NO_FRAME_MS = 20000" in overlay
    assert "showAndroidStopped" in overlay
    assert "phoneCropTransform" in overlay
    assert '"heartbeat"' in overlay
    caddy = open(os.path.join(ROOT, "pc-agent", "moonlight-proxy",
                              "Caddyfile"), encoding="utf-8").read()
    assert "/fleet/readiness" in caddy
    parent = open(os.path.join(ROOT, "modern-android", "index.html"),
                  encoding="utf-8").read()
    assert "displayMode = \"vd\"" in parent
    assert "/iPhone|iPad/" not in parent
    assert 'e.data.fleet === "progress"' in parent
    assert 'e.data.fleet === "android-stopped"' in parent
    arrange = open(os.path.join(ROOT, "pc-agent",
                                "arrange-android.ps1"),
                   encoding="utf-8").read()
    assert "Get-CaptureScreen" in arrange
    assert "Sync-AndroidSize $topo.Capture.Bounds" in arrange
    assert "[math]::Min($w, $h)" in arrange
    assert "'window-missing'" in arrange and "'stopped'" in arrange
    assert "UTF8Encoding($false)" in arrange


def test_android_windows_mutual_exclusion_v1055():
    # Andrew Dec 30, 2026: switching to Android suspends Windows
    # immediately; 5-min idle only applies to the last tenant living.
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "modern_android_server",
        os.path.join(ROOT, "modern-android", "server.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    calls = []
    def fake(path, payload=None, timeout=5):
        calls.append((path, payload))
        if path == "/api/status":
            return {"vms": {"windows": {"running": True,
                                        "vncListening": True}}}
        return {"ok": True}
    mod._vm_json = fake
    ok, detail = mod.claim_pc()
    assert ok and "suspended" in detail
    assert calls[-1] == ("/api/control",
                         {"vm": "windows", "action": "suspend"})
    mod._vm_json = lambda path, payload=None, timeout=5: {
        "vms": {"windows": {"running": False, "vncListening": False}}}
    assert mod.claim_pc()[0]
    parent = open(os.path.join(ROOT, "modern-android", "index.html"),
                  encoding="utf-8").read()
    assert parent.count("await claimPc()") >= 2  # launch + relaunch


def test_android_auto_launches_on_open_v1015():
    # Andrew Jan 1, 2027 evening overrides Dec 30: tapping/clicking
    # Modern Android auto-launches, mobile + desktop, once per load.
    app = open(os.path.join(ROOT, "modern-android", "index.html"),
               encoding="utf-8").read()
    assert "autoLaunchTried" in app and "Automatic on open" in app
    assert "never auto-starts" not in app
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "phoneClipPx" in overlay  # px-aligned crop, no Win sliver
    assert "Orientation flip bypasses the preset cap" in overlay
    assert "safe-area-inset-right,0px) + 64px" in overlay
    arrange = open(os.path.join(ROOT, "pc-agent", "arrange-android.ps1"),
                   encoding="utf-8").read()
    assert "Silence-NotificationSounds" in arrange
    assert "Restore-NotificationSounds" in arrange
    assert "Guest shape drift" in arrange


def test_android_never_auto_launches_v1058():
    app = open(os.path.join(ROOT, "modern-android", "index.html"),
               encoding="utf-8").read()
    assert "let explicitAndroidSession = false" in app
    assert 'reason === "parent-manual-retry"' in app
    assert "Repair never boots the emulator" in app
    assert "if (!explicitAndroidSession)" in app
    # Watchdog repair path must not directly relaunch Android.
    repair = app.split("async function repairThenReload", 1)[1].split(
        "function armReconnectWatchdog", 1)[0]
    assert repair.count("await relaunchAndroid()") == 1
    assert "parent-manual-retry" in repair
    watchdog = open(os.path.join(ROOT, "pc-agent", "fah-watchdog.ps1"),
                    encoding="utf-8").read()
    assert "cloudGamingTandem" not in watchdog
    assert "explicit: true" in app
    agent = open(os.path.join(ROOT, "pc-agent", "agent.py"), encoding="utf-8").read()
    assert "Explicit-intent gate" in agent
    assert "vmware-vmx" in watchdog and "qemu-system-x86_64" in watchdog


def test_claim_async_single_flight_and_launch_idempotent():
    srv = open(os.path.join(ROOT, "modern-android", "server.py"),
               encoding="utf-8").read()
    assert "def start_claim_job" in srv
    assert "/api/claim/status" in srv
    app = open(os.path.join(ROOT, "modern-android", "index.html"),
               encoding="utf-8").read()
    assert "launchInFlight" in app
    assert "api/claim/status" in app
    assert "suspending Windows VM" in app


def test_false_stopped_probe_and_latch_v1061():
    # Dec 31, 2026 5:47 PM video: 82% -> "Android stopped" while
    # arrange kept cycling and Android reached ready at 5:48:09.
    # A timed-out tasklist probe returned False, ownership was
    # cleared, readiness synthesized stopped, overlay latched it.
    import tempfile
    import time as _time
    import agent
    saved = {k: getattr(agent, k) for k in
             ("READINESS", "proc_state", "maybe_adopt_android",
              "reconcile_readiness")}
    saved_state = dict(agent.STATE)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            agent.READINESS = os.path.join(tmp, "readiness.json")
            json.dump({"system": "android", "game": "android16",
                       "stage": "ready", "percent": 100, "ready": True,
                       "at": _time.time(),
                       "rect": {"x": 0, "y": 0, "w": 1, "h": 1}},
                      open(agent.READINESS, "w"))
            agent.maybe_adopt_android = lambda *a, **k: False
            agent.reconcile_readiness = lambda *a, **k: None
            agent.proc_state = lambda name: None  # probe timed out
            ready = agent.readiness()
            assert ready["stage"] == "ready" and ready["ready"], ready
            agent.proc_state = lambda name: False  # proven dead
            stopped = agent.readiness()
            assert stopped["stage"] == "stopped" and not stopped["ready"]
    finally:
        for k, v in saved.items():
            setattr(agent, k, v)
        agent.STATE.clear()
        agent.STATE.update(saved_state)
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "function monotonicStage" in overlay
    assert "monotonicStage(gateStage" in overlay
    assert "function clearGateError" in overlay
    assert "idleStreak >= 8" in overlay
    assert "d.at !== gateAt" in overlay
    parent = open(os.path.join(ROOT, "modern-android", "index.html"),
                  encoding="utf-8").read()
    assert r"Android stopped \\u2014" not in parent
    assert r"Android stopped \u2014 launching it again\u2026" in parent


def test_modern_android_desktop_layout_v1010():
    # Andrew Jan 1, 2027 Mac screenshot: tiny centered card, blank
    # sides. Desktop landscape spreads device/status/launch/details
    # across two columns; portrait keeps the single column and the
    # explicit-launch gate is untouched.
    app = open(os.path.join(ROOT, "modern-android", "index.html"),
               encoding="utf-8").read()
    assert "@media (min-width:900px) and (orientation:landscape)" in app
    assert 'class="stage"' in app and 'class="panel" aria-label' in app
    assert "grid-template-columns:minmax(320px,430px)" in app
    assert "Automatic on open" in app
    assert "let explicitAndroidSession = false" in app


def test_android_capture_display_and_claim_truth_jan1():
    arrange = open(os.path.join(ROOT, "pc-agent", "arrange-android.ps1"),
                   encoding="utf-8").read()
    assert "function Test-PhysicalScreen" in arrange
    assert "captureIsVd" in arrange
    assert "Where-Object { -not $_.Primary }" not in arrange
    agent = open(os.path.join(ROOT, "pc-agent", "agent.py"),
                 encoding="utf-8").read()
    assert "Fresh not-ready gate BEFORE" in agent
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "gateStageSince" in overlay
    srv = open(os.path.join(ROOT, "modern-android", "server.py"),
               encoding="utf-8").read()
    assert 'checking Windows VM' in srv
    assert 'suspending Windows VM' in srv
    app = open(os.path.join(ROOT, "modern-android", "index.html"),
               encoding="utf-8").read()
    assert "suspending Windows VM if it is up" not in app
    assert "Checking Windows VM" in app


def test_android_fill_input_latency_jan1():
    # Andrew Jan 1, 2027 2:02 PM Mac landscape video: Android not
    # border-to-border (borders/desktop), swipes delayed, scroll
    # gain huge, stuck 82%. Log proof: VD 1752x1178, guest wm
    # size synced only AFTER ready reveal; overlay v1.0.62 live
    # with 82% for ~20s (+1/15s creep read as stuck).
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "fleet-android-input" in overlay
    assert "touch-action:none" in overlay
    assert "next.stream_bitrate = 24000" in overlay
    # Confinement fast path: no per-move reflow when full-frame.
    assert "phoneRect.w >= 0.999" in overlay
    assert "mediaCacheAt" in overlay
    arrange = open(os.path.join(ROOT, "pc-agent", "arrange-android.ps1"),
                   encoding="utf-8").read()
    assert "centered settled rect" in arrange
    assert "Guest shape BEFORE reveal" in arrange
    assert "rect follow" in arrange
    # Guest sync precedes the ready reveal in the boot branch.
    boot_branch = arrange[arrange.index("Write-Ready 'boot-completed'"):]
    assert boot_branch.index("Sync-AndroidSize $capFinal.Bounds") < \
        boot_branch.index("Write-Ready 'ready'")
    apply = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/apply-loading-overlay.ps1"),
        encoding="utf-8").read()
    assert "fleet-android-wheel-gain" in apply
    assert "fleetGain = 0.25" in apply
    assert "fleet-android-scroll-gain" in apply
    assert "fleet-android-tap-threshold" in apply
    assert "static $name synced" in apply or "hash mismatch after sync" in apply
    app = open(os.path.join(ROOT, "modern-android", "index.html"),
               encoding="utf-8").read()
    # Edge-to-edge iframe both orientations; no portrait column.
    assert "calc(100dvh * 9 / 19.5)" not in app
    assert "#streamWrap iframe { border:0" in app


def test_android_desktop_mask_and_no_flash_loop():
    # Jan 1, 2027 3:08 PM video: portrait emulator left, host
    # desktop right, white flashes. Rect was truthful (0,0,.3139,1)
    # but contain-crop left desktop visible and MoonlightWeb could
    # reset the transform with the signature cache never reapplying.
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "phoneClipPath" in overlay and "clipPath" in overlay
    assert "cropExpected" in overlay  # reapply if MW reset the style
    arrange = open(os.path.join(ROOT, "pc-agent", "arrange-android.ps1"),
                   encoding="utf-8").read()
    assert "aspect mismatch" in arrange  # fit window aspect, centered
    assert "fillAttempts -lt 1" in arrange  # one attempt, no flashing
    assert "wm size skipped" in arrange  # resume must not re-flash guest
    assert "user_rotation" in arrange


def test_android_autolaunch_probe_fast_resume_black_frame_v1066():
    # Jan 1, 2027 7:40 PM: tap sat on "PC agent unreachable",
    # black Gyro screen after 85%, resume percent restarted.
    app = open(os.path.join(ROOT, "modern-android", "index.html"),
               encoding="utf-8").read()
    assert "/android-state" in app and "retrying automatically" in app
    assert '$("launch").disabled = true;\n    $("stop").hidden = true;\n  }\n}\n\nfunction fleetUrl' not in app
    agent = open(os.path.join(ROOT, "pc-agent", "agent.py"),
                 encoding="utf-8").read()
    assert "fast_resume" in agent and "_gpu_cache" in agent
    assert "_steam_cache" in agent
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    assert "mwSustainedFrame" in overlay
    assert 'OVERLAY_VERSION = "1.0.67"' in overlay


def test_android_reconnect_back_monotonic_pct_v1067():
    # Jan 1, 2027 8:01 PM video + PC diag log: 92% Connecting ->
    # reveal via MW marker -> post-reveal watchdog demanded pixel
    # proof iOS WebGL cannot give -> reconnect-white-or-stalled
    # 19:56:58 -> reload back to 1% -> parent Reconnecting curtain
    # covered the back button while overlay progress re-armed the
    # parent watchdog forever, so Retry never appeared.
    app = open(os.path.join(ROOT, "modern-android", "index.html"),
               encoding="utf-8").read()
    overlay = open(os.path.join(
        ROOT, "pc-agent/moonlight-proxy/loading-overlay.js"),
        encoding="utf-8").read()
    # One live proof: reveal marker also satisfies watchdogs.
    assert "function liveProof()" in overlay
    assert "frameLive() || mwFirstFrame()" in overlay
    assert "if (liveProof()) { lastLiveAt" in overlay
    assert "mwSustainedFrame()) {\n      authReadySince = 0;" in overlay
    # Monotonic percent across autopair/repair/reconnect reloads.
    assert "fleet-pct-floor" in overlay
    assert "savePctFloor(92)" in overlay
    assert "pctFloorRestore" in overlay
    # Back always present: bar above curtain + curtain's own Back.
    assert "z-index:9" in app and "reconnectBack" in app
    assert '{ fleet: "back" }' in overlay
    assert 'e.data.fleet === "back"' in app
    # Progress hides the parent curtain (one status line) and the
    # watchdog is bounded by an absolute attempt deadline.
    assert "streamDeadlineAt" in app
    assert "Math.min(wait, Math.max(0, streamDeadlineAt" in app
    progress = app.split('e.data.fleet === "progress"', 1)[1].split(
        'e.data.fleet === "android-stopped"', 1)[0]
    assert "hideReconnect()" in progress
    assert "attemptPct = Math.max(attemptPct" in progress
    # Auto-launch on every entry: back arms re-entry, leave/return
    # relaunches; stale kept-alive page reloads on version move;
    # status probes are single-flight (no two statuses).
    assert "reentryArmed" in app and "noteReturned" in app
    assert "IntersectionObserver" in app
    assert "checkPageVersion" in app and "PAGE_VERSION" in app
    assert "statusInFlight" in app
    # Resume never suspends Windows; claim only when switching.
    assert "if (!resuming)" in app
    assert app.count("await claimPc()") >= 2
    # Bounded overlay reconnect: Retry at 25s, not stuck forever.
    assert "Retry appears at 25s" in overlay
    assert 'OVERLAY_VERSION = "1.0.67"' in overlay
    ver = open(os.path.join(ROOT, "modern-android", "VERSION"),
               encoding="utf-8").read().strip()
    assert f'PAGE_VERSION = "{ver}"' in app
