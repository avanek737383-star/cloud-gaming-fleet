// Cloud Gaming Fleet loading overlay for MoonlightWeb (Dec 16, 2026).
// Andrew's preference: show a real loading percentage, then get out of
// the way the moment the stream UI actually appears.
(function () {
  "use strict";
  // Single instance (Dec 17, 2026 Mac video): a second copy of this
  // script stacked a second curtain/label over the first and both
  // autopair loops hammered mint. One overlay per page, period.
  if (window.__fleetLoadingOverlay) return;
  window.__fleetLoadingOverlay = true;
  var OVERLAY_VERSION = "1.0.67";

  // Android portrait + direct touch (Andrew live test Dec 17, 2026):
  // MoonlightWeb's device size is forced landscape, so the virtual
  // display was a landscape Windows desktop with the emulator small
  // in the middle, mouse-cursor input, Teams/widgets visible. For
  // Android, preset this browser's MoonlightWeb settings BEFORE the
  // app reads them: custom portrait 1178x2556 (iPhone shape, even
  // dims), touch_screen (tap = touch at that spot, no cursor),
  // others_off (physical screens dark, VD only), no on-screen
  // touch-pad, fullscreen on start. Other systems restore Auto +
  // mouse. Hub passes &fleet=<system> in the hash; a direct resume
  // is caught by the readiness poll (preset + one reload).
  // Dynamic phone resolution (Andrew Dec 17, 2026): Safari chrome
  // eats height, so viewport aspect != full-screen 1178x2556; a
  // full-screen-shaped stream cover-cropped the Android status bar
  // under the URL bar and offset touch. Size the stream to the
  // ACTUAL viewport aspect (width 1178 portrait) so the whole
  // Android screen, status bar included, fits with no crop. The
  // arrange guard matches the emulator display (adb wm size) to
  // the virtual-display aspect, so no wallpaper strips either.
  function dynamicSize(vw, vh) {
    vw = vw || 390; vh = vh || 700;
    function even(n) { return Math.max(2, Math.round(n / 2) * 2); }
    if (vh >= vw) return { width: 1178,
      height: Math.min(2800, Math.max(1200, even(1178 * vh / vw))) };
    return { height: 1178,
      width: Math.min(2800, Math.max(1200, even(1178 * vw / vh))) };
  }
  function fleetSettingsFor(system, existing, viewport, opts) {
    var cur = existing || {};
    var next = {};
    for (var k in cur) next[k] = cur[k];
    if (system === "android") {
      // Direct touch is for a finger on glass. On Andrew's Mac the
      // same preset made mouse drags grabby/poor (Dec 30, 2026:
      // widget rearranging fought him); a fine pointer gets normal
      // absolute mouse input into the emulator window instead.
      var coarse = !opts || opts.coarsePointer !== false;
      next.touch_screen = coarse;
      next.stream_resolution = "custom";
      var dyn = dynamicSize(viewport && viewport.width,
                            viewport && viewport.height);
      // Hysteresis in BOTH orientations: Safari chrome / Aero window
      // nudges must not feed the preset-reload loop, but a real
      // portrait<->landscape flip or >3% aspect change re-presets so
      // Android itself rotates and fills the new window shape.
      var curAspect = (cur.stream_custom_width && cur.stream_custom_height)
        ? cur.stream_custom_width / cur.stream_custom_height : 0;
      var dynAspect = dyn.width / dyn.height;
      var keepDims = curAspect &&
        ((curAspect >= 1) === (dynAspect >= 1)) &&
        Math.abs(curAspect - dynAspect) / dynAspect <= 0.03;
      next.stream_custom_width = keepDims
        ? cur.stream_custom_width : dyn.width;
      next.stream_custom_height = keepDims
        ? cur.stream_custom_height : dyn.height;
      next.others_off = true;
      next.touch_pad_mode = "never";
      next.touch_sensitivity = coarse ? 0.7 : 1;
      // Native portrait, no upscale blur (Andrew Dec 17, 2026):
      // custom 1178x2556 is exact on VD; named fps+size exempt
      // pixel-budget downscale; enhancement off. Bitrate 24 Mbps
      // (Jan 1, 2027 swipe lag): 40 Mbps at 1752x1178/60 queued
      // encode/decode behind the gesture; 24 still leaves UI text
      // clean on HEVC/H.264 and shortens the input->photon path.
      next.stream_fps = 60;
      next.stream_bitrate = 24000;
      next.stream_bitrate_auto = false;
      next.video_enhancement = "off";
      next.power_save = false;
      // Embedded in Aero (iPhone especially): the app area between
      // the Recents/Home navbar and under the iOS clock IS the
      // fullscreen area. MoonlightWeb true-fullscreen would escape
      // that shell and cover the navbar/clock, so only a top-level
      // stream page auto-fullscreens.
      var embedded = !!(opts && opts.embedded);
      next.hide_fs_handle = embedded;
      next.fullscreen_on_start = !embedded;
      next.fleet_managed_system = "android";
    } else if (cur.fleet_managed_system === "android") {
      next.touch_screen = false;
      next.stream_resolution = "auto";
      next.touch_pad_mode = "auto";
      next.touch_sensitivity = 2.2;
      next.others_off = true;
      next.fullscreen_on_start = true;
      next.fleet_managed_system = system || "other";
    } else {
      return null;
    }
    return JSON.stringify(next) === JSON.stringify(cur) ? null : next;
  }
  function applyFleetSettings(system) {
    try {
      var raw = localStorage.getItem("mw-streaming-settings");
      var cur = raw ? JSON.parse(raw) : {};
      var coarse = true;
      try {
        coarse = !window.matchMedia ||
          window.matchMedia("(pointer: coarse)").matches;
      } catch (e) {}
      var embedded = false;
      try { embedded = window.self !== window.top; } catch (e) {
        embedded = true;
      }
      var next = fleetSettingsFor(system, cur,
        { width: window.innerWidth, height: window.innerHeight },
        { coarsePointer: coarse, embedded: embedded });
      if (!next) return false;
      localStorage.setItem("mw-streaming-settings", JSON.stringify(next));
      return true;
    } catch (e) { return false; }
  }
  // Persistent launch state (Dec 22, 2026 reload loop): MoonlightWeb
  // strips the #fleet=<system> hash after the first autopair reload,
  // and sessionStorage does not reliably persist in Andrew's framed
  // phone context, so every reload looked like a fresh direct-resume:
  // preset -> reload -> hash gone -> preset -> reload, minting a
  // pairing PIN each cycle until the agent rate-limited. Launch
  // state therefore lives in localStorage AND the URL hash, with a
  // hard cap on preset reloads per launch.
  function storeGet(key) {
    try { var v = localStorage.getItem(key);
          return v ? JSON.parse(v) : null; } catch (e) { return null; }
  }
  function storeSet(key, val) {
    try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) {}
  }
  function storeDel(key) {
    try { localStorage.removeItem(key); } catch (e) {}
  }
  var PRESET_CAP = 2, PRESET_WINDOW_MS = 10 * 60 * 1000;
  var presetReloadPending = false;
  function presetCount(system, now) {
    var st = storeGet("fleet-preset-state");
    if (!st || st.system !== system ||
        now - (st.at || 0) > PRESET_WINDOW_MS) return 0;
    return st.count || 0;
  }
  // Pure decision (unit-tested): given persisted preset state and
  // whether settings actually changed, reload / cap / no-op.
  function presetDecision(state, system, settingsChanged, now) {
    if (!settingsChanged) return "none";  // already matches: no reload
    var count = (!state || state.system !== system ||
                 now - (state.at || 0) > PRESET_WINDOW_MS)
                ? 0 : (state.count || 0);
    return count >= PRESET_CAP ? "cap" : "reload";
  }
  // Pure (unit-tested): reload hash keeps the MoonlightWeb #go= app
  // alias and display mode, or the reloaded page sits on the picker.
  function reloadHash(system, presetN, go, display) {
    return "#fleet=" + system +
      (presetN ? "&preset=" + presetN : "") +
      (go ? "&go=" + go : "") +
      (display ? "&display=" + display : "");
  }
  function reloadWithFleet(system, presetN) {
    presetReloadPending = true;
    storeSet("fleet-last-system", { system: system, at: Date.now() });
    try {
      history.replaceState(null, "", location.pathname +
        location.search +
        reloadHash(system, presetN, fleetGo, fleetDisplay));
    } catch (e) {}
    location.reload();
  }
  var fleetSystem = null, urlPresetCount = 0, fleetDisplay = null,
      fleetGo = null;
  try {
    var fm = /[#&]fleet=([a-z-]+)/.exec(location.hash || "");
    if (fm) fleetSystem = fm[1];
    var pm = /[#&]preset=(\d+)/.exec(location.hash || "");
    if (pm) urlPresetCount = parseInt(pm[1], 10) || 0;
    var dm = /[#&]display=([a-z-]+)/.exec(location.hash || "");
    if (dm) fleetDisplay = dm[1];
    var gm = /[#&]go=([A-Za-z0-9_-]+)/.exec(location.hash || "");
    if (gm) fleetGo = gm[1];
  } catch (e) {}
  if (fleetDisplay) storeSet("fleet-display", fleetDisplay);
  else fleetDisplay = storeGet("fleet-display");
  if (fleetGo) storeSet("fleet-go", { go: fleetGo, at: Date.now() });
  else {
    var lastGo = storeGet("fleet-go");
    if (lastGo && lastGo.go &&
        Date.now() - (lastGo.at || 0) < 15 * 60 * 1000)
      fleetGo = lastGo.go;
  }
  if (!fleetSystem) {
    // Hash stripped by the app: restore the launch system if fresh.
    var lastSys = storeGet("fleet-last-system");
    if (lastSys && lastSys.system &&
        Date.now() - (lastSys.at || 0) < 15 * 60 * 1000)
      fleetSystem = lastSys.system;
  }
  if (fleetSystem) {
    storeSet("fleet-last-system",
             { system: fleetSystem, at: Date.now() });
    applyFleetSettings(fleetSystem);
  }
  // Android drag mode (Dec 17, 2026): MoonlightWeb touch_screen
  // converts one-finger swipes to mouse-WHEEL scroll (Windows
  // design) -- emulator got hypersensitive vertical wheel, dead
  // horizontal, jittery shade. Patched StreamViewTouch reads this
  // flag and sends a real press-drag-release instead (1:1 finger).
  try {
    var coarsePointer = !window.matchMedia ||
      window.matchMedia("(pointer: coarse)").matches;
    if (fleetSystem === "android" && coarsePointer)
      localStorage.setItem("fleet-android-drag", "1");
    else if (fleetSystem)
      localStorage.removeItem("fleet-android-drag");
    // Any-pointer Android input flag (Jan 1, 2027): patched
    // StreamView/StreamViewTouch read it per wheel/scroll event to
    // scale Mac trackpad wheel + two-finger scroll down for the
    // emulator (a small swipe was flinging Android pages).
    if (fleetSystem === "android")
      localStorage.setItem("fleet-android-input", "1");
    else if (fleetSystem)
      localStorage.removeItem("fleet-android-input");
  } catch (e) {}
  // No touch-controls help slide (Andrew: "we don't need this
  // overlay") -- direct touch needs no gesture legend over the phone.
  try {
    var hideStyle = document.createElement("style");
    hideStyle.textContent = ".shortcuts-slide{display:none!important}" +
      (fleetSystem === "android" ?
        // Benchmark (Andrew Dec 17): only Gyro/Awake/X over fullscreen
        // Android. Hide SHARE/STOP header; video contain (stream is
        // sized to viewport aspect, so contain = edge-to-edge with
        // NO crop -- cover hid the status bar and broke bottom-row
        // touch mapping, Dec 17 live test).
        ".stream-header{display:none!important}" +
        ".stream-overlay{background:#000!important}" +
        ".stream-canvas-area{position:absolute!important;inset:0!important}" +
        // touch-action none: browser gesture/scroll chaining must
        // never sit between finger and emulator (swipe delay).
        ".stream-canvas-area,.stream-video,.stream-canvas{touch-action:none!important}" +
        "html,body{overscroll-behavior:none!important}" +
        ".stream-video,.stream-canvas{width:100%!important;height:100%!important;object-fit:contain!important}" : "");
    (document.head || document.documentElement).appendChild(hideStyle);
  } catch (e) {}
  var EXPECTED_RESOURCES = 200;      // ~187 JS modules + CSS/locales/icons
  var EXPECTED_BYTES = 1200000;      // gzipped first-load ballpark
  var seen = 0, bytes = 0, pct = 0, done = false, overlay = null, label = null, bar = null;
  // Readiness gate (Dec 16, 2026): for an Android launch the overlay
  // stays up — hiding desktop/boot clutter — until the PC agent
  // reports boot_completed + window centered/focused + clutter
  // hidden. Percent comes from real milestones, capped <100 until
  // ready; a stall shows a clear error with a show-anyway button.
  var gate = null, gatePct = 0, gateStage = "", gateError = null,
      gateCheckedAt = 0, streamReady = false;
  // Truthful pairing countdown (Dec 24, 2026): render() ticks every
  // 150 ms, so a retry label can count down to the real next attempt
  // instead of freezing at its initial "retrying in 10s…" value.
  var autopairRetryWhy = null, autopairRetryUntil = 0;
  // Race fix (Dec 16, 2026 live failure): the overlay finished
  // before the first /readiness fetch returned, because gate was
  // still null (= "no gate") while the fetch was in flight — hard
  // refresh could not fix it. gateChecked stays false until the
  // first answer (or repeated failures) so maybeFinish waits.
  var gateChecked = false, gateFailures = 0, idleStreak = 0,
      stoppedStreak = 0, stoppedShown = false, lastProgressPost = 0;
  // Input confinement (Andrew, Dec 16, 2026): in a game/Android
  // session, interaction ONLY with the game/phone — no desktop,
  // Start menu, or taskbar. Client layer: desktop-shortcut keys
  // blocked; Android clicks outside the phone rect ignored. Host
  // layer (focus-guard/arrange): foreground + taskbar + ClipCursor.
  var confineSystem = (fleetSystem === "android") ? "android" : null,
      phoneRect = (fleetSystem === "android" && fleetDisplay === "vd")
        ? { x: 0, y: 0, w: 1, h: 1 } : null;
  var CONFINED = { android: 1, "android-legacy": 1, cemu: 1,
                   dolphin: 1, azahar: 1 };
  var STAGE_TEXT = {
    "stopping-previous": "Stopping previous session",
    cooldown: "Cooldown", launching: "Launching",
    "window-wait": "Waiting for game window",
    starting: "Starting Android",
    "emulator-running": "Emulator running", "window-found": "Phone window open",
    "clutter-hidden": "Clearing the desktop", "centered-focused": "Centering the phone",
    "adb-connected": "Android booting", "boot-completed": "Almost ready",
    "window-missing": "Finding the phone window",
    stopped: "Android stopped"
  };
  // Arrange cycles emulator/window/clutter/center/adb writes every
  // loop; stage text must never walk backward (Dec 31, 2026 video:
  // Centering -> Clearing -> Booting -> Phone window at 82%).
  var STAGE_RANK = { "stopping-previous": 1, cooldown: 2, launching: 3,
    starting: 4, "emulator-running": 5, "window-found": 6,
    "clutter-hidden": 7, "centered-focused": 8, "adb-connected": 9,
    "boot-completed": 10, ready: 11 };
  function monotonicStage(current, next) {
    if (!next) return current || "";
    if (next === "stopped" || next === "window-missing" ||
        next === "error") return next;
    return (STAGE_RANK[next] || 0) >= (STAGE_RANK[current] || 0)
      ? next : current;
  }
  var gateAt = 0, gateStageSince = 0;
  function clearGateError() {
    // A transient stopped/idle poll must not latch forever: later
    // Android progress/ready is proof of life (Dec 31, 2026 82%).
    // Pairing/other errors keep their own retry path.
    if (gateError && !/Android stopped|Checking Android|Couldn/.test(gateError))
      return;
    gateError = null;
    if (overlay) {
      var btn = overlay.querySelector("#fleet-retry-gate");
      if (btn) btn.remove();
    }
  }

  // Percent pacing (Andrew Dec 17, 2026): percent loaded to 95
  // super quick then hung -- resources + already-booted milestones
  // front-loaded everything, then the real wait (pairing/stream
  // connect) had no percent left. Display percent now eases toward
  // a phase-weighted target at a bounded rate, spread across real
  // milestones: page load 0-20, pairing 20-30, launch lifecycle
  // 30-55, Android boot 55-85, video connect 85-99, 100 only on a
  // decoded frame. Phase text always names the current phase.
  var displayPct = 0, pairingPhase = false, repairingPhase = false,
      lastPaceAt = 0;
  // Monotonic percent across reloads (Jan 1, 2027 8:01 PM video:
  // 92% Connecting -> Reconnecting -> reload -> back to 1% and
  // load from there). Autopair/repair/reconnect reloads are the
  // SAME attempt, so the percent floor persists (3 min) and the
  // reloaded overlay resumes from it, never from 0/1. Cleared on
  // frame-live; a genuinely new launch after that starts fresh.
  var PCT_FLOOR_MS = 3 * 60 * 1000, pctFloorSaved = -1;
  function savePctFloor(pct) {
    var v = Math.min(98, Math.max(0, Math.round(pct || 0)));
    if (v === pctFloorSaved) return;
    pctFloorSaved = v;
    storeSet("fleet-pct-floor",
             { pct: v, stage: gateStage || "", at: Date.now() });
  }
  (function restorePctFloor() {
    var st = storeGet("fleet-pct-floor");
    if (st && pctFloorRestore(st, Date.now()) > 0) {
      displayPct = pctFloorRestore(st, Date.now());
      pctFloorSaved = displayPct;
      if (st.stage && st.stage !== "stopped") gateStage = st.stage;
    }
  })();
  var authChecked = false, authOk = false, authCheckedAt = 0;
  function phaseTarget(stage, gatePercent, resourcePct, hasVideo, authReady, ageOverrideS) {
    if (hasVideo) return 100;
    var load = Math.min(20, Math.round((resourcePct || 0) * 0.2));
    // Dec 30, 2026 19% park: auth was fine and the host was ready,
    // but gateStage stayed empty (readiness reported idle), so the
    // target never left the load phase. Auth confirmed + gate
    // checked with no gate holding = video connecting (~92),
    // never a load-phase park.
    if (!stage && authReady) return 92;
    if (!stage) return pairingPhase ? Math.max(load, 25) : load;
    var lifecycle = { "stopping-previous": 35, cooldown: 42,
                      launching: 50, "window-wait": 55 };
    if (lifecycle[stage]) return lifecycle[stage];
    var android = { starting: 58, "emulator-running": 65,
                    "window-found": 70, "clutter-hidden": 74,
                    "centered-focused": 76, "adb-connected": 80,
                    "boot-completed": 87 };
    if (android[stage]) {
      // Long real waits creep within the phase cap by elapsed
      // time: visibly alive, never claiming the next milestone.
      // Jan 1, 2027 log proof: overlay v1.0.62 WAS live and 82%
      // sat 14:02:36->14:02:46, reaching only 83 by :56 (+1/15s
      // read as stuck). Now +1/4s at adb/boot, caps below the
      // next milestone, so a ~27s guest boot visibly advances
      // 80->85 before boot-completed lands at 87.
      var ageS = typeof ageOverrideS === "number" ? ageOverrideS :
        (gateStageSince ? (Date.now() - gateStageSince) / 1000 : 0);
      var cap = stage === "adb-connected" ? 85 :
                stage === "boot-completed" ? 91 :
                stage === "centered-focused" ? 79 : android[stage];
      var stepS = cap > android[stage] ? 4 : 15;
      return Math.min(cap, android[stage] + Math.floor(ageS / stepS));
    }
    if (stage === "ready") {
      var readyAgeS = typeof ageOverrideS === "number" ? ageOverrideS :
        (gateStageSince ? (Date.now() - gateStageSince) / 1000 : 0);
      return Math.min(98, 92 + Math.floor(readyAgeS / 5));
    }
    return Math.max(load, Math.min(85, gatePercent || 0));
  }
  function paceStep(display, target, elapsedMs) {
    // Bounded rise by TIME (render fires per resource event, so a
    // per-render step would jump): +1% per 150ms spreads 0->95 over
    // ~14s minimum instead of jumping then hanging. Never backward;
    // completion jumps straight to 100.
    if (display >= target) return display;
    // Finishing sweep (Andrew Dec 17: 19% -> BOOM video): even when
    // every phase completes instantly (resume), percent sweeps to
    // 100 in bounded steps (~+4 per 50ms tick, ~1s from 19) and
    // the curtain lifts only at 100, after the first frame.
    if (target >= 100) {
      var sweep = Math.min(5, Math.max(1,
        Math.floor((elapsedMs || 50) / 12.5)));
      return Math.min(100, display + sweep);
    }
    var rise = Math.max(0, Math.floor((elapsedMs || 0) / 150));
    return Math.min(target, display + rise);
  }
  function authReadyNoGate() {
    // Dec 30, 2026 Mac loop: readiness fetch failures were treated
    // as "no gate" while Android was still booting, so no-frame
    // repair restarted Sunshine twice and the percent restarted
    // 19 -> 92 -> 11 -> 86. Only an explicit ready stage counts.
    return authOk && gateChecked && gateStage === "ready" &&
      !gate && !gateError;
  }
  function phaseText() {
    if (repairingPhase) return "Repairing stream session (usually under a minute)";
    if (pairingPhase) return "Pairing this device";
    if (gate && STAGE_TEXT[gateStage]) return STAGE_TEXT[gateStage];
    if (gateStage === "ready") return "Connecting video";
    if (authReadyNoGate()) return "Connecting video";
    if (fleetSystem === "android" && !gateChecked)
      return "Checking Android";
    if (streamReady) return "Connecting video";
    return "Loading stream";
  }
  function render() {
    if (!overlay || done) return;
    var target = phaseTarget(gate ? gateStage : (gateStage === "ready" ? "ready" : null),
                             gatePct, pct, false, authReadyNoGate());
    var now = Date.now();
    displayPct = paceStep(displayPct, target,
                          lastPaceAt ? now - lastPaceAt : 150);
    lastPaceAt = now;
    if (gateError) {
      label.textContent = autopairRetryWhy && autopairRetryUntil > now
        ? "Pairing this device (" + autopairRetryWhy +
          ") — retrying in " +
          Math.ceil((autopairRetryUntil - now) / 1000) + "s…"
        : gateError;
      bar.style.width = displayPct + "%";
      return;
    }
    label.textContent = phaseText() + "\u2026 " + displayPct + "%";
    bar.style.width = displayPct + "%";
    savePctFloor(displayPct);
    // Parent watchdog coordination: progress is proof of life, so
    // the Modern Android page must not fire its own repair while
    // boot/connect is visibly advancing here.
    if (now - lastProgressPost > 4000) {
      lastProgressPost = now;
      try { window.parent.postMessage(
        { fleet: "progress", pct: displayPct, stage: gateStage,
          phase: phaseText() }, "*"); } catch (e) {}
    }
  }
  function pollGate() {
    gateCheckedAt = Date.now();
    // Same-origin via Caddy (/fleet/readiness -> agent :8491), like
    // autopair/repair/diag. The cross-host :8491 fetch failed from
    // Andrew's Mac Safari on Dec 30, 2026, so gate/confinement state
    // never arrived: repair fired during boot and clicks outside
    // the phone reached Teams/the host desktop.
    fetch("/fleet/readiness", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        gateChecked = true;
        gateFailures = 0;
        var age = Date.now() / 1000 - (d.at || 0);
        confineSystem = (d.system && CONFINED[d.system]) ? d.system
          : (fleetSystem === "android" ? "android" : null);
        try {
          if (d.system === "android")
            localStorage.setItem("fleet-android-input", "1");
          else if (d.system)
            localStorage.removeItem("fleet-android-input");
        } catch (e) {}
        if (d.system && d.system !== fleetSystem) {
          // Direct resume (no hub hash): settings were read at page
          // load, so preset for the live system and reload -- capped.
          // The old guard keyed sessionStorage by the readiness
          // timestamp, which changes every poll, so it never guarded
          // anything (Dec 22, 2026 loop). Count persists in
          // localStorage; hash carries fleet+preset across reload.
          var changed = applyFleetSettings(d.system);
          var decision = presetDecision(
            storeGet("fleet-preset-state"), d.system, changed,
            Date.now());
          // Orientation flip bypasses the preset cap (Jan 1, 2027
          // evening): a stale landscape preset in a portrait window
          // (or the reverse after rotating) letterboxed Android
          // with desktop slivers, and the cap blocked the one
          // reload that would fix the shape.
          if (changed && decision === "cap") {
            var vpAspect = window.innerWidth / window.innerHeight;
            var dyn = dynamicSize(window.innerWidth, window.innerHeight);
            var stored = {};
            try { stored = JSON.parse(
              localStorage.getItem("mw-streaming-settings") || "{}");
            } catch (e) {}
            var storedAspect = (stored.stream_custom_width &&
              stored.stream_custom_height)
              ? stored.stream_custom_width / stored.stream_custom_height
              : 0;
            if ((vpAspect >= 1) !== (dyn.width / dyn.height >= 1) ||
                (storedAspect && (storedAspect >= 1) !== (vpAspect >= 1))) {
              decision = "reload";
              storeSet("fleet-preset-state",
                       { system: d.system, count: 0, at: Date.now() });
              urlPresetCount = 0;
            }
          }
          // URL-carried count is the zero-storage hard cap: if the
          // hash already says preset=2, never reload again even if
          // localStorage is unavailable/not persisting.
          if (urlPresetCount >= PRESET_CAP) decision = "cap";
          if (decision === "reload") {
            var n = Math.max(presetCount(d.system, Date.now()),
                             urlPresetCount) + 1;
            storeSet("fleet-preset-state",
                     { system: d.system, count: n, at: Date.now() });
            reloadWithFleet(d.system, n);
            return;
          }
          fleetSystem = d.system;
          storeSet("fleet-last-system",
                   { system: d.system, at: Date.now() });
          if (decision === "cap" && !gateError) {
            gateError = "Pairing didn\u2019t stick \u2014 tap Retry.";
            showRetryPairing();
          }
        }
        if (d.system === "android" && d.rect) phoneRect = d.rect;
        else if (fleetSystem === "android" && fleetDisplay === "vd")
          phoneRect = { x: 0, y: 0, w: 1, h: 1 };
        else if (d.system !== "android") phoneRect = null;
        var androidStopped = fleetSystem === "android" &&
          (!d.system || d.stage === "stopped" ||
           d.stage === "window-missing" || d.stage === "error");
        if (done && androidStopped) {
          // Emulator died / idle-stopped / window vanished after
          // reveal: cover the host desktop immediately (Dec 30,
          // 2026 Teams screenshot) instead of leaving a live remote
          // Windows session where Android used to be.
          stoppedStreak += 1;
          if (stoppedStreak >= 2) showAndroidStopped(d);
          return;
        }
        stoppedStreak = 0;
        if (d.system && !d.ready && age < 360) {
          gate = d;
          gatePct = Math.max(gatePct, Math.min(d.percent || 0, 95));
          // New launch timestamp = new cycle: stage may restart;
          // within one launch arrange cycles must not walk back.
          if (d.at && gateAt && d.at !== gateAt) gateStage = "";
          if (d.at) gateAt = d.at;
          var nextStage = monotonicStage(gateStage, d.stage || "");
          if (nextStage !== gateStage) gateStageSince = Date.now();
          gateStage = nextStage;
          idleStreak = 0;
          if (d.system === "android" && !d.error &&
              d.stage !== "stopped" && d.stage !== "window-missing")
            clearGateError();
          if (d.error) {
            gateError = d.error;
            if (fleetSystem === "android") showGateRetry();
            else showAnyway();
          }
        } else if (!d.system && fleetSystem === "android") {
          idleStreak += 1;
          // Idle/no-system is weak evidence (torn readiness read or
          // a failed process probe): require ~8 s of it, and any
          // later Android progress clears the error above.
          if (idleStreak >= 8) {
            gate = d; gateStage = "stopped";
            gateError = "Android stopped — tap Retry to launch it again.";
            showGateRetry();
          }
        } else if (gate && !d.system) {
          idleStreak += 1;
          if (idleStreak >= 2) { gate = null; maybeFinish(); }
        } else {
          idleStreak = 0; gate = null;
          if (d.ready && d.system) {
            if (d.at) gateAt = d.at;
            if (gateStage !== "ready") gateStageSince = Date.now();
            gateStage = "ready";
            clearGateError();
            applyPhoneCrop();
          }
          maybeFinish();
        }
        render();
      })
      .catch(function () {
        gateFailures += 1;
        if (fleetSystem === "android") {
          // Never guess "no gate" for Android: unknown readiness
          // means curtain stays, no repair, no host reveal.
          if (gateFailures >= 8 && !done) {
            gateError = "Couldn\u2019t check Android on FREEHPGAMER — " +
              "tap Retry, or wake/check the PC.";
            showGateRetry(); render();
          }
          return;
        }
        if (gateFailures >= 8) { gateChecked = true; maybeFinish(); }
      });
  }
  function showAnyway() {
    if (!overlay || overlay.querySelector("#fleet-anyway")) return;
    var btn = document.createElement("button");
    btn.id = "fleet-anyway";
    btn.textContent = "Show stream anyway";
    btn.style.cssText = "padding:10px 18px;border-radius:999px;border:0;" +
      "background:#7c3aed;color:#fff;font-size:15px;font-weight:600";
    btn.onclick = function () { gate = null; gateError = null; finish(); };
    overlay.appendChild(btn);
    render();
  }
  function showGateRetry() {
    if (!overlay || overlay.querySelector("#fleet-retry-gate")) return;
    var btn = document.createElement("button");
    btn.id = "fleet-retry-gate";
    btn.textContent = "Retry Android";
    btn.style.cssText = "padding:10px 18px;border-radius:999px;border:0;" +
      "background:#7c3aed;color:#fff;font-size:15px;font-weight:600";
    btn.onclick = function () {
      try { window.parent.postMessage(
        { fleet: "android-stopped" }, "*"); } catch (e) {}
      // Top-level fallback: reload re-runs launch/resume checks.
      setTimeout(function () { location.reload(); }, 600);
    };
    overlay.appendChild(btn);
  }
  function maybeFinish() {
    // PIN page / host desktop must never be revealed: curtain lifts
    // only on auth + explicit ready + a real frame + a known phone
    // rect (VD full-frame counts) so confinement/crop are armed.
    if (fleetSystem === "android" &&
        (gateStage !== "ready" || !phoneRect)) return;
    if (gateChecked && !gate && !gateError && authOk &&
        (frameLive() || mwSustainedFrame())) {
      streamReady = true; finish();
    }
  }
  function bump() {
    if (done) return;
    var byCount = Math.round((seen / EXPECTED_RESOURCES) * 100);
    var byBytes = Math.round((bytes / EXPECTED_BYTES) * 100);
    pct = Math.max(pct, Math.min(95, Math.max(byCount, byBytes)));
    render();
  }
  var finishing = false;
  function finish() {
    if (done || finishing || !overlay) return;
    finishing = true;
    var last = Date.now();
    var sweepTimer = setInterval(function () {
      var now = Date.now();
      displayPct = paceStep(displayPct, 100, now - last);
      last = now;
      label.textContent = "Connecting video\u2026 " + displayPct + "%";
      bar.style.width = displayPct + "%";
      if (displayPct >= 100) {
        clearInterval(sweepTimer);
        done = true;
        storeDel("fleet-pct-floor");
        pctFloorSaved = -1;
        label.textContent = "Connecting video\u2026 100%";
        overlay.style.opacity = "0";
        try { window.parent.postMessage(
          { fleet: "frame-live", ver: OVERLAY_VERSION }, "*"); } catch (e) {}
        setTimeout(function () { overlay.remove(); }, 350);
        showFleetControls();
      }
    }, 50);
  }
  // X / Awake controls (Andrew Dec 17, 2026: lost when stream page
  // opens fullscreen). Small persistent pill top-left, safe-area
  // aware: X closes stream tab back to hub, Awake holds WakeLock.
  var fleetControlsShown = false, wakeLock = null;
  function showFleetControls() {
    if (fleetControlsShown || fleetSystem !== "android" ||
        !document.body) return;
    fleetControlsShown = true;
    var wrap = document.createElement("div");
    wrap.id = "fleet-controls";
    // Right-aligned but clear of Aero's Awake sun + nav rail
    // (Andrew Jan 1, 2027 evening video: the sun sat on the X in
    // portrait; in landscape the controls must sit left of the
    // right-hand navigation). Portrait: controls end left of the
    // sun (right:12 + 44 wide). Landscape: below the sun, left of
    // the 48px+safe-area rail.
    wrap.style.cssText = "position:fixed;z-index:99998;display:flex;gap:8px;" +
      "top:calc(env(safe-area-inset-top,0px) + 10px);" +
      "right:calc(env(safe-area-inset-right,0px) + 64px)";
    try {
      var ctlStyle = document.createElement("style");
      ctlStyle.textContent =
        "@media (orientation:landscape) and (max-height:500px){" +
        "#fleet-controls{top:calc(env(safe-area-inset-top,0px) + 54px)!important;" +
        "right:calc(env(safe-area-inset-right,0px) + 56px)!important}}";
      (document.head || document.documentElement).appendChild(ctlStyle);
    } catch (e) {}
    function mkBtn(text, label) {
      var b = document.createElement("button");
      b.textContent = text; b.setAttribute("aria-label", label);
      b.style.cssText = "min-width:44px;height:44px;padding:0 14px;" +
        "border-radius:999px;border:1px solid rgba(255,255,255,.35);" +
        "background:rgba(10,10,20,.55);color:#fff;font-size:15px;" +
        "font-weight:600;backdrop-filter:blur(6px)";
      return b;
    }
    var xBtn = mkBtn("\u2715", "Close stream");
    xBtn.onclick = function () {
      try { window.close(); } catch (e) {}
      setTimeout(function () { history.back(); }, 150);
    };
    var awakeBtn = mkBtn("Awake", "Keep screen awake");
    awakeBtn.onclick = function () {
      if (wakeLock) {
        wakeLock.release().catch(function () {});
        wakeLock = null; awakeBtn.textContent = "Awake";
        awakeBtn.style.background = "rgba(10,10,20,.55)";
      } else if (navigator.wakeLock) {
        navigator.wakeLock.request("screen").then(function (wl) {
          wakeLock = wl; awakeBtn.textContent = "Awake \u2713";
          awakeBtn.style.background = "rgba(5,150,105,.75)";
          wl.addEventListener("release", function () {
            if (wakeLock === wl) { wakeLock = null;
              awakeBtn.textContent = "Awake";
              awakeBtn.style.background = "rgba(10,10,20,.55)"; }
          });
        }).catch(function () { awakeBtn.textContent = "Awake n/a"; });
      } else awakeBtn.textContent = "Awake n/a";
    };
    // In-stream gyro (Andrew Dec 17): one-shot Gyro button left of
    // Awake, shown every stream open until motion permission is
    // granted; tap requests permission, grant starts the bridge
    // (devicemotion -> agent /gyro -> emulator accelerometer, so
    // rotating the phone rotates Android) and the button vanishes.
    // Permission state re-checked each open via localStorage flag;
    // if granted before, bridge starts silently with no button.
    var gyroBtn = mkBtn("Gyro", "Enable gyro / auto-rotation");
    var gyroWs = null, gyroLast = 0;
    function startGyro() {
      if (gyroWs) return;
      try {
        gyroWs = new WebSocket(
          "wss://freehpgamer.taile72a68.ts.net:8491/gyro");
      } catch (e) { return; }
      gyroWs.onclose = function () { gyroWs = null; };
      window.addEventListener("devicemotion", function (e) {
        var now = performance.now();
        if (now - gyroLast < 16) return;
        gyroLast = now;
        var a = e.accelerationIncludingGravity || {};
        var r = e.rotationRate || {};
        if (gyroWs && gyroWs.readyState === 1) gyroWs.send(JSON.stringify({
          ax: a.x || 0, ay: a.y || 0, az: a.z || 0,
          gx: r.beta || 0, gy: r.gamma || 0, gz: r.alpha || 0,
          angle: (screen.orientation && screen.orientation.angle) || 0 }));
      });
    }
    var gyroGranted = false;
    try { gyroGranted =
      localStorage.getItem("fleet-gyro-granted") === "1"; } catch (e) {}
    if (gyroGranted) {
      startGyro();
    } else {
      gyroBtn.onclick = function () {
        var req = (typeof DeviceOrientationEvent !== "undefined" &&
                   DeviceOrientationEvent.requestPermission) ||
                  (typeof DeviceMotionEvent !== "undefined" &&
                   DeviceMotionEvent.requestPermission);
        if (!req) {
          try { localStorage.setItem("fleet-gyro-granted", "1"); }
          catch (e) {}
          startGyro(); gyroBtn.remove(); return;
        }
        req.call(window.DeviceOrientationEvent ||
                 window.DeviceMotionEvent).then(function (res) {
          if (res === "granted") {
            try { localStorage.setItem("fleet-gyro-granted", "1"); }
            catch (e) {}
            startGyro(); gyroBtn.remove();
          } else gyroBtn.textContent = "Gyro denied";
        }).catch(function () { gyroBtn.textContent = "Gyro n/a"; });
      };
      wrap.appendChild(gyroBtn);
    }
    // Embedded in Aero the shell sun already holds WakeLock; a
    // second Awake pill only collides with it. Top-level keeps it.
    var embeddedCtl = false;
    try { embeddedCtl = window.self !== window.top; } catch (e) {
      embeddedCtl = true;
    }
    if (!embeddedCtl) wrap.appendChild(awakeBtn);
    wrap.appendChild(xBtn);
    document.body.appendChild(wrap);
  }
  // Pairing refusal surfacing (Dec 17, 2026): Andrew's Android launch
  // sat at the truthful 95% cap while MoonlightWeb had already refused
  // this browser's pairing key behind the overlay -- the red banner /
  // PIN screen only appeared after a reload. If MoonlightWeb is asking
  // for a PIN or refusing this browser, the curtain lifts immediately
  // so that message is what Andrew sees, not a silent percent.
  function refusalText(text) {
    // Strong refusal only (Dec 29, 2026): the hosts page itself
    // carries "NOT PAIRED" (Sunshine fallback card) and pairing
    // words while authenticated, so the old broad regex made
    // checkRefusal reset authOk and re-mint PINs every 20 s in a
    // mint-cooldown loop even though auth/status said
    // authenticated and the cookie had stuck.
    return /refused this browser|belongs to another browser|PIN required|enter (the )?PIN/i
      .test(text || "");
  }
  function pinPageVisible() {
    var main = document.getElementById("main-content");
    if (!main) return false;
    if (refusalText(main.textContent)) return true;
    var inputs = main.querySelectorAll("input");
    for (var i = 0; i < inputs.length; i++) {
      var ph = (inputs[i].placeholder || "") + " " +
               (inputs[i].name || "") + " " + (inputs[i].id || "");
      if ((/pin/i.test(ph) || inputs[i].type === "password") &&
          inputs[i].getClientRects().length) return true;
    }
    return false;
  }
  // Auto-pair (Dec 17, 2026): Andrew wants no PIN anywhere. MoonlightWeb
  // pairs each browser once (MW-BIND), so do that pairing behind this
  // curtain: the tailnet-only PC agent mints a PIN server-side, we
  // validate it immediately with this browser's own pairing key, then
  // reload signed in. Andrew never sees or types a PIN. One attempt per
  // two minutes per tab; if it fails, the curtain lifts and MoonlightWeb's
  // own PIN screen is the honest fallback.
  var autopairStarted = false, autopairAttempts = 0;
  // Backoff is sticky: the 150 ms watcher (checkAuth/checkRefusal)
  // must not restart autopair during the retry wait or after
  // exhaustion -- that bypass minted ~7x/sec, tripped the agent's
  // 429, and flickered the curtain label (Dec 17, 2026 Mac MK8).
  // Dec 22, 2026: backoff also PERSISTS in localStorage, because the
  // reload loop reset page memory every cycle and minted 12 PINs in
  // 22 s. Attempts/nextAt/lastMint survive reloads; a minimum mint
  // interval is recorded BEFORE minting so a mid-mint reload cannot
  // re-mint. retry_after is honored across loads via nextAt.
  var autopairNextAt = 0, autopairExhausted = false, autopairWhy = null;
  var MINT_MIN_INTERVAL_MS = 20000;
  (function restoreAutopair() {
    var st = storeGet("fleet-autopair-state");
    if (st && Date.now() - (st.at || 0) < PRESET_WINDOW_MS) {
      autopairAttempts = st.attempts || 0;
      autopairNextAt = st.nextAt || 0;
      autopairExhausted = !!st.exhausted;
    }
  })();
  function persistAutopair(lastMintAt) {
    var prev = storeGet("fleet-autopair-state") || {};
    storeSet("fleet-autopair-state", {
      attempts: autopairAttempts, nextAt: autopairNextAt,
      exhausted: autopairExhausted,
      lastMintAt: lastMintAt || prev.lastMintAt || 0,
      at: Date.now() });
  }
  function autopair() {
    if (autopairStarted || authOk) return;
    // Never mint on a guess (Dec 29, 2026): only a completed
    // auth/status check that came back unauthenticated may start
    // pairing. checkAuth calls autopair itself in that case; the
    // refusal watcher racing ahead of the first status answer
    // minted PINs for an already-authenticated browser.
    if (!authChecked) return;
    if (presetReloadPending) return;  // never mint mid-preset-reload
    if (autopairExhausted) {
      if (!gateError) {
        gateError = "Pairing didn\u2019t stick \u2014 tap Retry.";
        showRetryPairing(); render();
      }
      return;
    }
    if (Date.now() < autopairNextAt) return;
    var prevMint = (storeGet("fleet-autopair-state") || {}).lastMintAt || 0;
    if (prevMint && Date.now() - prevMint < MINT_MIN_INTERVAL_MS) {
      autopairNextAt = prevMint + MINT_MIN_INTERVAL_MS;
      persistAutopair();
      autopairRetryWhy = "mint cooldown";
      autopairRetryUntil = autopairNextAt;
      gateError = "Pairing this device (mint cooldown) — retrying in " +
        Math.ceil((autopairNextAt - Date.now()) / 1000) + "s…";
      pairingPhase = true; render();
      setTimeout(autopair, autopairNextAt - Date.now());
      return;
    }
    autopairStarted = true;
    autopairRetryWhy = null; autopairRetryUntil = 0;
    if (gateError && /retrying in/.test(gateError)) gateError = null;
    persistAutopair(Date.now());  // claim the mint slot pre-fetch
    pairingPhase = true; render();
    var identity = null, cryptoMod = null, stage = "identity";
    import("/js/util/pairingCrypto.js")
      .then(function (m) { cryptoMod = m; return m.loadOrCreateIdentity(); })
      .catch(function () { return null; })
      .then(function (id) {
        identity = id;
        stage = "mint";
        // Same-origin via the Caddy proxy (/fleet/autopair -> agent
        // :8491): the cross-port fetch to :8491 failed on Andrew's
        // Mac Safari (Dec 17, 2026) even though the agent minted
        // fine server-side -- Safari private-network/CORS handling
        // of the second tailnet port is not reliable. Same origin
        // removes that whole class.
        return fetch("/fleet/autopair",
                     { method: "POST", cache: "no-store" });
      })
      .then(function (r) {
        return r.json().catch(function () { return {}; })
          .then(function (d) { d._status = r.status; return d; });
      })
      .then(function (d) {
        if (!d || !d.ok || !d.pin) {
          var e = new Error("mint " + (d._status || "?") +
            (d.error ? " " + d.error : ""));
          e.retryAfter = d.retry_after || 0;
          throw e;
        }
        stage = "validate";
        var ua = navigator.userAgent || "";
        var name = /iPhone/.test(ua) ? "iPhone" :
                   /iPad/.test(ua) ? "iPad" :
                   /Macintosh/.test(ua) ? "Mac" :
                   /Android/.test(ua) ? "Android" : "Browser";
        return fetch("/api/auth/validate", {
          method: "POST", cache: "no-store",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            pin: d.pin, machine_name: name + " (auto-paired)",
            remember: true,
            public_key: identity ? identity.publicKeyBase64 : undefined
          })
        });
      })
      .then(function (r) {
        if (!r.ok) throw new Error("autopair validate " + r.status);
        return r.json().catch(function () { return {}; });
      })
      .then(function (resp) {
        if (resp && resp.host_public_key && cryptoMod) {
          return cryptoMod.rememberHostIdentity(
            resp.host_public_key, resp.host_id).catch(function () {});
        }
      })
      .then(function () {
        stage = "auth-check";
        return fetch("/api/auth/status", { cache: "no-store" })
          .then(function (r) { return r.json(); });
      })
      .then(function (st) {
        if (!st || (!st.authenticated && !st.is_localhost))
          throw new Error("autopair not authenticated after validate");
        authOk = true; authChecked = true;
        // Dec 24, 2026: do NOT delete lastMintAt here. If this
        // reload lands unauthenticated (cookie did not stick), a
        // wiped state re-mints ~2 s after the successful mint and
        // trips the agent's one-per-10s floor (429). Reset the
        // attempt/backoff fields but preserve the mint timestamp
        // so the 20 s client interval still guards the reload.
        autopairAttempts = 0; autopairNextAt = 0;
        autopairExhausted = false;
        autopairRetryWhy = null; autopairRetryUntil = 0;
        persistAutopair();
        storeDel("fleet-preset-state");
        reloadWithFleet(fleetSystem || "android");
      })
      .catch(function (err) {
        // Never lift the curtain onto the PIN page (Andrew: no PIN
        // anywhere). Retry behind the curtain with backoff that
        // outlasts the agent's 60 s mint rate-limit window (four
        // quick attempts all landed inside one window on Andrew's
        // Mac, Dec 17, 2026); honor retry_after when mint says so.
        // The failing stage is named so a screenshot is diagnosable.
        autopairStarted = false;
        autopairAttempts += 1;
        var why = stage + ": " + ((err && err.message) || err);
        autopairWhy = why; diagBeacon("autopair-fail");
        if (autopairAttempts < 8) {
          var wait = Math.min(45000,
            1000 * Math.pow(2, autopairAttempts));
          if (err && err.retryAfter)
            wait = Math.max(wait, (err.retryAfter + 1) * 1000);
          // The next attempt must also clear the client's own
          // 20 s mint interval; otherwise autopair() silently
          // re-arms for the remainder under a stale countdown
          // (Dec 24, 2026: "retrying in 10s…" that really waited
          // ~20 s). Wait the max of all three clocks.
          var lastMint = (storeGet("fleet-autopair-state") || {})
            .lastMintAt || 0;
          if (lastMint)
            wait = Math.max(wait,
              lastMint + MINT_MIN_INTERVAL_MS - Date.now());
          autopairNextAt = Date.now() + wait;
          persistAutopair();
          autopairRetryWhy = why;
          autopairRetryUntil = autopairNextAt;
          gateError = "Pairing this device (" + why +
            ") — retrying in " + Math.ceil(wait / 1000) + "s…";
          render();
          setTimeout(autopair, wait);
        } else {
          autopairExhausted = true;
          autopairRetryWhy = null; autopairRetryUntil = 0;
          persistAutopair();
          gateError = "Pairing didn\u2019t stick (" +
            why + ") — check FREEHPGAMER is awake, then retry.";
          showRetryPairing();
          render();
        }
      });
  }
  function showRetryPairing() {
    if (!overlay || overlay.querySelector("#fleet-retry-pair")) return;
    var btn = document.createElement("button");
    btn.id = "fleet-retry-pair";
    btn.textContent = "Retry pairing";
    btn.style.cssText = "padding:10px 18px;border-radius:999px;border:0;" +
      "background:#7c3aed;color:#fff;font-size:15px;font-weight:600";
    btn.onclick = function () {
      autopairAttempts = 0; autopairExhausted = false;
      autopairNextAt = 0; gateError = null; btn.remove();
      autopairRetryWhy = null; autopairRetryUntil = 0;
      persistAutopair();  // preserve lastMintAt (Dec 24, 2026)
      storeDel("fleet-preset-state");
      reloadWithFleet(fleetSystem || "android");
    };
    overlay.appendChild(btn);
  }
  function checkAuth() {
    if (authOk || Date.now() - authCheckedAt < 1000) return;
    authCheckedAt = Date.now();
    fetch("/api/auth/status", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (st) {
        authChecked = true;
        if (st && (st.authenticated || st.is_localhost)) {
          authOk = true; pairingPhase = false; maybeFinish();
        } else if (st && !st.admin_locked) {
          autopair();
        }
      })
      .catch(function () { /* refusal check below is the backstop */ });
  }
  function checkRefusal() {
    if (done) return false;
    if (!authChecked) return false;  // status answer decides first
    if (pinPageVisible()) {
      // Strong refusal (MW-BIND session belongs to another
      // browser) can appear while status says authenticated;
      // that one re-pairs. Weak/hosts-page text no longer
      // matches refusalText, so authenticated stays authenticated.
      authOk = false;
      autopair();  // pair behind the curtain; never reveal PIN page
      return true;
    }
    return false;
  }
  var lastVideoTime = -1, videoAdvances = 0;
  // Pure (unit-tested): MoonlightWeb marks startup step 3 done on its
  // first decoded frame. On iOS the stream presents on a WebGL canvas
  // whose pixels read back blank to a 2D probe (no
  // preserveDrawingBuffer), so pixel variance alone never fires there
  // even while frames flow (Dec 31, 2026). For Android at explicit
  // gate-ready (emulator booted + centered on the virtual display,
  // not a sleeping physical screen) MW's own first-frame marker is
  // the truthful proof; other systems keep pixel-only proof.
  function mwFrameDecision(system, stage, step3Done, streaming) {
    return system === "android" && stage === "ready" &&
      !!step3Done && !!streaming;
  }
  function mwFirstFrame() {
    try {
      return mwFrameDecision(fleetSystem, gateStage,
        !!document.querySelector(
          '.startup-step[data-step="3"].done'),
        document.body &&
          document.body.classList.contains("streaming-active"));
    } catch (e) { return false; }
  }
  function frameLive() {
    // Dec 17 5:05 PM: every system revealed blank white. Sunshine was
    // capturing a powered-off display (300s VIDEOIDLE, ~20h idle) and
    // the old ready() lifted the curtain on canvas+STOP chrome alone.
    // Reveal only on a real, non-uniform, advancing frame.
    // v1.0.34: advancing video alone is NOT proof — Sunshine happily
    // streams advancing uniform-white frames from a sleeping display
    // (Andrew 5:16 PM retest). Pixel variance is mandatory; probe
    // whichever surface carries the frame (video or canvas).
    var v = document.querySelector("video");
    if (v && v.videoWidth > 0 && v.readyState >= 2 &&
        v.currentTime > lastVideoTime + 0.05) {
      lastVideoTime = v.currentTime; videoAdvances += 1;
    }
    var c = (v && v.videoWidth > 16) ? v :
      document.querySelector("canvas.stream-canvas,canvas");
    var cw = c ? (c.videoWidth || c.width) : 0;
    var ch = c ? (c.videoHeight || c.height) : 0;
    if (c && cw > 16 && ch > 16) {
      try {
        var probe = document.createElement("canvas");
        probe.width = 16; probe.height = 16;
        var ctx = probe.getContext("2d", { willReadFrequently: true });
        ctx.drawImage(c, 0, 0, 16, 16);
        var px = ctx.getImageData(0, 0, 16, 16).data;
        var min = 255, max = 0;
        for (var i = 0; i < px.length; i += 4) {
          var lum = (px[i] + px[i + 1] + px[i + 2]) / 3;
          if (lum < min) min = lum;
          if (lum > max) max = lum;
        }
        // Uniform white/black = display off or no frame yet.
        if (max - min > 24) return true;
      } catch (e) { /* tainted canvas: fall through to MW marker */ }
    }
    return false;
  }
  // MW first-frame marker without pixel proof (Jan 1, 2027 evening
  // black Gyro screen): step-3 done revealed a uniformly black
  // canvas. Marker alone now only counts after it has held for
  // 6 s (iOS WebGL readback is blank even when frames flow, so a
  // sustained marker at gate-ready is still the fallback proof);
  // before that the curtain + no-frame repair stay in charge.
  var mwMarkerSince = 0;
  function mwSustainedFrame() {
    if (!mwFirstFrame()) { mwMarkerSince = 0; return false; }
    if (!mwMarkerSince) mwMarkerSince = Date.now();
    return Date.now() - mwMarkerSince >= 6000;
  }
  function ready() {
    if (pinPageVisible()) return false;
    return frameLive();
  }
  // One live proof everywhere (Jan 1, 2027 19:56:58 diag:
  // reconnect-white-or-stalled 8s after reveal). Reveal accepted
  // MoonlightWeb's sustained first-frame marker because iOS
  // WebGL canvas pixels read back blank, but the post-reveal
  // watchdog/diag/no-frame repair demanded pixel proof alone —
  // so a revealed stream was declared stalled ~10s later, every
  // time, and reloaded back to 1%. Marker-at-ready is live.
  function liveProof() {
    return frameLive() || mwFirstFrame();
  }
  function build() {
    if (overlay || !document.body) return;
    if (document.getElementById("fleet-loading")) return;
    overlay = document.createElement("div");
    overlay.id = "fleet-loading";
    overlay.setAttribute("role", "status");
    overlay.setAttribute("aria-live", "polite");
    overlay.style.cssText =
      "position:fixed;inset:0;z-index:99999;display:flex;flex-direction:column;" +
      "align-items:center;justify-content:center;gap:14px;background:#05080b;" +
      "color:#e8f6ff;font-family:-apple-system,system-ui,sans-serif;" +
      "transition:opacity .3s ease;padding:24px;text-align:center";
    label = document.createElement("div");
    label.style.cssText = "font-size:18px;font-weight:600;letter-spacing:.02em;" +
      "max-width:min(560px,90vw);line-height:1.45;overflow-wrap:break-word";
    var track = document.createElement("div");
    track.style.cssText =
      "width:min(320px,80vw);height:10px;border-radius:999px;" +
      "background:rgba(255,255,255,.14);overflow:hidden";
    bar = document.createElement("div");
    bar.style.cssText =
      "height:100%;width:0%;border-radius:999px;" +
      "background:linear-gradient(90deg,#7c3aed,#ec4899);transition:width .2s ease";
    track.appendChild(bar);
    overlay.appendChild(label);
    overlay.appendChild(track);
    document.body.appendChild(overlay);
    render();
    if (gateError) showRetryPairing();
    pollGate();
    if (ready()) { streamReady = true; maybeFinish(); }
  }


  // --- input confinement math (pure; unit-tested) ---
  function mediaRectOf(el) {
    if (!el) return null;
    var r = el.getBoundingClientRect();
    var iw = el.videoWidth || el.width || 0;
    var ih = el.videoHeight || el.height || 0;
    if (!iw || !ih || !r.width || !r.height) return r;
    var scale = Math.min(r.width / iw, r.height / ih);
    var w = iw * scale, h = ih * scale;
    return { left: r.left + (r.width - w) / 2,
             top: r.top + (r.height - h) / 2, width: w, height: h };
  }
  function pointInPhone(clientX, clientY, media, rect) {
    if (!media || !rect || !media.width || !media.height) return true;
    var fx = (clientX - media.left) / media.width;
    var fy = (clientY - media.top) / media.height;
    return fx >= rect.x && fx <= rect.x + rect.w &&
           fy >= rect.y && fy <= rect.y + rect.h;
  }
  // Phone-only crop (fallback when VD is unavailable and Sunshine
  // captures physical Display 1): scale/translate the whole canvas
  // area so only the emulator rect is visible, centered, whole
  // phone contained. Transforming the canvas AREA (not just video)
  // keeps MoonlightWeb's own pointer mapping proportional: its
  // getBoundingClientRect sees the transformed area, so a tap on
  // the visible phone maps to that same fraction of the capture.
  function phoneCropTransform(viewport, media, rect) {
    if (!viewport || !media || !rect || !media.width || !media.height ||
        !rect.w || !rect.h) return null;
    var phoneW = media.width * rect.w, phoneH = media.height * rect.h;
    var scale = Math.min(viewport.width / phoneW,
                         viewport.height / phoneH);
    if (!isFinite(scale) || scale <= 0) return null;
    var cx = media.left + media.width * (rect.x + rect.w / 2);
    var cy = media.top + media.height * (rect.y + rect.h / 2);
    return { scale: scale,
             tx: viewport.width / 2 - cx * scale,
             ty: viewport.height / 2 - cy * scale };
  }
  var cropSignature = "", lastCropCheckAt = 0, cropExpected = "",
      cropClipExpected = "";
  function phoneClipPath(rect) {
    if (!rect) return "";
    function pct(n) { return (Math.max(0, Math.min(1, n)) * 100).toFixed(3) + "%"; }
    return "inset(" + pct(rect.y) + " " + pct(1 - rect.x - rect.w) +
      " " + pct(1 - rect.y - rect.h) + " " + pct(rect.x) + ")";
  }
  // Pixel-aligned clip (Jan 1, 2027 evening): rect fractions are of
  // the captured FRAME, but clip-path % are of the canvas AREA box.
  // When object-fit:contain letterboxes the frame inside the area,
  // % clip misaligns and a Windows wallpaper/taskbar sliver survives
  // beside Android. Compute insets in px from the actual media rect
  // relative to the area box.
  function phoneClipPx(areaRect, media, rect) {
    if (!areaRect || !media || !rect) return phoneClipPath(rect);
    var left = (media.left - areaRect.left) + rect.x * media.width;
    var top = (media.top - areaRect.top) + rect.y * media.height;
    var right = areaRect.width - (left + rect.w * media.width);
    var bottom = areaRect.height - (top + rect.h * media.height);
    function px(n) { return Math.max(0, n).toFixed(1) + "px"; }
    return "inset(" + px(top) + " " + px(right) + " " +
      px(bottom) + " " + px(left) + ")";
  }
  function applyPhoneCrop() {
    // After reveal the rect changes rarely (arrange guard writes
    // on shrink); checking at 150ms forever stole main-thread
    // time from decode/input. 1s is plenty post-reveal.
    if (done && Date.now() - lastCropCheckAt < 1000) return;
    lastCropCheckAt = Date.now();
    if (fleetSystem !== "android" || !phoneRect || !document.querySelector)
      return;
    var area = document.querySelector(".stream-canvas-area");
    var el = document.querySelector("video") ||
             document.querySelector("canvas.stream-canvas,canvas");
    if (!area || !el) return;
    var sig = [window.innerWidth, window.innerHeight,
               phoneRect.x, phoneRect.y, phoneRect.w, phoneRect.h,
               el.videoWidth || el.width || 0,
               el.videoHeight || el.height || 0].join("|");
    // MoonlightWeb can reset the area style on resize/reconnect
    // (Jan 1, 2027 video: rect was right, phone stayed left with
    // the host desktop beside it). A matching signature is only
    // settled while our transform + clip are still actually there.
    if (sig === cropSignature && area.style.transform === cropExpected &&
        area.style.clipPath === cropClipExpected) return;
    // Measure untransformed, then apply (feedback loop otherwise).
    area.style.transform = "";
    area.style.clipPath = "";
    area.style.transformOrigin = "0 0";
    if (document.body) document.body.style.background = "#000";
    var media = mediaRectOf(el);
    var t = phoneCropTransform(
      { width: window.innerWidth, height: window.innerHeight },
      media, phoneRect);
    // Clip to the phone rect ALWAYS (Jan 1, 2027): contain-scale
    // alone leaves the host desktop visible beside a full-height
    // portrait phone in a landscape window. The clip masks every
    // non-Android pixel; black bars replace the desktop.
    cropClipExpected = phoneClipPx(area.getBoundingClientRect(),
                                   media, phoneRect);
    area.style.clipPath = cropClipExpected;
    if (!t || (Math.abs(t.scale - 1) < 0.02 &&
               Math.abs(t.tx) < 2 && Math.abs(t.ty) < 2)) {
      cropExpected = "";
      cropSignature = sig;
      return;
    }
    cropExpected = "translate(" + t.tx + "px," + t.ty +
      "px) scale(" + t.scale + ")";
    area.style.transform = cropExpected;
    cropSignature = sig;
  }
  function isDesktopShortcut(e) {
    if (e.metaKey || e.key === "Meta" || e.key === "OS") return true;
    if (e.altKey && (e.key === "Tab" || e.key === "F4")) return true;
    if (e.ctrlKey && e.key === "Escape") return true;
    return false;
  }
  if (typeof module !== "undefined" && module.exports) {
    module.exports = { pointInPhone: pointInPhone,
                       isDesktopShortcut: isDesktopShortcut,
                       mediaRectOf: mediaRectOf,
                       refusalText: refusalText,
                       fleetSettingsFor: fleetSettingsFor,
                       phaseTarget: phaseTarget, paceStep: paceStep,
                       presetDecision: presetDecision,
                       dynamicSize: dynamicSize,
                       repairDecision: repairDecision,
                       reloadHash: reloadHash,
                       mwFrameDecision: mwFrameDecision,
                       phoneCropTransform: phoneCropTransform,
                       phoneClipPath: phoneClipPath,
                       phoneClipPx: phoneClipPx,
                       resizeDecision: resizeDecision,
                       reconnectDecision: reconnectDecision,
                       pctFloorRestore: pctFloorRestore };
  }
  // Reattach after screen-off/background (Andrew Dec 29, 2026
  // 9:47 PM: screen off/on -> loading %, out/back -> blank white).
  // iOS suspends the stream socket while hidden; MoonlightWeb can
  // come back showing a uniform white frame with the curtain
  // already lifted, and nothing watched for it. Decision is pure
  // for tests: auto-reload at most 3x per 10 min, then honest
  // manual Retry (host asleep/hung must not reload-loop).
  var RECONNECT_CAP = 3, RECONNECT_WINDOW_MS = 10 * 60 * 1000;
  function pctFloorRestore(state, now) {
    if (!state || now - (state.at || 0) > PCT_FLOOR_MS) return 0;
    return Math.min(98, Math.max(0, state.pct || 0));
  }
  function reconnectDecision(state, now) {
    if (!state || now - (state.at || 0) > RECONNECT_WINDOW_MS)
      return { action: "reload", count: 1 };
    if ((state.count || 0) >= RECONNECT_CAP)
      return { action: "manual", count: state.count };
    return { action: "reload", count: (state.count || 0) + 1 };
  }
  function streamEl() {
    return document.querySelector("video") ||
           document.querySelector("canvas");
  }
  var mediaCacheAt = 0, mediaCacheRect = null;
  function confinePointer(e) {
    if (!confineSystem || confineSystem !== "android") return;
    // Fast path (Jan 1, 2027 swipe lag): full-frame VD rect means
    // every point is inside by definition. The old handler ran
    // querySelector + getBoundingClientRect (forced reflow) on
    // EVERY pointermove/mousemove/touchmove, competing with video
    // decode on the main thread between finger and emulator.
    if (phoneRect && phoneRect.x <= 0.001 && phoneRect.y <= 0.001 &&
        phoneRect.w >= 0.999 && phoneRect.h >= 0.999) return;
    if (e.target && e.target.closest &&
        e.target.closest("button,header,a,input,select,#fleet-loading,#fleet-reconnect,#fleet-controls"))
      return;  // overlay/MoonlightWeb controls stay usable
    if (!phoneRect || stoppedShown) {
      e.preventDefault(); e.stopPropagation(); return;
    }
    var nowMs = Date.now();
    if (!mediaCacheRect || nowMs - mediaCacheAt > 250) {
      mediaCacheRect = mediaRectOf(streamEl());
      mediaCacheAt = nowMs;
    }
    var media = mediaCacheRect;
    var x = e.clientX, y = e.clientY;
    if (e.touches && e.touches[0]) { x = e.touches[0].clientX; y = e.touches[0].clientY; }
    if (typeof x !== "number") return;
    if (!pointInPhone(x, y, media, phoneRect)) {
      e.preventDefault();
      e.stopPropagation();
    }
  }
  function confineKey(e) {
    if (!confineSystem) return;
    if (isDesktopShortcut(e)) {
      e.preventDefault();
      e.stopPropagation();
    }
  }
  ["pointerdown","pointerup","pointermove","mousedown","mouseup",
   "mousemove","click","dblclick","contextmenu","wheel",
   "touchstart","touchmove","touchend"].forEach(function (t) {
    document.addEventListener(t, confinePointer, true);
  });
  document.addEventListener("keydown", confineKey, true);
  document.addEventListener("keyup", confineKey, true);


  // Picker cleanup (Dec 16, 2026): the Virtual Display tile is dead
  // (virtual display disabled; Andrew's tap did nothing) and the two
  // NOT PAIRED FREEHPGAMER cards are Sunshine-discovery duplicates of
  // this same PC — the READY native host is the one that streams.
  // Hide both so the picker, when seen at all, shows only real choices.
  function tidyPicker() {
    document.querySelectorAll(".host-card").forEach(function (card) {
      if (/NOT PAIRED/.test(card.textContent || "")) card.style.display = "none";
    });
    document.querySelectorAll(".app-card").forEach(function (card) {
      if (/MoonlightWeb Virtual Display/.test(card.textContent || ""))
        card.style.display = "none";
    });
  }
  try {
    new MutationObserver(tidyPicker).observe(document.documentElement,
      { childList: true, subtree: true });
  } catch (e) { /* picker stays as-is */ }

  try {
    var po = new PerformanceObserver(function (list) {
      list.getEntries().forEach(function (e) {
        if (/\/(js|css|locales|assets)\//.test(e.name)) {
          seen += 1;
          bytes += e.transferSize || e.encodedBodySize || 0;
        }
      });
      bump();
    });
    po.observe({ type: "resource", buffered: true });
  } catch (e) { /* older browser: timer fallback below still moves */ }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", build);
  } else {
    build();
  }
  checkAuth();
  // Diagnostic beacon (Dec 17, 2026 white page): server logs showed
  // the shell loading on Andrew's iPhone but no auth fetch and no
  // stream session, so the stall point was invisible. Beacon overlay
  // state to the agent (same-origin via Caddy) on load and every
  // 10 s until done; state only, never credentials.
  function diagBeacon(ev) {
    try {
      var v = document.querySelector("video");
      fetch("/fleet/diag", { method: "POST", cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ev: ev, ver: OVERLAY_VERSION, system: fleetSystem,
          authOk: authOk, done: done, streamReady: streamReady,
          mwBooted: !!window.mwBooted,
          videoW: v ? v.videoWidth : 0, videoH: v ? v.videoHeight : 0,
          readyState: v ? v.readyState : -1,
          pinVisible: pinPageVisible(), gateStage: gateStage,
          gateFailures: gateFailures, display: fleetDisplay,
          rect: phoneRect,
          autopairWhy: autopairWhy, attempts: autopairAttempts,
          pct: displayPct,
          canvasW: (document.querySelector("canvas.stream-canvas") ||
                    {}).width || 0,
          canvasH: (document.querySelector("canvas.stream-canvas") ||
                    {}).height || 0,
          mwStep3: !!document.querySelector(
            '.startup-step[data-step="3"].done'),
          noFrameMs: (typeof authReadySince !== "undefined" &&
                      authReadySince) ? Date.now() - authReadySince : 0,
          repairAttempts: (storeGet("fleet-repair-state") || {})
            .count || 0,
          ua: (navigator.userAgent || "").slice(0, 80) }) })
        .catch(function () {});
    } catch (e) {}
  }
  diagBeacon("load");
  var diagTimer = setInterval(function () {
    // Heartbeat after reveal too (Dec 30, 2026 idle-stop killed the
    // emulator mid-use at 2:44 PM): diag used to stop at done, and
    // the agent's stream-port guess (8080) never matched the real
    // Caddy/MoonlightWeb session, so an actively watched stream
    // looked idle for 5 minutes. A live frame every 20 s is proof.
    if (done && !liveProof()) return;
    diagBeacon(done ? "heartbeat" : "tick");
  }, 10000);
  var watcher = setInterval(function () {
    if (done) {
      // Revealed: only stopped-detection (2s poll), crop follow
      // (1s throttle inside) and controls. No build/auth/render
      // churn competing with swipe input + decode (Jan 1, 2027).
      if (Date.now() - gateCheckedAt > 2000) pollGate();
      if (gateStage === "ready") applyPhoneCrop();
      showFleetControls();
      return;
    }
    build();
    checkAuth();
    if (checkRefusal()) return;
    if (ready()) streamReady = true;
    if (Date.now() - gateCheckedAt > 1000) pollGate();
    if (gateStage === "ready") applyPhoneCrop();
    maybeFinish();
    render();
  }, 150);
  // Honest timeout: never sit at a fake percent forever.
  setTimeout(function () {
    if (!done && label && !gate) {
      label.textContent = "Still loading (" + displayPct + "%) — if this sticks, reload or check FREEHPGAMER.";
    }
  }, 30000);
  // Gate timeout: clear error, never a silent hang or fake 100%.
  setTimeout(function () {
    if (!done && gate && !gateError) {
      gateError = "Android is taking longer than 4 minutes to boot. " +
        "Check FREEHPGAMER, then tap Retry.";
      showGateRetry();
    }
  }, 260000);
  // Rotation/resize (Andrew Dec 17): if the viewport aspect flips
  // (phone rotated), re-preset the dynamic size and reload once so
  // the virtual display re-attaches at the new aspect; arrange
  // guard then re-fills + re-sizes Android to match.
  function resizeDecision(lastAspect, aspect) {
    if (!lastAspect || !aspect) return false;
    if ((lastAspect >= 1) !== (aspect >= 1)) return true;
    return Math.abs(aspect - lastAspect) / lastAspect > 0.10;
  }
  var lastAspect = (window.innerWidth || 390) / (window.innerHeight || 700), resizeTimer = null;
  if (window.addEventListener) window.addEventListener("resize", function () {
    if (fleetSystem !== "android") return;
    cropSignature = "";
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      var aspect = window.innerWidth / window.innerHeight;
      // Dynamic orientation (Andrew Dec 30, 2026): Aero window
      // landscape -> Android landscape; portrait -> portrait.
      // Debounced so dragging a window edge reloads once, after
      // the drag settles, not per intermediate size.
      if (resizeDecision(lastAspect, aspect) &&
          applyFleetSettings("android")) reloadWithFleet("android");
      else applyPhoneCrop();
      lastAspect = aspect;
    }, 800);
  });


  // --- bounded no-frame repair (v1.0.53, Dec 30, 2026 19% stall) ---
  // Auth fine + host ready + MoonlightWeb booted, but video 0x0 and
  // no frame ever: reloading alone cannot unwedge the Sunshine/MW
  // session. After 12 s in that exact state, POST the agent's
  // bounded /repair (relaunches Sunshine/MW, emulator untouched),
  // then reload into the fresh session. Cap 2 per 10 min persisted
  // across reloads; then a truthful manual Retry, never a loop.
  var REPAIR_CAP = 2, REPAIR_WINDOW_MS = 10 * 60 * 1000,
      NO_FRAME_MS = 20000;
  function repairDecision(state, now) {
    if (!state || now - (state.at || 0) > REPAIR_WINDOW_MS)
      return { action: "repair", count: 1 };
    if ((state.count || 0) >= REPAIR_CAP)
      return { action: "manual", count: state.count };
    return { action: "repair", count: (state.count || 0) + 1 };
  }
  var authReadySince = 0, repairInFlight = false;
  function showRepairRetry() {
    if (!overlay || overlay.querySelector("#fleet-retry-repair")) return;
    var btn = document.createElement("button");
    btn.id = "fleet-retry-repair";
    btn.textContent = "Retry stream";
    btn.style.cssText = "padding:10px 18px;border-radius:999px;border:0;" +
      "background:#7c3aed;color:#fff;font-size:15px;font-weight:600";
    btn.onclick = function () {
      storeDel("fleet-repair-state");
      reloadWithFleet(fleetSystem || "android");
    };
    overlay.appendChild(btn);
  }
  function checkNoFrameRepair() {
    if (done || repairInFlight || document.hidden) return;
    if (!authReadyNoGate() || streamReady || frameLive() ||
        mwSustainedFrame()) {
      authReadySince = 0;
      return;
    }
    if (!authReadySince) { authReadySince = Date.now(); return; }
    if (Date.now() - authReadySince < NO_FRAME_MS) return;
    var decision = repairDecision(
      storeGet("fleet-repair-state"), Date.now());
    if (decision.action === "manual") {
      authReadySince = Date.now();  // re-arm; manual button owns it
      if (!gateError) {
        gateError = "Video didn\u2019t arrive after stream repair " +
          "\u2014 FREEHPGAMER may be asleep or hung. Tap Retry, " +
          "or wake/check the PC.";
        showRepairRetry();
        render();
      }
      return;
    }
    storeSet("fleet-repair-state",
             { count: decision.count, at: Date.now() });
    savePctFloor(Math.max(displayPct, 92));
    repairInFlight = true;
    repairingPhase = true;
    try { window.parent.postMessage(
      { fleet: "progress", pct: displayPct, stage: "repairing",
        phase: "Repairing stream session" }, "*"); } catch (e) {}
    diagBeacon("repair-no-frame");
    render();
    var reloaded = false;
    function reloadFresh() {
      if (reloaded) return;
      reloaded = true;
      reloadWithFleet(fleetSystem || "android");
    }
    // Same-origin via Caddy (/fleet/repair -> agent :8491), like
    // autopair. Reload into the relaunched session whether the
    // repair call itself answered or timed out (attempt counted).
    fetch("/fleet/repair", { method: "POST", cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: "overlay-no-frame" }) })
      .then(function () { setTimeout(reloadFresh, 800); })
      .catch(function () { setTimeout(reloadFresh, 800); });
    setTimeout(reloadFresh, 25000);
  }
  setInterval(checkNoFrameRepair, 1000);

  // --- post-reveal white/stall watchdog (v1.0.52) ---
  var lastLiveAt = Date.now(), hiddenAt = 0, reattachUntil = 0,
      reconnecting = false;
  function reconnectCurtain(manual) {
    var old = document.getElementById("fleet-reconnect");
    if (old) old.remove();
    var el = document.createElement("div");
    el.id = "fleet-reconnect";
    el.setAttribute("role", "status");
    el.style.cssText = "position:fixed;inset:0;z-index:100000;display:flex;" +
      "flex-direction:column;align-items:center;justify-content:center;gap:14px;" +
      "background:#05080b;color:#e8f6ff;text-align:center;padding:24px;" +
      "font-family:-apple-system,system-ui,sans-serif";
    var msg = document.createElement("div");
    msg.style.cssText = "font-size:18px;font-weight:600;line-height:1.45";
    msg.textContent = manual
      ? "Stream didn\u2019t come back \u2014 FREEHPGAMER may be asleep or hung. " +
        "Tap Retry, or wake/check the PC."
      : "Reconnecting to Android\u2026 usually back in under a minute.";
    el.appendChild(msg);
    var row = document.createElement("div");
    row.style.cssText = "display:flex;gap:10px;flex-wrap:wrap;" +
      "justify-content:center";
    el.appendChild(row);
    // Back/control always present, even mid-reconnect (Jan 1,
    // 2027 video: back disappeared under Reconnecting).
    var backBtn = document.createElement("button");
    backBtn.textContent = "\u2190 Android";
    backBtn.style.cssText = "padding:12px 22px;border-radius:999px;" +
      "border:1px solid rgba(255,255,255,.35);" +
      "background:rgba(255,255,255,.14);color:#e8f6ff;" +
      "font-size:16px;font-weight:600";
    backBtn.onclick = function () {
      try { window.parent.postMessage(
        { fleet: "back" }, "*"); } catch (e) {}
    };
    row.appendChild(backBtn);
    if (!manual) {
      var startedAt = Date.now();
      var eta = document.createElement("div");
      eta.style.cssText = "font-size:14px;opacity:.75";
      eta.textContent = "Waiting 0s \u2014 if this passes ~60s, Retry will appear.";
      el.appendChild(eta);
      var etaTimer = setInterval(function () {
        if (!document.body.contains(el)) { clearInterval(etaTimer); return; }
        var s = Math.round((Date.now() - startedAt) / 1000);
        eta.textContent = "Waiting " + s + "s \u2014 reconnecting automatically; Retry appears at 25s.";
        // Bounded: never a stuck Reconnecting with no way out.
        if (s >= 25 && !row.querySelector(".fleet-reconnect-retry"))
          row.appendChild(mkReconnectRetry());
      }, 1000);
    }
    function mkReconnectRetry() {
      var btn = document.createElement("button");
      btn.className = "fleet-reconnect-retry";
      btn.textContent = "Retry stream";
      btn.style.cssText = "padding:12px 22px;border-radius:999px;border:0;" +
        "background:#7c3aed;color:#fff;font-size:16px;font-weight:600";
      btn.onclick = function () {
        storeDel("fleet-reconnect-state");
        storeDel("fleet-repair-state");
        savePctFloor(Math.max(displayPct, 92));
        try { window.parent.postMessage(
          { fleet: "android-stopped" }, "*"); } catch (e) {}
        setTimeout(function () { location.reload(); }, 600);
      };
      return btn;
    }
    if (manual) row.appendChild(mkReconnectRetry());
    document.body.appendChild(el);
  }
  function startReconnect(why) {
    if (reconnecting || !done) return;
    reconnecting = true;
    diagBeacon("reconnect-" + why);
    try { window.parent.postMessage(
      { fleet: "reconnecting", why: why }, "*"); } catch (e) {}
    var decision = reconnectDecision(
      storeGet("fleet-reconnect-state"), Date.now());
    if (decision.action === "manual") {
      reconnectCurtain(true);
      reconnecting = false;
      return;
    }
    storeSet("fleet-reconnect-state",
             { count: decision.count, at: Date.now() });
    // Reload resumes at Connecting-video percent, never 1%.
    savePctFloor(92);
    reconnectCurtain(false);
    setTimeout(function () { location.reload(); }, 700);
  }
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { hiddenAt = Date.now(); return; }
    if (done && hiddenAt && Date.now() - hiddenAt > 2500) {
      // Give the socket a real grace window to resume on its own;
      // only reload if no live frame lands inside it.
      reattachUntil = Date.now() + 5000;
      lastLiveAt = Date.now();
      diagBeacon("visible-reattach");
    }
    hiddenAt = 0;
  });
  if (window.addEventListener) window.addEventListener("pageshow", function (e) {
    if (e.persisted && done) {
      reattachUntil = Date.now() + 5000;
      lastLiveAt = Date.now();
    }
  });
  function showAndroidStopped(d) {
    if (stoppedShown) return;
    stoppedShown = true;
    diagBeacon("android-stopped");
    try { window.parent.postMessage(
      { fleet: "android-stopped",
        stage: (d && d.stage) || "stopped" }, "*"); } catch (e) {}
    reconnectCurtain(true);
    var msg = document.querySelector("#fleet-reconnect div");
    if (msg) msg.textContent = "Android stopped — the Windows " +
      "desktop is covered. Tap Retry to launch Android again.";
  }
  setInterval(function () {
    if (!done || document.hidden || reconnecting || stoppedShown) return;
    if (liveProof()) { lastLiveAt = Date.now(); return; }
    var now = Date.now();
    if (reattachUntil && now > reattachUntil) {
      reattachUntil = 0;
      startReconnect("white-after-return");
    } else if (!reattachUntil && now - lastLiveAt > 10000) {
      startReconnect("white-or-stalled");
    }
  }, 1000);
  // watcher stays: confinement state follows the live session.
})();
