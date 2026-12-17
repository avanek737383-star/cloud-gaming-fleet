# Wake + hold the physical display during a Cloud Gaming session.
# Root cause Dec 17 2026 5:05 PM: VIDEOIDLE=300s and ~20h idle meant
# Sunshine captured a powered-off display; every system (Android,
# MK8, Wii) streamed a uniform white frame behind a lifted curtain.
# Runs in Owner's interactive session via launcher.ps1. Holds
# ES_DISPLAY_REQUIRED while the GPU flag / session is live, jiggles
# the mouse once to wake, exits when the flag clears (max 6h).
$ErrorActionPreference = 'SilentlyContinue'
$log = Join-Path $PSScriptRoot 'wake-display.log'
function Log($m) { "$(Get-Date -Format o) $m" | Add-Content $log }
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class FleetWake {
  [DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, int dx, int dy, uint d, IntPtr e);
}
"@
# ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
[void][FleetWake]::SetThreadExecutionState(0x80000003)
[FleetWake]::mouse_event(0x0001, 1, 0, 0, [IntPtr]::Zero)
Start-Sleep -Milliseconds 120
[FleetWake]::mouse_event(0x0001, -1, 0, 0, [IntPtr]::Zero)
Log "display wake + hold started pid=$PID"
$deadline = (Get-Date).AddHours(6)
while ((Get-Date) -lt $deadline) {
  [void][FleetWake]::SetThreadExecutionState(0x80000003)
  if (-not (Test-Path 'C:\AI\gpu-busy.flag')) { break }
  Start-Sleep -Seconds 30
}
[void][FleetWake]::SetThreadExecutionState(0x80000000)
Log "display hold released"
