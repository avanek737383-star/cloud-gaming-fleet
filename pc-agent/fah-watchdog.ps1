# FAH Idle-GPU Watchdog (installed Dec 9, 2026; tandem logic Dec 22, 2026;
# swiftshader tandem removed Dec 30, 2026: Android/Windows VM always pause folding)
# Andrew's rule: Folding@home runs in tandem with the website chatbot
# (VanEk-1.5B) and the SMS Liquid model on the RTX A2000 -- they use
# different areas of the GPU and both/all fit. Resident model VRAM is
# NOT "GPU busy" by itself (the old total-VRAM > 1800 MiB line paused
# folding whenever VanEk-1.5B was resident at ~2365 MiB, freezing a
# work unit at 50.1% while GPU utilization sat at 0%).
#
# "GPU busy" now means a real job or true overflow risk:
#   - gpu-busy.flag exists (Muse GPU-job convention), OR
#   - Android emulator (qemu-system-x86_64) or Windows VM
#     (vmware-vmx) is active, even SwiftShader CPU rendering:
#     Andrew Dec 30, 2026 -- folding is filler and must never
#     compete with either tenant or help wedge FREEHPGAMER, OR
#   - free VRAM < 320 MiB (overflow line, same as the website-chat
#     gate; resume only at >= 512 MiB free, hysteresis so folding's
#     own few-hundred-MiB footprint cannot flap it), OR
#   - an unknown GPU process is present (anything that is not the
#     desktop, a browser, LM Studio/Bionic's llama-server, or FAH
#     itself -- e.g. a render, ComfyUI, or a game), OR
#   - while folding is paused, GPU compute stays >= 85% across
#     sustained samples (a real job, not a chat burst; while folding,
#     high utilization is FAH's own and is ignored).
# Busy -> pause the GPU group; free -> resume folding.
# Does NOTHING while C:\AI\fah-watchdog\hold.flag exists (manual /
# graded-round override -- hands off, flags are never removed here).
# Only state changes are logged, to watchdog.log beside this script.
#
# Simulation (no state change, hold.flag still respected for real
# runs):  fah-watchdog.ps1 -DryRun -SimulatedFreeMiB 100
#         fah-watchdog.ps1 -DryRun -SimulatedFreeMiB 1598 -SimulatedUsedMiB 2365
#
# Implementation note: the FAH state is read via fah_state.py (Python),
# because PowerShell 5.1's ConvertFrom-Json cannot parse the FAH state
# JSON - the default resource group is named "" and PS rejects empty
# property names. fahctl.py handles the fold/pause commands themselves.

param(
  [switch]$DryRun,
  [int]$SimulatedFreeMiB = -1,
  [int]$SimulatedUsedMiB = -1,
  [int]$SimulatedUtilPercent = -1,
  [string]$SimulatedProcesses = ""
)

$ErrorActionPreference = "SilentlyContinue"
$dir = "C:\AI\fah-watchdog"
$log = Join-Path $dir "watchdog.log"
$stateFile = Join-Path $dir "watchdog-state.json"

if (-not $DryRun -and (Test-Path (Join-Path $dir "hold.flag"))) { exit 0 }

$py = "C:\Users\Owner\AppData\Local\Programs\Python\Python311\python.exe"
if (-not (Test-Path $py)) { $py = "python" }

function Log($msg) {
  if ($DryRun) { Write-Output $msg; return }
  $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
  Add-Content -Path $log -Value "[$ts] $msg" -Encoding UTF8
}

function Get-FahPaused {
  $s = & $py "C:\AI\fah-watchdog\fah_state.py" 2>$null
  if ($s) { $s = "$s".Trim() }
  if ($s -eq "paused") { return $true }
  if ($s -eq "folding") { return $false }
  return $null
}

function Get-GpuReading {
  $line = & nvidia-smi --query-gpu=memory.used,memory.free,utilization.gpu --format=csv,noheader,nounits 2>$null | Select-Object -First 1
  if (-not $line) { return $null }
  $parts = "$line" -split ","
  if ($parts.Count -lt 3) { return $null }
  return @{
    UsedMiB = [int]$parts[0].Trim()
    FreeMiB = [int]$parts[1].Trim()
    UtilPercent = [int]$parts[2].Trim()
  }
}

# Processes that may legitimately share the GPU with folding: the
# Windows desktop, browsers, the resident-model servers (LM Studio /
# Bionic llama-server serving VanEk-1.5B and Liquid), and FAH itself.
$allowedProcessPattern = '(?i)(llama-server|Bionic|dwm|explorer|TextInputHost|ApplicationFrameHost|iCloudHome|Widgets|FahCore|FAHClient|chrome|msedge|firefox|Code|WindowsTerminal|SearchHost|StartMenuExperienceHost|ShellExperienceHost|RuntimeBroker|SystemSettings|Taskmgr|conhost|ctfmon|fontdrvhost|winlogon|csrss|sihost|dllhost|backgroundTaskHost|smartscreen|SecurityHealth)'

function Get-UnknownGpuProcesses {
  if ($SimulatedProcesses) {
    $names = $SimulatedProcesses -split ";"
  } else {
    $names = & nvidia-smi --query-compute-apps=process_name --format=csv,noheader 2>$null
  }
  $unknown = @()
  foreach ($name in $names) {
    $trimmed = "$name".Trim()
    if (-not $trimmed) { continue }
    if ($trimmed -notmatch $allowedProcessPattern) {
      $unknown += $trimmed
    }
  }
  return $unknown
}

if (-not $DryRun) {
  # 1. Make sure the client is running
  $proc = Get-Process FAHClient -ErrorAction SilentlyContinue
  if (-not $proc) {
    $cmd = 'cmd /c cd /d C:\ProgramData\FAHClient && "C:\Program Files\FAHClient\FAHClient.exe"'
    Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd } | Out-Null
    Log "FAH client was not running - started it"
    Start-Sleep -Seconds 10
  }

  # Wait for the control API (up to ~30s after a cold start)
  $paused = $null
  for ($i = 0; $i -lt 6; $i++) {
    $paused = Get-FahPaused
    if ($null -ne $paused) { break }
    Start-Sleep -Seconds 5
  }
  if ($null -eq $paused) { Log "Could not reach FAH control API - skipping this cycle"; exit 1 }
} else {
  $paused = Get-FahPaused
  if ($null -eq $paused) { $paused = $true }
}

# 2. Decide whether the GPU is busy with real work. Resident models
#    alone never count: free VRAM already accounts for them.
$flagBusy = Test-Path "C:\AI\gpu-busy.flag"
$gpu = Get-GpuReading
$usedMiB = if ($SimulatedUsedMiB -ge 0) { $SimulatedUsedMiB } elseif ($gpu) { $gpu.UsedMiB } else { 0 }
$freeMiB = if ($SimulatedFreeMiB -ge 0) { $SimulatedFreeMiB } elseif ($gpu) { $gpu.FreeMiB } else { -1 }
$utilPercent = if ($SimulatedUtilPercent -ge 0) { $SimulatedUtilPercent } elseif ($gpu) { $gpu.UtilPercent } else { 0 }

$lastBusyReason = ""
if (Test-Path $stateFile) {
  try {
    $saved = Get-Content $stateFile -Raw | ConvertFrom-Json
    $lastBusyReason = "$($saved.last_busy_reason)"
  } catch { $lastBusyReason = "" }
}

$flagContent = ""
if ($flagBusy) {
  try { $flagContent = (Get-Content "C:\AI\gpu-busy.flag" -Raw).Trim() } catch { $flagContent = "" }
}
$unknown = @(Get-UnknownGpuProcesses)
$tenantBusy = ""
if ($SimulatedProcesses -match '(?i)qemu-system-x86_64') { $tenantBusy = "Android emulator active" }
elseif ($SimulatedProcesses -match '(?i)vmware-vmx') { $tenantBusy = "Windows VM active" }
elseif (-not $SimulatedProcesses) {
  if (Get-Process qemu-system-x86_64 -ErrorAction SilentlyContinue) { $tenantBusy = "Android emulator active" }
  elseif (Get-Process vmware-vmx -ErrorAction SilentlyContinue) { $tenantBusy = "Windows VM active" }
}

$busy = $false
$reason = ""
if ($tenantBusy) {
  $busy = $true; $reason = "$tenantBusy - folding yields completely"
} elseif ($flagBusy -and ($SimulatedFreeMiB -lt 0 -or $SimulatedProcesses)) {
  $busy = $true; $reason = "gpu-busy.flag present"
} elseif ($freeMiB -ge 0 -and $freeMiB -lt 320) {
  $busy = $true; $reason = "VRAM overflow risk (free ${freeMiB} MiB, used ${usedMiB} MiB)"
} elseif ($lastBusyReason -like "VRAM overflow*" -and $freeMiB -ge 0 -and $freeMiB -lt 512) {
  $busy = $true; $reason = "VRAM overflow hysteresis (free ${freeMiB} MiB, resume at 512 MiB)"
} else {
  if ($unknown.Count -gt 0) {
    $busy = $true; $reason = "unknown GPU process: $($unknown[0])"
  } elseif ($paused -and $utilPercent -ge 85 -and $SimulatedFreeMiB -lt 0) {
    # Sustained compute while paused = a real job. Sample again over
    # ~12s; a single chat/SMS burst does not hold folding off.
    $sustained = $true
    for ($i = 0; $i -lt 3; $i++) {
      Start-Sleep -Seconds 4
      $sample = Get-GpuReading
      if (-not $sample -or $sample.UtilPercent -lt 85) { $sustained = $false; break }
    }
    if ($sustained) {
      $busy = $true; $reason = "sustained GPU compute while paused (${utilPercent}%+)"
    }
  }
}

if ($DryRun) {
  $decision = if ($busy) { "BUSY" } else { "FREE" }
  Write-Output "DRYRUN decision=$decision reason='$reason' freeMiB=$freeMiB usedMiB=$usedMiB util=$utilPercent paused=$paused flagBusy=$flagBusy flagContent='$flagContent' tenantBusy=$tenantBusy"
  exit 0
}

# 3. Enforce, remembering an overflow pause for the resume hysteresis.
try {
  @{ last_busy_reason = $reason; updated = (Get-Date -Format "yyyy-MM-dd HH:mm:ss") } |
    ConvertTo-Json | Set-Content $stateFile -Encoding UTF8
} catch {}

if ($busy -and -not $paused) {
  & $py "C:\Program Files\FAHClient\fahctl.py" pause | Out-Null
  Log "GPU busy ($reason) - paused folding"
} elseif (-not $busy -and $paused) {
  & $py "C:\Program Files\FAHClient\fahctl.py" fold | Out-Null
  Log "GPU free for tandem folding (free ${freeMiB} MiB, used ${usedMiB} MiB, util ${utilPercent}%) - resumed folding"
}
exit 0
