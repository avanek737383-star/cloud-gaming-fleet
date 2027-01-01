# Re-apply the Cloud Gaming Fleet loading-percentage overlay to
# MoonlightWeb's frontend (run after MoonlightWeb updates overwrite it).
# Idempotent: copies loading-overlay.js beside app.js and inserts one
# script tag into index.html. SYNCHRONOUS (no async): the overlay
# presets per-system stream settings (Android portrait/direct
# touch) and must run before the app reads them -- async raced
# the auto-launch and Andrew got landscape/mouse (Dec 17, 2026).
# The tag URL carries a content hash
# (?v=<hash>) so Safari can never serve a stale cached overlay —
# the unversioned URL + 1h static cache hid the readiness gate on
# Dec 16, 2026, and hard refresh did not reliably fix it.
$ErrorActionPreference = "Stop"
$frontend = "C:\Program Files\MoonlightWeb\frontend"
$src = Join-Path $PSScriptRoot "loading-overlay.js"
Copy-Item $src (Join-Path $frontend "js\fleet-loading.js") -Force
$index = Join-Path $frontend "index.html"
$html = Get-Content $index -Raw
$hash = (Get-FileHash $src -Algorithm SHA256).Hash.Substring(0, 8).ToLower()
$tag = '        <script src="/js/fleet-loading.js?v=' + $hash + '"></script>'
Copy-Item $index "$index.bak-fleet-loading" -Force
if ($html -match 'fleet-loading\.js') {
    $html = $html -replace '(?m)^\s*<script (async )?src="/js/fleet-loading\.js[^"]*"></script>', $tag
} else {
    $html = $html -replace '(?m)^(\s*<script async src="/js/bootWatch\.js)', ($tag + "`r`n" + '$1')
}
Set-Content $index $html -NoNewline -Encoding UTF8
Write-Host "fleet-loading overlay applied (v=$hash)"

# Caddy serves /js/* from the synced static copy, NOT Program Files
# (Dec 22, 2026 split-brain: shell tag carried the new hash but
# Caddy served the Dec 17 overlay, so the v1.0.43 fix never reached
# Andrew's phone and the reload loop repeated identically). Sync
# the static copy + its pre-gzipped twin here, and fail loudly if
# the served file does not hash-match the source.
$staticJs = Join-Path $PSScriptRoot "static\js"
if (Test-Path $staticJs) {
    Copy-Item $src (Join-Path $staticJs "fleet-loading.js") -Force
    Add-Type -AssemblyName System.IO.Compression
    $gzPath = Join-Path $staticJs "fleet-loading.js.gz"
    $inS = [System.IO.File]::OpenRead($src)
    $outS = [System.IO.File]::Create($gzPath)
    $gzip = New-Object System.IO.Compression.GZipStream($outS, [System.IO.Compression.CompressionLevel]::Optimal)
    $inS.CopyTo($gzip)
    $gzip.Dispose(); $outS.Dispose(); $inS.Dispose()
    $servedHash = (Get-FileHash (Join-Path $staticJs "fleet-loading.js") -Algorithm SHA256).Hash
    $srcHash = (Get-FileHash $src -Algorithm SHA256).Hash
    if ($servedHash -ne $srcHash) { throw "static fleet-loading.js hash mismatch after sync" }
    Write-Host "fleet-loading static copy synced (v=$hash)"
}

# Android real-drag patch (Dec 17, 2026 live test): MoonlightWeb
# touch_screen turns one-finger swipes into mouse-wheel scroll --
# right for Windows, wrong for the Android emulator (hypersensitive
# vertical, dead horizontal previews/reviews, jittery shade).
# When the overlay sets localStorage fleet-android-drag=1 (Android
# only), a swipe becomes press-drag-release at the finger (1:1),
# which the emulator reads as a true touchscreen swipe. TouchEnd
# already releases _touchDragging and suppresses scroll momentum.
# Idempotent via marker; fails loudly if upstream shape changes.
$svt = Join-Path $frontend "js\ui\StreamViewTouch.js"
$code = Get-Content $svt -Raw
if ($code -notmatch 'fleet-android-drag') {
    $anchor = "                    if (this._touchDragging) {"
    $patch = @'
                    let fleetDrag = false;
                    try { fleetDrag = localStorage.getItem('fleet-android-drag') === '1'; } catch (e) {}
                    if (fleetDrag && this._touchMoved) {
                        if (!this._touchDragging) {
                            this._touchDragging = true;
                            this._sendAbsTouch(this._touchStartX, this._touchStartY);
                            this._sendMouseButton(1, true);
                        }
                        this._sendAbsTouch(touch.clientX, touch.clientY);
                    } else if (this._touchDragging) {
'@
    if (-not $code.Contains($anchor)) { throw "StreamViewTouch anchor not found; drag patch NOT applied" }
    $code = $code.Replace($anchor, $patch.TrimEnd())
    Copy-Item $svt "$svt.bak-fleet-drag" -Force
    Set-Content $svt $code -NoNewline -Encoding UTF8
    Write-Host "fleet android drag patch applied"
} else {
    Write-Host "fleet android drag patch already present"
}

# Android touch mapping (Dec 17, 2026): stream is now sized to the
# viewport aspect and CSS is object-fit:contain (no crop), so
# _computeMediaRect must use min scale (contain). The earlier
# cover patch (max scale) offset bottom-row taps (Play Store
# Search/buttons dead) once the crop hid the status bar. Replace
# any cover patch with contain; marker fleet-contain-media-rect.
$sv = Join-Path $frontend "js\ui\StreamView.js"
$code = Get-Content $sv -Raw
if ($code -notmatch 'fleet-contain-media-rect') {
    $coverLine = "        const scale = (function(){ try { return localStorage.getItem('fleet-android-drag') === '1' ? Math.max(r.width / iw, r.height / ih) : Math.min(r.width / iw, r.height / ih); } catch (e) { return Math.min(r.width / iw, r.height / ih); } })(); // fleet-cover-media-rect"
    $containLine = "        const scale = Math.min(r.width / iw, r.height / ih); // fleet-contain-media-rect"
    if ($code.Contains($coverLine)) {
        $code = $code.Replace($coverLine, $containLine)
    } elseif ($code.Contains("        const scale = Math.min(r.width / iw, r.height / ih);")) {
        $code = $code.Replace("        const scale = Math.min(r.width / iw, r.height / ih);", $containLine)
    } else { throw "StreamView media-rect anchor not found; contain patch NOT applied" }
    Copy-Item $sv "$sv.bak-fleet-contain" -Force
    Set-Content $sv $code -NoNewline -Encoding UTF8
    Write-Host "fleet contain media-rect patch applied"
} else {
    Write-Host "fleet contain media-rect patch already present"
}

# Android wheel/scroll gain + drag threshold (Andrew Jan 1, 2027
# Mac landscape video: "scroll gain way too much movement for
# little scrolling", swipes delayed). A small trackpad swipe is
# 100-300 browser px = 1-3 full wheel notches into the emulator,
# which Android reads as a page fling. When the overlay sets
# fleet-android-input=1 (Android only, any pointer), desktop
# wheel travel scales x0.25, two-finger touch scroll drops from
# scale 4 to 1 (one-finger touch-screen 1.5 -> 0.75; the real
# drag patch bypasses wheel for one finger anyway), and the
# tap-vs-drag threshold drops 10px -> 4px so a swipe engages
# immediately instead of after 10px of dead travel. Other
# systems (games/desktop) keep upstream gains untouched.
# Idempotent via markers; fails loudly if upstream shape changes.
$svWheel = Join-Path $frontend "js\ui\StreamView.js"
$code = Get-Content $svWheel -Raw
if ($code -notmatch 'fleet-android-wheel-gain') {
    $anchor = @'
        if (d.deltaY)
            this._sendWheel('mousewheel', StreamView._wheelNotches(-d.deltaY, d.deltaMode), 'y');
        // Horizontal wheel (trackpad swipe, tilt wheel): browser deltaX is
        // positive scrolling right, same sign as the host's hscroll event.
        if (d.deltaX)
            this._sendWheel('mousehwheel', StreamView._wheelNotches(d.deltaX, d.deltaMode), 'x');
'@
    $patch = @'
        // fleet-android-wheel-gain: emulator wheel x0.25 (Jan 1, 2027).
        let fleetGain = 1;
        try { if (localStorage.getItem('fleet-android-input') === '1') fleetGain = 0.25; } catch (e) {}
        if (d.deltaY)
            this._sendWheel('mousewheel', StreamView._wheelNotches(-d.deltaY, d.deltaMode) * fleetGain, 'y');
        // Horizontal wheel (trackpad swipe, tilt wheel): browser deltaX is
        // positive scrolling right, same sign as the host's hscroll event.
        if (d.deltaX)
            this._sendWheel('mousehwheel', StreamView._wheelNotches(d.deltaX, d.deltaMode) * fleetGain, 'x');
'@
    if (-not $code.Contains($anchor.TrimEnd())) { throw "StreamView wheel anchor not found; wheel-gain patch NOT applied" }
    $code = $code.Replace($anchor.TrimEnd(), $patch.TrimEnd())
    Copy-Item $svWheel "$svWheel.bak-fleet-wheel" -Force
    Set-Content $svWheel $code -NoNewline -Encoding UTF8
    Write-Host "fleet android wheel-gain patch applied"
} else {
    Write-Host "fleet android wheel-gain patch already present"
}
$code = Get-Content $svWheel -Raw
if ($code -notmatch 'fleet-android-tap-threshold') {
    $anchor = "        this._touchTapThreshold = 10; // px max distance for a tap (vs drag)"
    $patch = "        this._touchTapThreshold = (function(){ try { return localStorage.getItem('fleet-android-drag') === '1' ? 4 : 10; } catch (e) { return 10; } })(); // fleet-android-tap-threshold px max distance for a tap (vs drag)"
    if (-not $code.Contains($anchor)) { throw "StreamView tap-threshold anchor not found; patch NOT applied" }
    $code = $code.Replace($anchor, $patch)
    Set-Content $svWheel $code -NoNewline -Encoding UTF8
    Write-Host "fleet android tap-threshold patch applied"
} else {
    Write-Host "fleet android tap-threshold patch already present"
}
$svTouch = Join-Path $frontend "js\ui\StreamViewTouch.js"
$code = Get-Content $svTouch -Raw
if ($code -notmatch 'fleet-android-scroll-gain') {
    $anchor = @'
    _curScrollScale() {
        return this._touchScreen && this._touchMaxFingers === 1
            ? this._touchScrollScale
            : this._scrollScale;
    }
'@
    $patch = @'
    _curScrollScale() {
        // fleet-android-scroll-gain: two-finger 4 -> 1, touch 1.5 -> 0.75.
        let fleetAndroid = false;
        try { fleetAndroid = localStorage.getItem('fleet-android-input') === '1'; } catch (e) {}
        if (fleetAndroid)
            return this._touchScreen && this._touchMaxFingers === 1 ? 0.75 : 1;
        return this._touchScreen && this._touchMaxFingers === 1
            ? this._touchScrollScale
            : this._scrollScale;
    }
'@
    if (-not $code.Contains($anchor.TrimEnd())) { throw "StreamViewTouch scroll-scale anchor not found; patch NOT applied" }
    $code = $code.Replace($anchor.TrimEnd(), $patch.TrimEnd())
    Copy-Item $svTouch "$svTouch.bak-fleet-scroll" -Force
    Set-Content $svTouch $code -NoNewline -Encoding UTF8
    Write-Host "fleet android scroll-gain patch applied"
} else {
    Write-Host "fleet android scroll-gain patch already present"
}

# Sync patched StreamView/StreamViewTouch into the Caddy static
# copy + pre-gzipped twins, hash-verified (same Dec 22 split-brain
# lesson as fleet-loading.js: Caddy serves static, not Program
# Files, so a frontend-only patch never reaches the browser).
$staticUi = Join-Path $PSScriptRoot "static\js\ui"
if (Test-Path $staticUi) {
    Add-Type -AssemblyName System.IO.Compression
    foreach ($name in @("StreamView.js", "StreamViewTouch.js")) {
        $srcFile = Join-Path $frontend "js\ui\$name"
        $dstFile = Join-Path $staticUi $name
        Copy-Item $srcFile $dstFile -Force
        $gzPath = "$dstFile.gz"
        $inS = [System.IO.File]::OpenRead($srcFile)
        $outS = [System.IO.File]::Create($gzPath)
        $gzip = New-Object System.IO.Compression.GZipStream($outS, [System.IO.Compression.CompressionLevel]::Optimal)
        $inS.CopyTo($gzip)
        $gzip.Dispose(); $outS.Dispose(); $inS.Dispose()
        $servedHash = (Get-FileHash $dstFile -Algorithm SHA256).Hash
        $srcHash = (Get-FileHash $srcFile -Algorithm SHA256).Hash
        if ($servedHash -ne $srcHash) { throw "static $name hash mismatch after sync" }
        Write-Host "fleet static $name synced"
    }
}
