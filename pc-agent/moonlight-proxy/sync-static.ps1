# Sync MoonlightWeb's static frontend into the Caddy proxy folder and
# pre-gzip text assets, so Caddy serves the 182-module graph directly
# instead of proxying every file through MoonlightWeb's HTTP server
# (which stalled Safari first loads, Dec 16, 2026). Re-run after
# MoonlightWeb updates, together with apply-loading-overlay.ps1
# (run that first so fleet-loading.js is included in the copy).
$ErrorActionPreference = "Stop"
$frontend = "C:\Program Files\MoonlightWeb\frontend"
$dest = Join-Path $PSScriptRoot "static"
foreach ($dir in @("js", "css", "assets", "locales")) {
    $target = Join-Path $dest $dir
    if (Test-Path $target) { Remove-Item $target -Recurse -Force }
    Copy-Item (Join-Path $frontend $dir) $target -Recurse -Force
}
Add-Type -AssemblyName System.IO.Compression
$textExt = @(".js", ".css", ".json", ".svg", ".webmanifest")
$count = 0
Get-ChildItem $dest -Recurse -File | Where-Object { $textExt -contains $_.Extension } | ForEach-Object {
    $gz = "$($_.FullName).gz"
    $in = [System.IO.File]::OpenRead($_.FullName)
    $out = [System.IO.File]::Create($gz)
    $gzip = New-Object System.IO.Compression.GZipStream($out, [System.IO.Compression.CompressionLevel]::Optimal)
    $in.CopyTo($gzip)
    $gzip.Dispose(); $out.Dispose(); $in.Dispose()
    $count++
}
Write-Host "static synced to $dest ($count files pre-gzipped)"
