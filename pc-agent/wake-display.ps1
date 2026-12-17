# Wake + hold the physical display during a Cloud Gaming session.
# Root cause Dec 17 2026 5:05 PM: VIDEOIDLE=300s and ~20h idle meant
# Sunshine captured a powered-off display; every system streamed a
# uniform white frame. v1.0.33 mouse-jiggle + ES_DISPLAY_REQUIRED
# did NOT wake it (Andrew 5:16 PM retest still white, powercfg
# /requests showed no display request from this process).
# v1.0.34 stronger: VIDEOIDLE=0 (never) on AC+DC while the GPU flag
# is live, SC_MONITORPOWER on-broadcast, periodic jiggle, restore
# the previous VIDEOIDLE value when the flag clears (max 6h).
$ErrorActionPreference = 'SilentlyContinue'
$log = Join-Path $PSScriptRoot 'wake-display.log'
function Log($m) { "$(Get-Date -Format o) $m" | Add-Content $log }
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class FleetWake {
  [DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint flags);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, int dx, int dy, uint d, IntPtr e);
  [DllImport("user32.dll")] public static extern IntPtr SendMessageTimeout(IntPtr h, uint m, IntPtr w, IntPtr l, uint f, uint t, out IntPtr r);
}
"@
function Wake {
  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED
  [void][FleetWake]::SetThreadExecutionState(0x80000003)
  # WM_SYSCOMMAND / SC_MONITORPOWER / -1 = monitor on, broadcast.
  $r = [IntPtr]::Zero
  [void][FleetWake]::SendMessageTimeout([IntPtr]0xffff, 0x0112,
    [IntPtr]0xf170, [IntPtr](-1), 2, 1000, [ref]$r)
  [FleetWake]::mouse_event(0x0001, 2, 0, 0, [IntPtr]::Zero)
  Start-Sleep -Milliseconds 120
  [FleetWake]::mouse_event(0x0001, -2, 0, 0, [IntPtr]::Zero)
}
# Save + zero VIDEOIDLE so the display cannot re-sleep mid-session.
$prev = 300
$q = powercfg /query SCHEME_CURRENT SUB_VIDEO VIDEOIDLE 2>$null | Out-String
if ($q -match 'Current AC Power Setting Index: 0x([0-9a-fA-F]+)') {
  $prev = [Convert]::ToInt32($Matches[1], 16)
}
if ($prev -eq 0) { $prev = 300 }  # another holder already zeroed it
powercfg /change monitor-timeout-ac 0 | Out-Null
powercfg /change monitor-timeout-dc 0 | Out-Null
Wake
Log "display wake+hold v2 pid=$PID prevVIDEOIDLE=$prev now=0"
$deadline = (Get-Date).AddHours(6)
while ((Get-Date) -lt $deadline) {
  Wake
  if (-not (Test-Path 'C:\AI\gpu-busy.flag')) { break }
  Start-Sleep -Seconds 30
}
[void][FleetWake]::SetThreadExecutionState(0x80000000)
$mins = [Math]::Max(1, [int]($prev / 60))
powercfg /change monitor-timeout-ac $mins | Out-Null
powercfg /change monitor-timeout-dc $mins | Out-Null
Log "display hold released, VIDEOIDLE restored ${mins}m"
