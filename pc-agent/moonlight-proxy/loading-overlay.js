// Cloud Gaming Fleet loading overlay for MoonlightWeb (Dec 16, 2026).
// Andrew's preference: show a real loading percentage, then get out of
// the way the moment the stream UI actually appears.
(function () {
  "use strict";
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
  var STAGE_TEXT = {
    launching: "Starting Android", starting: "Starting Android",
    "emulator-running": "Emulator running", "window-found": "Phone window open",
    "clutter-hidden": "Clearing the desktop", "centered-focused": "Centering the phone",
    "adb-connected": "Android booting", "boot-completed": "Almost ready"
  };

  function render() {
    if (!overlay || done) return;
    if (gateError) {
      label.textContent = gateError;
      bar.style.width = Math.min(gatePct, 95) + "%";
      return;
    }
    if (gate && streamReady) {
      var shown = Math.max(pct, Math.min(gatePct, 95));
      label.textContent = (STAGE_TEXT[gateStage] || "Loading Android") +
        "… " + shown + "%";
      bar.style.width = shown + "%";
      return;
    }
    label.textContent = "Loading stream… " + pct + "%";
    bar.style.width = pct + "%";
  }
  function pollGate() {
    gateCheckedAt = Date.now();
    fetch("https://freehpgamer.taile72a68.ts.net:8491/readiness",
          { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) {
        var age = Date.now() / 1000 - (d.at || 0);
        if (d.system === "android" && age < 360) {
          gate = d;
          gatePct = Math.max(gatePct, Math.min(d.percent || 0, 95));
          gateStage = d.stage || "";
          if (d.ready) { gate = null; maybeFinish(); }
          else if (d.error) { gateError = d.error; showAnyway(); }
        } else { gate = null; maybeFinish(); }
        render();
      })
      .catch(function () { /* agent unreachable: stream-only gate */ });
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
  function maybeFinish() {
    if (streamReady && !gate && !gateError) finish();
  }
  function bump() {
    if (done) return;
    var byCount = Math.round((seen / EXPECTED_RESOURCES) * 100);
    var byBytes = Math.round((bytes / EXPECTED_BYTES) * 100);
    pct = Math.max(pct, Math.min(95, Math.max(byCount, byBytes)));
    render();
  }
  function finish() {
    if (done || !overlay) return;
    done = true;
    pct = 100;
    label.textContent = "Loading stream… 100%";
    bar.style.width = "100%";
    overlay.style.opacity = "0";
    setTimeout(function () { overlay.remove(); }, 350);
  }
  function ready() {
    var main = document.getElementById("main-content");
    if (!main) return false;
    var text = (main.textContent || "").trim();
    return text.length > 20;  // stream UI has rendered
  }
  function build() {
    if (overlay || !document.body) return;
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
    label.style.cssText = "font-size:18px;font-weight:600;letter-spacing:.02em";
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
    pollGate();
    if (ready()) { streamReady = true; maybeFinish(); }
  }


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
  var watcher = setInterval(function () {
    build();
    if (ready()) streamReady = true;
    if (Date.now() - gateCheckedAt > 1000) pollGate();
    maybeFinish();
    render();
    if (done) clearInterval(watcher);
  }, 150);
  // Honest timeout: never sit at a fake percent forever.
  setTimeout(function () {
    if (!done && label && !gate) {
      label.textContent = "Still loading (" + pct + "%) — if this sticks, reload or check FREEHPGAMER.";
    }
  }, 30000);
  // Gate timeout: clear error, never a silent hang or fake 100%.
  setTimeout(function () {
    if (!done && gate && !gateError) {
      gateError = "Android is taking longer than 4 minutes to boot. " +
        "Check FREEHPGAMER, or show the stream anyway.";
      showAnyway();
    }
  }, 260000);
  setTimeout(function () { clearInterval(watcher); }, 120000);
})();
