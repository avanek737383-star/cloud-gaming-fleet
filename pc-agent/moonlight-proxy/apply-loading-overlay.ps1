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
