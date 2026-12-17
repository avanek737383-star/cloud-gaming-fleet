# Runs in Owner's interactive session via the CloudGamingLaunch scheduled
# task, so the game window lands on the real desktop MoonlightWeb captures.
$ErrorActionPreference = 'SilentlyContinue'
$reqPath = Join-Path $PSScriptRoot 'launch-request.json'
if (-not (Test-Path $reqPath)) { exit 0 }
$req = Get-Content $reqPath -Raw | ConvertFrom-Json
if (-not (Test-Path $req.exe)) { exit 1 }
# Quote every argument containing whitespace (game paths have spaces);
# Start-Process -ArgumentList does not do this reliably.
$quoted = @($req.args) | ForEach-Object {
    if ($_ -match '\s') { '"' + ($_ -replace '"', '\"') + '"' } else { $_ }
}
$argString = $quoted -join ' '
if ($argString) {
    Start-Process -FilePath $req.exe -ArgumentList $argString -WorkingDirectory (Split-Path $req.exe)
} else {
    Start-Process -FilePath $req.exe -WorkingDirectory (Split-Path $req.exe)
}

# Android: center/focus the phone, hide clutter, and drive the
# readiness gate (boot_completed) for the loading overlay. Detached
# + bounded so this launcher exits immediately and a newer launch
# tap is never ignored; the arrange script self-exits if superseded.
if ($req.system -eq 'android') {
    $arrange = Join-Path $PSScriptRoot 'arrange-android.ps1'
    if (Test-Path $arrange) {
        Start-Process powershell.exe -WindowStyle Hidden -ArgumentList @(
            '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $arrange,
            '-LaunchAt', $req.at)
    }
}
