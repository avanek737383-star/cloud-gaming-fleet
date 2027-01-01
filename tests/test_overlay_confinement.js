// Confinement mapping math (Dec 16, 2026): Android clicks outside
// the phone rect are ignored; desktop shortcuts blocked in-session.
// Phone rect from live arrange log: 550,0 436x824 in 1536x864 capture.
"use strict";
const assert = require("assert");
// Overlay is an IIFE touching document/window at load; stub minimal.
global.document = {
  addEventListener() {}, querySelector() { return null; },
  getElementById() { return null; }, readyState: "complete", body: null,
};
global.window = global;
global.PerformanceObserver = class { observe() {} };
global.MutationObserver = class { observe() {} };
const m = require("../pc-agent/moonlight-proxy/loading-overlay.js");

const media = { left: 0, top: 0, width: 1536, height: 864 };
const phone = { x: 550 / 1536, y: 0, w: 436 / 1536, h: 824 / 864 };
// Center of phone: inside.
assert.strictEqual(m.pointInPhone(768, 412, media, phone), true);
// Desktop left/right (Chrome/console territory): outside.
assert.strictEqual(m.pointInPhone(100, 412, media, phone), false);
assert.strictEqual(m.pointInPhone(1400, 412, media, phone), false);
// Taskbar strip below phone: outside.
assert.strictEqual(m.pointInPhone(768, 850, media, phone), false);
// Edges inclusive.
assert.strictEqual(m.pointInPhone(550, 0, media, phone), true);
assert.strictEqual(m.pointInPhone(986, 824, media, phone), true);
// Letterboxed media (iPhone portrait): media rect offset accounted.
const lb = { left: 0, top: 400, width: 390, height: 219 };
assert.strictEqual(m.pointInPhone(195, 500, lb, phone), true);
assert.strictEqual(m.pointInPhone(20, 500, lb, phone), false);
// No rect yet (booting): do not block.
assert.strictEqual(m.pointInPhone(0, 0, media, null), true);

// Desktop shortcuts blocked; game keys pass.
assert.strictEqual(m.isDesktopShortcut({ metaKey: true, key: "q" }), true);
assert.strictEqual(m.isDesktopShortcut({ key: "Meta" }), true);
assert.strictEqual(m.isDesktopShortcut({ altKey: true, key: "Tab" }), true);
assert.strictEqual(m.isDesktopShortcut({ altKey: true, key: "F4" }), true);
assert.strictEqual(m.isDesktopShortcut({ ctrlKey: true, key: "Escape" }), true);
assert.strictEqual(m.isDesktopShortcut({ key: "w" }), false);
assert.strictEqual(m.isDesktopShortcut({ key: "ArrowUp" }), false);
assert.strictEqual(m.isDesktopShortcut({ key: "Escape" }), false);
console.log("overlay confinement math ok");

// Android preset: portrait custom + direct touch; restore for games.
const androidSettings = m.fleetSettingsFor("android", {});
assert.strictEqual(androidSettings.touch_screen, true);
assert.strictEqual(androidSettings.stream_resolution, "custom");
assert.strictEqual(androidSettings.stream_custom_width, 1178);
// Dynamic size: default stub viewport 390x700 -> 1178x2114 (even),
 // matching Safari viewport aspect, no cover-crop.
assert.strictEqual(androidSettings.stream_custom_height, 2114);
const dyn = m.dynamicSize(390, 844);
assert.deepStrictEqual(dyn, { width: 1178, height: 2550 });
assert.deepStrictEqual(m.dynamicSize(844, 390), { height: 1178, width: 2550 });
const vpSettings = m.fleetSettingsFor("android", {}, { width: 390, height: 700 });
assert.strictEqual(vpSettings.stream_custom_height, 2114);
assert.strictEqual(androidSettings.others_off, true);
assert.strictEqual(androidSettings.touch_pad_mode, "never");
assert.strictEqual(androidSettings.touch_sensitivity, 0.7);
assert.strictEqual(androidSettings.hide_fs_handle, false);
assert.strictEqual(androidSettings.stream_bitrate, 24000);
assert.strictEqual(androidSettings.stream_bitrate_auto, false);
assert.strictEqual(androidSettings.stream_fps, 60);
assert.strictEqual(androidSettings.video_enhancement, "off");
assert.strictEqual(m.fleetSettingsFor("android", androidSettings), null);
const restored = m.fleetSettingsFor("cemu", androidSettings);
assert.strictEqual(restored.touch_screen, false);
assert.strictEqual(restored.stream_resolution, "auto");
assert.strictEqual(restored.touch_sensitivity, 2.2);
assert.strictEqual(m.fleetSettingsFor("cemu", {}), null);
console.log("fleet settings preset ok");

// Percent pacing: phase-weighted, time-bounded, never front-loaded.
assert.strictEqual(m.phaseTarget(null, 0, 95, false), 19);
assert.strictEqual(m.phaseTarget("stopping-previous", 10, 95, false), 35);
assert.strictEqual(m.phaseTarget("starting", 55, 95, false), 58);
assert.strictEqual(m.phaseTarget("boot-completed", 95, 95, false), 87);
assert.strictEqual(m.phaseTarget("ready", 100, 95, false), 92);
assert.strictEqual(m.phaseTarget("ready", 100, 95, true), 100);
assert.strictEqual(m.paceStep(0, 95, 150), 1);
assert.strictEqual(m.paceStep(0, 95, 0), 0);
assert.strictEqual(m.paceStep(90, 85, 10000), 90);
// Finishing sweep: bounded steps, never 19 -> BOOM 100.
assert.strictEqual(m.paceStep(19, 100, 50), 23);
assert.ok(m.paceStep(19, 100, 10000) <= 24);
let sweep = 19, ticks = 0;
while (sweep < 100 && ticks < 100) { sweep = m.paceStep(sweep, 100, 50); ticks++; }
assert.strictEqual(sweep, 100);
assert.ok(ticks >= 15 && ticks <= 30, "sweep ticks " + ticks);
// Contain media rect: aspect-matched stream fills viewport exactly;
// bottom-row tap maps inside (Play Store Search regression).
const el = { videoWidth: 1178, videoHeight: 2114,
  getBoundingClientRect: () => ({ left: 0, top: 0, width: 390, height: 700 }) };
const mr = m.mediaRectOf(el);
assert.ok(Math.abs(mr.width - 390) < 1 && Math.abs(mr.height - 700) < 1);
assert.strictEqual(m.pointInPhone(195, 650, mr, { x: 0, y: 0, w: 1, h: 1 }), true);
console.log("percent pacing ok");

// Preset-reload cap (Dec 22, 2026 reload loop): settings already
// matching never reloads; two persisted preset reloads per launch
// max, then cap (truthful error) instead of an infinite loop.
const now = 1000000000;
assert.strictEqual(m.presetDecision(null, "android", false, now), "none");
assert.strictEqual(m.presetDecision(null, "android", true, now), "reload");
assert.strictEqual(m.presetDecision(
  { system: "android", count: 1, at: now }, "android", true, now), "reload");
assert.strictEqual(m.presetDecision(
  { system: "android", count: 2, at: now }, "android", true, now), "cap");
assert.strictEqual(m.presetDecision(
  { system: "android", count: 9, at: now - 11 * 60 * 1000 },
  "android", true, now), "reload");  // stale window resets
assert.strictEqual(m.presetDecision(
  { system: "cemu", count: 9, at: now }, "android", true, now), "reload");
console.log("preset reload cap ok");

// Reconnect cap (Dec 29, 2026 white stream after screen off/on):
// auto-reload at most 3x per 10 min, then manual Retry so a
// sleeping/hung host never reload-loops.
assert.deepStrictEqual(m.reconnectDecision(null, now),
  { action: "reload", count: 1 });
assert.deepStrictEqual(m.reconnectDecision({ count: 2, at: now }, now),
  { action: "reload", count: 3 });
assert.deepStrictEqual(m.reconnectDecision({ count: 3, at: now }, now),
  { action: "manual", count: 3 });
assert.deepStrictEqual(
  m.reconnectDecision({ count: 3, at: now - 11 * 60 * 1000 }, now),
  { action: "reload", count: 1 });
console.log("reconnect cap ok");

// Auth+ready advance (Dec 30, 2026 19% park): auth confirmed, gate
// checked, no gate holding -> Connecting video target 92, never the
// load-phase cap; without auth it still parks honestly at load.
assert.strictEqual(m.phaseTarget(null, 0, 95, false, true), 92);
assert.strictEqual(m.phaseTarget(null, 0, 95, false, false), 19);
assert.strictEqual(m.phaseTarget("ready", 100, 95, false, true), 92);
console.log("auth-ready phase target ok");

// No-frame repair cap: 2 per 10 min, then manual Retry.
assert.deepStrictEqual(m.repairDecision(null, now),
  { action: "repair", count: 1 });
assert.deepStrictEqual(m.repairDecision({ count: 1, at: now }, now),
  { action: "repair", count: 2 });
assert.deepStrictEqual(m.repairDecision({ count: 2, at: now }, now),
  { action: "manual", count: 2 });
assert.deepStrictEqual(
  m.repairDecision({ count: 2, at: now - 11 * 60 * 1000 }, now),
  { action: "repair", count: 1 });
console.log("repair cap ok");

// Dec 31, 2026 iPhone repair loop: (1) overlay reload must keep the
// MoonlightWeb #go= alias + display or the reloaded page sits on the
// hosts picker and no stream relaunches; (2) iOS WebGL canvas pixels
// read back blank, so MW's first-decoded-frame marker at Android
// gate-ready is the frame proof -- never before ready, never for
// other systems (sleeping-display white frame stays covered there).
assert.strictEqual(m.reloadHash("android", 0, "AbC123", "vd"),
  "#fleet=android&go=AbC123&display=vd");
assert.strictEqual(m.reloadHash("android", 2, "AbC123", "vd"),
  "#fleet=android&preset=2&go=AbC123&display=vd");
assert.strictEqual(m.reloadHash("cemu", 0, null, null), "#fleet=cemu");
assert.strictEqual(m.mwFrameDecision("android", "ready", true, true), true);
assert.strictEqual(m.mwFrameDecision("android", "adb-connected", true, true), false);
assert.strictEqual(m.mwFrameDecision("android", "ready", false, true), false);
assert.strictEqual(m.mwFrameDecision("android", "ready", true, false), false);
assert.strictEqual(m.mwFrameDecision("cemu", "ready", true, true), false);
console.log("go-preserving reload + MW first-frame proof ok");

// Dec 30, 2026 Mac host-desktop escape / infinite loading:
// fine-pointer desktop gets mouse input (not touch), embedded
// Aero/iPhone shell never true-fullscreens over Recents/Home/clock,
// orientation flip re-presets, small nudges do not.
const mac = m.fleetSettingsFor("android", {},
  { width: 1400, height: 800 },
  { coarsePointer: false, embedded: true });
assert.strictEqual(mac.touch_screen, false);
assert.strictEqual(mac.touch_sensitivity, 1);
assert.strictEqual(mac.fullscreen_on_start, false);
assert.strictEqual(mac.hide_fs_handle, true);
assert.ok(mac.stream_custom_width > mac.stream_custom_height);
const iphone = m.fleetSettingsFor("android", {},
  { width: 390, height: 700 },
  { coarsePointer: true, embedded: true });
assert.strictEqual(iphone.touch_screen, true);
assert.strictEqual(iphone.fullscreen_on_start, false);
assert.ok(iphone.stream_custom_height > iphone.stream_custom_width);
const topLevel = m.fleetSettingsFor("android", {},
  { width: 390, height: 700 },
  { coarsePointer: true, embedded: false });
assert.strictEqual(topLevel.fullscreen_on_start, true);
assert.strictEqual(m.fleetSettingsFor("android", iphone,
  { width: 395, height: 705 },
  { coarsePointer: true, embedded: true }), null);
const flipped = m.fleetSettingsFor("android", iphone,
  { width: 700, height: 390 },
  { coarsePointer: true, embedded: true });
assert.ok(flipped.stream_custom_width > flipped.stream_custom_height);
assert.strictEqual(m.resizeDecision(0.55, 1.8), true);
assert.strictEqual(m.resizeDecision(0.55, 0.58), false);
assert.strictEqual(m.resizeDecision(1.75, 1.4), true);
// Phone-only crop: Display 1 fallback centers/scales only the
// emulator rect; visible phone center maps to viewport center.
const crop = m.phoneCropTransform(
  { width: 1400, height: 800 }, media, phone);
assert.ok(crop.scale > 0);
const phoneCx = 550 + 436 / 2, phoneCy = 824 / 2;
assert.ok(Math.abs(phoneCx * crop.scale + crop.tx - 700) < 1);
assert.ok(Math.abs(phoneCy * crop.scale + crop.ty - 400) < 1);
assert.ok(436 * crop.scale <= 1400 && 824 * crop.scale <= 800);
console.log("phone-only dynamic orientation ok");

// Jan 1, 2027 stuck-at-82: creep must visibly move during the
// ~27s guest boot (log: 82 at 14:02:36, still 82 at :46, 83 at
// :56 under +1/15s). Now adb 80 +1/4s capped 85 (below boot 87),
// boot 87 +1/4s capped 91, ready 92 +1/5s capped 98; monotonic.
assert.strictEqual(m.phaseTarget("adb-connected", 93, 95, false, false, 0), 80);
assert.strictEqual(m.phaseTarget("adb-connected", 93, 95, false, false, 8), 82);
assert.strictEqual(m.phaseTarget("adb-connected", 93, 95, false, false, 20), 85);
assert.strictEqual(m.phaseTarget("adb-connected", 93, 95, false, false, 120), 85);
assert.strictEqual(m.phaseTarget("boot-completed", 95, 95, false, false, 0), 87);
assert.strictEqual(m.phaseTarget("boot-completed", 95, 95, false, false, 16), 91);
assert.strictEqual(m.phaseTarget("ready", 100, 95, false, false, 30), 98);
let prev = 0;
for (let age = 0; age <= 60; age += 2) {
  const t = m.phaseTarget("adb-connected", 93, 95, false, false, age);
  assert.ok(t >= prev && t < 87, "adb creep monotonic/capped " + t);
  prev = t;
}
console.log("82 percent creep ok");
process.exit(0);
