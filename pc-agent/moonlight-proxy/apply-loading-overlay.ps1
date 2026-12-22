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
