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

process.exit(0);
