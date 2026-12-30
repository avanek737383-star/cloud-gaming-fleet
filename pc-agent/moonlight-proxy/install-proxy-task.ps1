# MoonlightWebProxy (Caddy :8492) scheduled task — stream doorway.
# Dec 30, 2026: boot trigger ran at 4:10 PM and failed (result 1, tailnet
# IP not ready yet), with no restart/watchdog, so Android stream 502/503'd
# until started by hand at 6:11 PM. Fix: boot delay + logon + 5-minute
# watchdog + restart-on-failure, mirroring CloudGamingAgent. Caddy itself
# is only a proxy; Android/VM sessions remain strictly on-demand.
# Run elevated on FREEHPGAMER. Back up first:
#   Export-ScheduledTask -TaskName MoonlightWebProxy | Out-File MoonlightWebProxy-backup.xml
$ErrorActionPreference = 'Stop'
$caddy = 'C:\Users\Owner\AppData\Local\Microsoft\WinGet\Links\caddy.exe'
$cfg   = 'C:\AI\cloud-gaming-fleet\moonlight-proxy\Caddyfile'
$wd    = 'C:\AI\cloud-gaming-fleet\moonlight-proxy'
$action = New-ScheduledTaskAction -Execute $caddy `
    -Argument "run --config `"$cfg`" --adapter caddyfile" -WorkingDirectory $wd
$boot = New-ScheduledTaskTrigger -AtStartup
$boot.Delay = 'PT45S'
$logon = New-ScheduledTaskTrigger -AtLogOn
$watchdog = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 5) `
    -RepetitionDuration (New-TimeSpan -Days 3650)
$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew -StartWhenAvailable `
    -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -RunLevel Highest
Register-ScheduledTask -TaskName 'MoonlightWebProxy' -Action $action `
    -Trigger @($boot, $logon, $watchdog) -Settings $settings `
    -Principal $principal -Force | Out-Null
if (-not (Get-Process caddy -ErrorAction SilentlyContinue)) {
    Start-ScheduledTask -TaskName 'MoonlightWebProxy'
}
