# CloudGamingAgent scheduled task — persistent doorway, on-demand sessions.
# The tiny agent only listens for hub requests, so it should always be ready
# after any restart; Android/GPU sessions remain strictly on-demand.
# Run elevated on FREEHPGAMER. Back up the previous definition first:
#   Export-ScheduledTask -TaskName CloudGamingAgent | Out-File CloudGamingAgent-backup.xml
$ErrorActionPreference = 'Stop'

$python = 'C:\Users\Owner\AppData\Local\Programs\Python\Python311\python.exe'
$agent  = 'C:\AI\cloud-gaming-fleet\agent.py'
$workdir = 'C:\AI\cloud-gaming-fleet'

$action = New-ScheduledTaskAction -Execute $python -Argument "`"$agent`"" -WorkingDirectory $workdir

# Boot + logon, plus a 15-minute watchdog that revives a dead agent.
# MultipleInstances IgnoreNew means the watchdog never duplicates a running agent.
$boot    = New-ScheduledTaskTrigger -AtStartup
$logon   = New-ScheduledTaskTrigger -AtLogOn
$watchdog = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) `
    -RepetitionInterval (New-TimeSpan -Minutes 15) `
    -RepetitionDuration (New-TimeSpan -Days 3650)

$settings = New-ScheduledTaskSettingsSet `
    -MultipleInstances IgnoreNew `
    -StartWhenAvailable `
    -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit (New-TimeSpan -Seconds 0) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries

$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -RunLevel Highest

Register-ScheduledTask -TaskName 'CloudGamingAgent' -Action $action `
    -Trigger @($boot, $logon, $watchdog) -Settings $settings `
    -Principal $principal -Force | Out-Null

Start-ScheduledTask -TaskName 'CloudGamingAgent'
