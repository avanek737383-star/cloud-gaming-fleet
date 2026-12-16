# Re-apply the Cloud Gaming Fleet loading-percentage overlay to
# MoonlightWeb's frontend (run after MoonlightWeb updates overwrite it).
# Idempotent: copies loading-overlay.js beside app.js and inserts one
# script tag into index.html if it is not already there.
$ErrorActionPreference = "Stop"
$frontend = "C:\Program Files\MoonlightWeb\frontend"
$src = Join-Path $PSScriptRoot "loading-overlay.js"
Copy-Item $src (Join-Path $frontend "js\fleet-loading.js") -Force
$index = Join-Path $frontend "index.html"
$html = Get-Content $index -Raw
if ($html -notmatch "fleet-loading\.js") {
    Copy-Item $index "$index.bak-fleet-loading" -Force
    $tag = '        <script async src="/js/fleet-loading.js"></script>' + "`r`n"
    $html = $html -replace '(?m)^(\s*<script async src="/js/bootWatch\.js)', ($tag + '$1')
    Set-Content $index $html -NoNewline -Encoding UTF8
}
Write-Host "fleet-loading overlay applied"
