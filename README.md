# Cloud Gaming Fleet

Andrew's home cloud gaming: FREEHPGAMER (Windows PC, RTX A2000) runs the
games, the iPhone is just a screen + touch controller, everything rides
the tailnet. No game files or ROMs in this repo — those live on ONEFIVE
and are copied to `Y:\CloudGaming\` on the PC.

## Pieces

- **Hub** (`hub/`, NUC, Tailscale Serve :8490 → local :8130) — the picker
  page: one card per system (Wii/GameCube, Wii U, 3DS, Epic/Rocket League,
  legacy Android, Steam), live PC status, launch/stop,
  gyro toggle. Registered in the Service Launcher as "Cloud Gaming".
- **Modern Android VM** (`modern-android/`, NUC, Tailscale Serve :8531 ->
  local :8143) — standalone Aero app split out of the Cloud Gaming hub
  Dec 28, 2026 (Andrew). Own entry/icon/route; Launch/Resume/Stop + live
  status, stream opens top-level so Safari keeps the MoonlightWeb
  session cookie + MW-BIND key first-party (in the cross-port Aero
  iframe the validate cookie was dropped and pairing looped through
  mint cooldowns). AVD state untouched on Y:\\Android; the PC agent
  catalog still carries the android system for launch, the hub catalog
  no longer lists it. OpenRC: `modern-android-vm`.
- **PC agent** (`pc-agent/agent.py`, FREEHPGAMER, localhost :8491,
  Tailscale Serve :8491) — status, launch/stop, and the gyro bridge.
  Runs as SYSTEM via the `CloudGamingAgent` scheduled task (boot + logon triggers,
  15-minute IgnoreNew watchdog, StartWhenAvailable — see
  `pc-agent/install-agent-task.ps1`). The agent is a persistent doorway;
  Android/GPU sessions stay on-demand.
  Launches go through the `CloudGamingLaunch` task so games land in the
  interactive desktop session MoonlightWeb captures. Launching sets
  `C:\AI\gpu-busy.flag` so Folding@home yields the GPU; stopping clears it.
- **Stream** — MoonlightWeb 0.5.0 on the PC (native capture/NVENC/WebRTC,
  built-in on-screen controller), reached at
  `https://freehpgamer.taile72a68.ts.net:8490/#go=Q2I94YnTIB` — the
  `#go=` app link MoonlightWeb minted for Display 1 (the desktop games
  launch on; the Virtual Display card is a separate empty screen, and
  the NOT PAIRED box is the Sunshine fallback host). Tapping a game in
  the hub opens that link in a new tab and launches the game, so one
  tap lands in the stream; the hub tab stays alive behind it for gyro.
  Per-device session, auto-paired with no PIN anywhere (1.0.24): the
  overlay pairs a new browser behind the loading curtain (agent mints
  a PIN server-side via localhost admin, overlay validates it with the
  browser's own MW-BIND key, page reloads signed in), then its cookie
  carries hub taps straight in for ~90 days. The Dec 16 shared
  injected session broke Dec 17: MoonlightWeb MW-BIND binds a session
  to the first browser pairing key, refusing every other browser.
  Internet link stays OFF; tailnet only.
- **Gyro bridge** — hub page sends iPhone `devicemotion` over a WebSocket
  to the agent, which re-emits it as DSU (Cemuhook protocol, UDP 26760)
  for Cemu/Azahar/Dolphin motion. Axis signs may need live tuning per
  emulator; the Calibrate button zeroes gyro bias.

## Systems

| Card | Engine | State |
| --- | --- | --- |
| Wii & GameCube | Dolphin 2609b | Live; XInput pad mappings + fullscreen configured |
| Wii U | Cemu 2.6 | BOTW/Smash .wua + Mario Kart 8 (loose format, update/DLC in mlc) |
| Nintendo 3DS | Azahar 2127.1.1 | Installed; 3DS library copying to PC |
| Rocket League & Epic | Epic Launcher | Launcher present; Rocket League not installed yet (empty Y: folder) |
| Android (modern) | Official Android Emulator | Standalone app since Dec 28, 2026 (not a Cloud Gaming card). Android 16 / API 36 Google Play x86_64 image (AVD AndrewAndroid on Y:\\Android, Pixel 7 Pro profile, 4 GB RAM, 16 GB data, host GPU, WHPX accel); boot-verified headless Dec 16, 2026 (Play Store + GMS present, arm64 translation listed). |
| Android 2.3 (legacy) | VirtualBox | Archived Android-x86 2.3 VM ISO (Internet Archive) installed to Y:\\Android\\legacy\\Android-2.3-Legacy (4 GB disk, 2 GB fake SD, GRUB, read-write /system); boot-verified to the Gingerbread home screen Dec 16, 2026. Hot Pursuit next. |
| Steam | Steam Big Picture | Live; signed-in account, Terraria + tModLoader installed on C:, direct-launch buttons; Stop leaves Steam running for downloads |

## Version

Modern Android v1.0.10 — Jan 1, 2027. Desktop/landscape layout:
Andrew's Mac screenshot showed a small centered phone card with
blank space on both sides. Wide landscape now spreads into two
columns (larger device card left; status, Launch/Stop, and host/
image/pairing/launch details right, larger text throughout),
while portrait/phone keeps the original single column. Explicit
Launch only, unchanged; opening the window never boots Android.

1.0.61 — Dec 31, 2026. False "Android stopped" at 82% (Modern
Android v1.0.9). Andrew's 5:47 PM video cycled Centering/Clearing/
Booting/Phone-window at 82%, declared Android stopped, and stayed
stopped while arrange kept cycling and Android reached ready at
5:48:09; Retry then showed literal \\u2014/\\u2026 text. Root chain:
a tasklist probe timing out under load returned False, status
cleared Android ownership (adoption logged 5:48:11), readiness
synthesized stopped, and the overlay latched that gate error even
after ready polls. Fixes: tri-state process probe (unknown is not
dead; only explicit False declares stopped/off), overlay stage
text monotonic, later Android progress/ready clears a transient
stopped error and its Retry button, idle/no-system needs ~8 s
before stopped, parent relaunch text unicode un-double-escaped.

1.0.60 — Dec 31, 2026. iPhone Android repair loop (48/74/82/92%
-> repairing -> repeat). Android itself booted in ~68 s and
MoonlightWeb sent 640 frames to the iPhone, but the overlay's
pixel probe reads iOS's WebGL stream canvas back blank, so the
curtain never lifted at gate-ready and the 20 s no-frame repair
killed a healthy stream; its reload also dropped the #go= app
alias, landing on the hosts picker where no stream relaunches,
and restarting Sunshine (not in the native-host path) marked
the host offline + tore down the virtual display. Fixes:
MoonlightWeb's first-decoded-frame marker (startup step 3) is
frame proof for Android at explicit gate-ready; overlay reloads
preserve #go=/display; first repair is reload-only, Sunshine
restart only on a second repair in the window; diag beacon now
carries canvas size + MW step marker. Folding@home yielded only
~4 min into that boot (5-min watchdog) and a Duino miner was
also running on FREEHPGAMER -- both compete with the
swiftshader emulator; boot/percent pacing unchanged.

1.0.54 — Dec 30, 2026. Modern Android phone-only + dynamic
orientation (Modern Android v1.0.4). Andrew's Mac test looped
19% -> 92% -> 11% -> 86%, then exposed the full Windows desktop
(Teams/widgets/taskbar) and let him use it. Root chain: overlay
readiness was fetched cross-host from agent :8491 and never
arrived in Mac Safari, so unknown readiness was treated as "no
gate" during boot (repair restarted Sunshine twice), confinement
rect never armed, Mac fell back to landscape Display 1 instead of
the virtual display, idle-stop watched obsolete :8080 and killed
the actively viewed emulator after ~5 min, and emulator death
left the host stream live. Fixes: same-origin /fleet/readiness;
unknown readiness fails closed (curtain stays, no repair, truthful
Retry); repair only on explicit ready + 20 s no-frame, parent
watchdog stands down on overlay progress; virtual display for all
clients, portrait/landscape follows the Aero window (resize flip
re-presets, arrange fills VD either orientation, Android wm size
+ short-side density sync); Display 1 fallback crops to the phone
rect; fine-pointer mouse input on desktop, direct touch on
iPhone/iPad; embedded stream never true-fullscreens over Aero's
Recents/Home navbar or iOS clock; heartbeat + real stream ports
(8492/443/48010) keep idle-stop honest; stopped/window-missing
Android curtains the host and Retry relaunches Android; resume
re-arms the arrange/confinement guard.

1.0.53 — Dec 30, 2026. Android stream stall at 19% fixed
(Modern Android v1.0.3). Root chain: qemu was up and
boot_completed but orphaned — agent running/state.json null, so
running/readiness disagreed, idle ran 1586 s+ with no GPU flag
(Folding@home competing), and retries only reloaded the iframe.
Bonus root: readiness.json carries a PowerShell UTF-8 BOM, so the
agent's json.load threw and readiness reported idle; the overlay
gate stage stayed empty and percent parked at the load cap.
Fixes: agent adopts a boot-completed orphan in status/readiness/
startup/idle-watchdog/launch (running persisted, GPU flag back,
activity grace, readiness ready with rect preserved, BOM-safe
reads); overlay advances to Connecting video ~92% when auth is
confirmed and no gate holds; bounded auto-repair — overlay after
12 s auth+ready with no frame (cap 2/10 min) and parent
watchdog/manual Retry POST agent /repair before reloading, which
relaunches Sunshine/MoonlightWeb session without killing the
emulator (cap 3/10 min, 20 s dedupe, truthful capped state).

1.0.52 — Dec 29, 2026. Modern Android reattach after screen
off/background (Andrew 9:47 PM: screen off/on -> loading %, out/
back -> blank white stream, nothing recovered it). Two layers:
(1) Modern Android page (v1.0.2) reloads the stream iframe fresh
on visibility return after >2.5 s hidden / bfcache restore, with
a truthful Reconnecting banner that clears only when the overlay
postMessages frame-live (real decoded frame, not iframe load);
one auto-retry, then honest manual Retry naming a possibly
asleep/hung PC. Initial connect keeps the overlay percent
visible; parent banner only takes over if stuck 90 s.
(2) Stream overlay post-reveal watchdog: 5 s grace on return,
then uniform-white/stalled frame triggers a capped auto-reload
(3 per 10 min, then manual Retry curtain — no reload loop
against a sleeping host); continuous 10 s white/stall while
visible does the same. Diag beacons reconnect events.
Note Dec 29 9:52 PM: FREEHPGAMER ping/tailscale-alive but
MoonlightWeb :8080 HTTP hung >30 s, agent/Caddy unreachable,
SSH banner timeout, WoL no effect — PC userland asleep/hung at
test time, so overlay deploy to PC + live proof pending PC wake.

1.0.51 — Dec 29, 2026. Modern Android idle auto-stop: the
emulator now shuts down 5 minutes after last activity. It never
did before — no idle timer existed; the only 5-minute thing was
monitor sleep restored at session end (display hold capped 6 h).
Dec 29 it ran 2:12 PM into the night with no stream attached,
holding gpu-busy.flag and pausing Folding@home. Activity = a live
stream connection (MoonlightWeb :8080 / Sunshine RTSP :48010),
gyro frames, launch, autopair, or overlay stream-ready; the agent
watchdog checks every 15 s and stop()s cleanly (flag cleared,
display sleep restored), logging to idle-stop.log. Agent restart
grants a fresh 5-minute grace. Android only — local game play has
no stream signal and must not be killed. /status exposes idle.

1.0.50 — Dec 29, 2026. Stream WS origin fix + autopair gating:
Andrew's 2:18-2:19 PM Safari retest (normal + Private) still
looped mint-cooldown after the CHIPS fix, but log evidence shows
pairing/cookie were fine (validate 200, auth/status authenticated
size, cookie sent back). MoonlightWeb server log: "WebSocket
upgrade refused: origin https://host:8502 does not match host
host" — NUC nginx sent Host without the port ($host), so the
stream WS 403'd, the app fell back to the hosts page, and the
overlay's broad refusal regex (NOT PAIRED card text) reset
authOk and re-minted every 20 s. Fixes: nginx Host $http_host
(port preserved) in repo + live conf; overlay mints only after
a status check confirms unauthenticated, refusal text narrowed
to strong MW-BIND/PIN-required phrases + visible PIN input;
agent diag keep-list now actually records ver/autopairWhy/
attempts (v1.0.49 beacon fields were dropped server-side).

1.0.49 — Dec 29, 2026. Pairing cookie CHIPS fix: Andrew's 2:13 PM
Safari live test still looped mint-cooldown with SameSite=Lax;
Caddy access log shows validate 200 then auth/status with no
cookie at all — WebKit drops the unpartitioned session cookie in
the cross-origin Aero iframe chain (8462 -> 8531 -> 8502) under
Strict, None, and Lax alike. NUC stream proxy now emits
SameSite=None; Secure; Partitioned (CHIPS), the opt-in jar keyed
to the top-level Aero site, matching the partitioned MW-BIND
identity storage. Overlay v1.0.49 beacons autopair failure stage
(autopairWhy) so a future loop names itself in overlay-diag.log.

1.0.48 — Dec 29, 2026. Modern Android truthful-state + in-window
stream (modern-android v1.0.1): emulator had restored a frozen
Dec 27 snapshot (Digital Wellbeing ANR) on Dec 28 and sat hung
~21 h while status claimed running; stopped verifiably. Agent
/status now reports android_health (storage-present on the Y: USB
SSD, qemu process, adb boot_completed) with hung/storage-missing
states, clears stale running state when qemu is gone, refuses
launch when Y: is missing, and cold-boots (-no-snapshot-load) on
hung restart. Resume/Launch embed the stream in the same Aero
window (orientation-fitting frame, Back button), no new tab.
Pairing loop root cause: Safari dropped the SameSite=None
mw_session cookie even top-level (validate 200 -> reload
unauthenticated -> mint cooldown); NUC proxy now sets
SameSite=Lax (same nucwol3 host across Aero/app/stream ports).

1.0.47 — Dec 28, 2026. Modern Android split out of Cloud Gaming into
its own standalone Aero app (`modern-android/` v1.0.0, NUC :8531):
hub catalog/card removed (legacy Android stays), launcher entry now
points at the standalone route instead of the hub deep link, stream
launches top-level + NUC proxy sets Partitioned/SameSite=None on the
MoonlightWeb session cookie so Safari stops dropping it in the Aero
iframe (validate 200 -> status unauthenticated -> mint-cooldown loop,
Andrew live test Dec 28). PC Wi-Fi was disconnected with a stale
default route; Ethernet 2 (USB GbE, metric 25) already preferred.
AVD/emulator state untouched.

1.0.45 — Dec 24, 2026. Android pairing mint 429: a successful
mint/validate deleted the persisted autopair state (including
lastMintAt) before reloading, so an unauthenticated reload re-minted
~2 s later and tripped the agent's one-mint-per-10 s floor, under a
frozen "retrying in 10s…" label that really waited ~20 s. Success and
manual Retry now preserve lastMintAt, the retry wait is the max of
backoff, server retry_after, and the remaining 20 s client mint
interval, and the countdown ticks truthfully to the next attempt.

1.0.41 — Dec 17, 2026. Hub title bumped up level with the Service
Launcher Awake/X pills (Andrew, like Speed Check): the push-down
is gone, the h1 is width-capped clear of the pills and wraps
beside them on phones.

1.0.40 — Dec 17, 2026. Hub blank-white regression from the fleet
cache-buster: the Service Launcher appends ?_fresh=<ts> to every
service URL, but the hub server matched exact paths only, so
/?_fresh=... returned an empty 404 (white page under Awake/X, zero
requests reaching the PC — beacon/access logs proved the stream was
never requested). Hub now routes on the parsed path, ignoring query
strings for /, /catalog.json, /health, manifest and icon.

1.0.39 — Dec 17, 2026. iPhone white page in the Service Launcher
iframe: MoonlightWeb's shell sends X-Frame-Options: DENY and CSP
frame-ancestors 'none', and the stream navigates inside the
launcher iframe, so Safari refused to render it (white page under
the Awake/X pills, no request or diag beacon reaching the PC).
Caddy now drops X-Frame-Options and widens only frame-ancestors to
the launcher (:8462) and hub (:8490) origins, other CSP directives
untouched; the hub also cache-busts the stream URL (?_fresh=) so
Safari drops the cached shell + DENY headers.

1.0.38 — Dec 17, 2026. Pairing mint storm fix: the overlay's
150 ms watcher restarted autopair during its own retry backoff
(and after exhaustion), minting ~7x/sec into the agent's 429 and
flickering/stacking curtain text on Andrew's Mac. Backoff and
exhaustion are now sticky (only the Retry button resets), the
overlay is single-instance, the label wraps in a bounded width,
and the mint limit is 12/min for multi-device headroom.

1.0.37 — Dec 17, 2026. Removed the PC Desktop card (whole
FREEHPGAMER desktop view) at Andrew's request — it defeats the
console-like purpose; games launch straight into their stream.
Steam Big Picture browsing stays under the Steam card.

1.0.30 — Dec 17, 2026. Standalone/PWA launch fix: v1.0.29 navigated
to the stream and returned before POSTing /launch, so every system
(Android, Mario Kart) landed on a blank white dead stream page.
Same-tab launch now POSTs first (keepalive), then navigates.

1.0.29 — Dec 17, 2026. Dynamic phone resolution: stream sized to
actual Safari viewport aspect (1178 wide), arrange guard resizes
Android display (adb wm size + density) to virtual-display aspect,
contain/no-crop (status bar visible, bottom-row touch fixed),
percent finishing sweep (no 19% -> BOOM), Gyro/Awake/X right-aligned
with in-stream one-shot gyro permission button, hub PWA standalone
manifest + Add to Home Screen hint for true fullscreen.

1.0.28 — Dec 17, 2026. 100% fullscreen Android benchmark: only X +
Awake over Android. SHARE/STOP header hidden, video/canvas cover-fit
(no letterbox, touch mapping cover-aware), sensitivity 0.7, emulator
oversized on full VD Bounds (title/borders off-capture, no wallpaper
strips), guard settled (max 3 fill attempts/topology, refocus-only --
recenter loop was the violent vibration).

1.0.27 — Dec 17, 2026. Android VD gate + real drag. Live test:
landscape desktop letterboxed, emulator small, swipes hypersensitive/
horizontal dead, X/Awake lost. Root causes: MoonlightWeb disables VD
between streams and hub gated VD link on driver Started (chicken-egg
-> Display 1); touch_screen converts swipes to mouse-wheel. Now VD
ready when installed (MW enables on VD launch), patched
StreamViewTouch sends press-drag-release for Android (1:1), touch
sensitivity 1, fs handle shown, persistent X/Awake pill in stream.

1.0.26 — Dec 17, 2026. Percent pacing + synchronous preset.
Andrew: percent loaded to 95 super quick then hung. Display percent
now eases by time toward a phase-weighted target (load 0-20,
pairing 20-30, lifecycle 30-55, Android boot 55-85, video connect
85-99, 100 only on a decoded frame) with current phase text.
Overlay script tag is synchronous so per-system settings preset
runs before the app reads them (async raced auto-launch).

1.0.25 — Dec 17, 2026. Android portrait + direct touch, per Andrew
live test: stream was a landscape Windows desktop, emulator small
center, mouse cursor, Teams/widgets/Zoom visible, touch-controls
help overlay, stuck 95%. MoonlightWeb device size is forced
landscape, so the hub now passes &fleet=<system> and the overlay
presets settings before the app reads them — Android: custom
portrait 1178x2556 virtual display, touch_screen (tap = touch at
that spot, no cursor), others_off, no touch-pad, fullscreen;
games restore Auto + mouse. Shortcuts slide hidden. Overlay
reveals on a decoded video frame, not main-content text.
arrange-android minimizes all non-emulator windows (log once),
fills the portrait capture (oversize correction), and recenters
when the virtual display attaches after arrange / phone not filling.

1.0.24 — Dec 17, 2026. No PIN anywhere, per Andrew. MoonlightWeb
fundamentally pairs each browser once (MW-BIND key registered at PIN
login), so the fleet automates that pairing behind the loading
curtain: the tailnet-only PC agent's POST /autopair mints a PIN via
the localhost admin API (rate-limited; admin keys/writes still blocked
at the proxy, stream still tailnet-only), the overlay validates it
immediately with this browser's own pairing key and reloads signed
in. Andrew never sees or types a PIN; a failed auto-pair lifts the
curtain to MoonlightWeb's PIN screen as honest fallback.
mint-session.ps1 remains a manual fallback only.

1.0.23 — Dec 17, 2026. Pairing refusal fix: Andrew's iPhone Android
launch sat at the overlay's 95% cap, then "This host refused this
browser, so the stream was not started. Pair it again with a PIN."
Root cause: the shared injected session (1.0.7) had been bound by
MW-BIND to another browser's pairing key; auth/status still said
authenticated, launch was key_refused. Proxy now injects nothing and
passes Set-Cookie through, so each browser pairs once with a PIN and
keeps its own ~90-day session; mint-session.ps1 prints a PIN; the
monthly refresh task is disabled; the PC agent reads MoonlightWeb
directly on loopback (local privilege) for app links. The loading
overlay now lifts immediately when MoonlightWeb shows a PIN/refusal
instead of hiding it behind the percent.

1.0.11 — Dec 16, 2026. Per-game Steam buttons, per Andrew: the PC
agent auto-discovers installed Steam games from appmanifests
(Terraria, tModLoader, 1v1.LOL at first check; Steamworks
redistributables excluded) and the hub renders one launch button
per game, each opening the stream in a new tab and launching via
Steam -applaunch <appid>. New installs appear automatically;
owned-but-not-installed titles install via the Big Picture button.

1.0.10 — Dec 16, 2026. Steam gets its own hub card at Andrew's request
so Windows Steam games are playable over the cloud stream: Big
Picture for controller-friendly library browsing, plus direct
Terraria (105600) and tModLoader (1281930) launch buttons via
Steam -applaunch. Same one-tap stream + gpu-busy pattern; Stop game
deliberately does not kill Steam, so downloads/updates keep going.

1.0.9 — Dec 16, 2026. Stream page first load fixed after Andrew's Mac
Safari test stalled twice at the loading percent and hit MoonlightWeb's
"no file arrived for 10 s" boot-watchdog error (the percent going
backwards was bootWatch auto-reloading after a 10s stall, restarting
the count). The 182-module graph no longer proxies file-by-file
through MoonlightWeb's HTTP server: Caddy serves a synced, pre-gzipped
copy of the frontend static assets directly
(pc-agent/moonlight-proxy/sync-static.ps1, re-run with
apply-loading-overlay.ps1 after MoonlightWeb updates); page shell,
API and WebSocket still pass through with the injected session.

1.0.8 — Dec 16, 2026. Legacy Android is real and installed, and the
stream page shows a loading percentage, per Andrew. The old
Android_X86_64 VirtualBox VM was deleted at his word; Google still
serves an official API 10 (2.3.7) x86 image, but the modern emulator
cannot boot it (zygote restart loop), so legacy uses the archived
Android-x86 2.3 VM ISO from the Internet Archive, installed to a
VirtualBox disk on Y: (boot-verified to the Gingerbread home
screen). The MoonlightWeb frontend gains a loading overlay
(pc-agent/moonlight-proxy/loading-overlay.js, re-applied after
MoonlightWeb updates by apply-loading-overlay.ps1): a real percent
from loaded resources, capped at 95% until the stream UI renders,
then 100% and it fades away; an honest still-loading message at 30s.

1.0.7 — Dec 16, 2026. One tap into the stream, no PIN, per Andrew:
hub game buttons open the MoonlightWeb `#go=` app link for Display 1
in a new tab and launch the game into that desktop, instead of
launch-then-open-stream-then-PIN-then-pick-a-display. Clearing the
PIN does not open MoonlightWeb access, so the Caddy proxy injects a
minted long-lived streaming session (mint-session.ps1, monthly
refresh task, session file PC-only); Tailscale is the gate. Logout
is answered by the proxy so the shared session can't be killed from
the stream page; admin still requires localhost/password.

1.0.6 — Dec 16, 2026. BlueStacks option removed completely per
Andrew: hub button, PC-agent launch spec, and stop-list entry gone.
The modern Android card now offers only the real Android 16 Google
Play image. (The BlueStacks app itself was not uninstalled.)

1.0.5 — Dec 16, 2026. Modern Android is real Android now, per Andrew:
BlueStacks demoted to a fallback button; the main button launches
Google's official emulator with the Android 16 (API 36) Play Store
x86_64 image, SDK/AVD on Y:\Android (C: nearly full), WHPX accel,
host GPU. Headless boot verified (sys.boot_completed, Play Store +
GMS present, abilist includes arm64-v8a). First GUI launch finishes
Android setup/sign-in in the stream.

1.0.4 — Dec 16, 2026. MoonlightWeb blank-page fix: its web UI is
187 modules / 4.6 MB served uncompressed with no-cache, so a phone
first load sat on a blank grid. A local Caddy proxy on the PC
(pc-agent/moonlight-proxy/Caddyfile, scheduled task
MoonlightWebProxy, 127.0.0.1:8492) gzips and caches static assets
for an hour; Tailscale Serve :8490 points at it. Login render
~20s+ -> 3.8s in headless Firefox.

1.0.3 — Dec 16, 2026. Mario Kart 8 joins the Wii U card. Andrew
remembered it was loose multi-folder files, not one .wua: base game +
v64 update + DLC extracted on the PC, update/DLC installed into
Cemu's mlc, hub button launches Turbo.rpx.

1.0.2 — Dec 16, 2026. Game buttons stretch to fill their card with
centered labels, and the hub follows the phone's automatic
light/dark appearance (prefers-color-scheme), per Andrew.

1.0.1 — Dec 16, 2026. Hub action buttons (Open stream / Gyro /
Calibrate gyro / Stop game) are one full-width button per line in
portrait and a 2x2 grid in landscape, per Andrew's phone screenshot.

1.0.0 — Dec 15, 2026. First end-to-end proof: New Super Mario Bros. Wii
launched from the hub API into Dolphin in the interactive session.
