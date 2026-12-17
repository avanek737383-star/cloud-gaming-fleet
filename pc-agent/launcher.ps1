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
# Single-active-session: agent already stopped the previous system.
# If this exact process is already running (re-tap of the live
# game), do not spawn a duplicate instance fighting for focus.
# Wake + hold display first (Dec 17 white-stream root cause:
# powered-off display captured by Sunshine for every system).
$wake = Join-Path $PSScriptRoot 'wake-display.ps1'
if (Test-Path $wake) {
    Start-Process powershell.exe -WindowStyle Hidden -ArgumentList @(
        '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $wake)
}
$alreadyRunning = $req.proc -and (Get-Process $req.proc -ErrorAction SilentlyContinue)
if (-not $alreadyRunning) {
    if ($argString) {
        Start-Process -FilePath $req.exe -ArgumentList $argString -WorkingDirectory (Split-Path $req.exe)
    } else {
        Start-Process -FilePath $req.exe -WorkingDirectory (Split-Path $req.exe)
    }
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

# Input confinement for every game system (Dec 16, 2026): keys were
# reaching the Windows desktop/Start menu instead of Mario Kart
# because the game was not foreground. focus-guard keeps the game
# maximized/foreground, hides the taskbar, clips the cursor to the
# game window, and flips readiness ready on focus verification.
# Android has arrange-android.ps1 with the same duties post-boot.
if ($req.system -in @('dolphin','cemu','azahar','android-legacy')) {
    $guard = Join-Path $PSScriptRoot 'focus-guard.ps1'
    if (Test-Path $guard) {
        Start-Process powershell.exe -WindowStyle Hidden -ArgumentList @(
            '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $guard,
            '-System', $req.system, '-Proc', $req.proc,
            '-LaunchAt', $req.at)
    }
}
