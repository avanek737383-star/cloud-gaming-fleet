# Cloud Gaming Fleet — Android launch arrange + readiness gate.
# Andrew (Dec 16, 2026): stream should open centered/focused on the
# phone itself, with desktop/boot clutter hidden behind the loading
# overlay until the emulator is fully booted and ready to use.
#
# Runs detached (hidden) from launcher.ps1 in Owner's interactive
# session, bounded to 4 minutes, writing readiness.json milestones
# the PC agent serves at /readiness and the MoonlightWeb loading
# overlay polls. Percent is milestone-based and capped below 100
# until boot_completed + centered + focused all verify. If a newer
# launch supersedes this one, exits without touching state (so a
# Mario Kart tap two minutes later is never fought over focus).
param([double]$LaunchAt = 0)
$ErrorActionPreference = 'SilentlyContinue'
$root = $PSScriptRoot
$readyPath = Join-Path $root 'readiness.json'
$reqPath = Join-Path $root 'launch-request.json'
$logPath = Join-Path $root 'arrange-android.log'
$adb = 'Y:\Android\Sdk\platform-tools\adb.exe'
$deadline = (Get-Date).AddSeconds(240)
$pct = 5

function Log($msg) {
    "$(Get-Date -Format o) $msg" | Add-Content $logPath
}
function Superseded {
    if ($LaunchAt -eq 0) { return $false }
    try {
        $req = Get-Content $reqPath -Raw | ConvertFrom-Json
        return ($req.system -ne 'android' -or [math]::Abs([double]$req.at - $LaunchAt) -gt 0.01)
    } catch { return $false }
}
function Write-Ready($stage, $percent, $ready, $errorMsg) {
    if (Superseded) { return }
    $script:pct = [math]::Max($script:pct, $percent)
    if (-not $ready) { $script:pct = [math]::Min($script:pct, 95) }
    $obj = [ordered]@{
        system = 'android'; game = 'android16'; stage = $stage
        percent = $(if ($ready) { 100 } else { $script:pct })
        ready = [bool]$ready; error = $errorMsg
        at = $LaunchAt; updated = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    }
    $tmp = "$readyPath.tmp"
    ($obj | ConvertTo-Json -Compress) | Set-Content $tmp -Encoding UTF8
    Move-Item $tmp $readyPath -Force
    Log "stage=$stage pct=$($obj.percent) ready=$ready $errorMsg"
}

Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class FleetWin {
    public delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] public static extern bool SetWindowPos(IntPtr h, IntPtr after, int x, int y, int w, int ht, uint flags);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
}
"@

function Get-Windows {
    $list = New-Object System.Collections.ArrayList
    $cb = [FleetWin+EnumProc]{
        param($h, $l)
        if ([FleetWin]::IsWindowVisible($h)) {
            $sb = New-Object Text.StringBuilder 512
            [void][FleetWin]::GetWindowText($h, $sb, 512)
            $cb2 = New-Object Text.StringBuilder 256
            [void][FleetWin]::GetClassName($h, $cb2, 256)
            $pid = 0; [void][FleetWin]::GetWindowThreadProcessId($h, [ref]$pid)
            $r = New-Object FleetWin+RECT
            [void][FleetWin]::GetWindowRect($h, [ref]$r)
            [void]$list.Add([pscustomobject]@{
                Hwnd = $h; Title = $sb.ToString(); Class = $cb2.ToString()
                Pid = $pid; L = $r.L; T = $r.T; W = $r.R - $r.L; H = $r.B - $r.T })
        }
        return $true
    }
    [void][FleetWin]::EnumWindows($cb, [IntPtr]::Zero)
    return $list
}

function Hide-Clutter($windows) {
    $hidden = 0
    foreach ($w in $windows) {
        if ($w.Title -match 'HP Support Assistant') {
            [void][FleetWin]::ShowWindow($w.Hwnd, 6)  # SW_MINIMIZE
            $hidden++
        } elseif ($w.Title -match 'netsim|android-launch' -or
                  ($w.Class -eq 'ConsoleWindowClass' -and $w.Title -match 'emulator')) {
            [void][FleetWin]::ShowWindow($w.Hwnd, 0)  # SW_HIDE console spam
            $hidden++
        }
    }
    return $hidden
}

function Center-Phone($emu, $windows) {
    # Size to fill the capture height: portrait AVD 1440x3120, so
    # height = working-area height, width from the phone aspect
    # (plus a little for window chrome / side toolbar). The
    # emulator may enforce its own aspect; re-read and recenter.
    $wa = [System.Windows.Forms.Screen]::FromHandle($emu.Hwnd).WorkingArea
    $h = $wa.Height
    $w = [int]($h * 1440 / 3120) + 56
    $x = $wa.X + [int](($wa.Width - $w) / 2)
    [void][FleetWin]::ShowWindow($emu.Hwnd, 9)  # SW_RESTORE
    # HWND_TOP, SWP_SHOWWINDOW
    [void][FleetWin]::SetWindowPos($emu.Hwnd, [IntPtr]::Zero, $x, $wa.Y, $w, $h, 0x0040)
    Start-Sleep -Milliseconds 400
    $r = New-Object FleetWin+RECT
    [void][FleetWin]::GetWindowRect($emu.Hwnd, [ref]$r)
    $actualW = $r.R - $r.L; $actualH = $r.B - $r.T
    $x2 = $wa.X + [int](($wa.Width - $actualW) / 2)
    $y2 = $wa.Y + [int](($wa.Height - $actualH) / 2)
    [void][FleetWin]::SetWindowPos($emu.Hwnd, [IntPtr]::Zero, $x2, $y2, $actualW, $actualH, 0x0040)
    # Park Extended controls beside the phone, not over it.
    foreach ($win in $windows) {
        if ($win.Title -match 'Extended controls') {
            [void][FleetWin]::SetWindowPos($win.Hwnd, [IntPtr]::Zero,
                ($x2 + $actualW + 8), $y2, $win.W, $win.H, 0x0040)
        }
    }
    [void][FleetWin]::BringWindowToTop($emu.Hwnd)
    [void][FleetWin]::SetForegroundWindow($emu.Hwnd)
    Start-Sleep -Milliseconds 300
    $fg = [FleetWin]::GetForegroundWindow()
    Log "centered rect=$x2,$y2 ${actualW}x${actualH} work=$($wa.Width)x$($wa.Height) fgMatch=$($fg -eq $emu.Hwnd)"
    return [pscustomobject]@{ X = $x2; Y = $y2; W = $actualW; H = $actualH
        WorkW = $wa.Width; WorkH = $wa.Height; Focused = ($fg -eq $emu.Hwnd) }
}

function Invoke-Adb($arguments, $timeoutMs = 5000) {
    if (-not (Test-Path $adb)) { return '' }
    $psi = New-Object Diagnostics.ProcessStartInfo
    $psi.FileName = $adb; $psi.Arguments = $arguments
    $psi.UseShellExecute = $false; $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $p = [Diagnostics.Process]::Start($psi)
    if (-not $p.WaitForExit($timeoutMs)) { try { $p.Kill() } catch {}; return '' }
    return $p.StandardOutput.ReadToEnd().Trim()
}

Log "arrange start launchAt=$LaunchAt"
Write-Ready 'starting' 10 $false $null
$booted = $false; $arranged = $null; $lastArrange = [DateTime]::MinValue
while ((Get-Date) -lt $deadline) {
    if (Superseded) { Log 'superseded by newer launch; exiting'; exit 0 }
    $proc = Get-Process qemu-system-x86_64 -ErrorAction SilentlyContinue
    if ($proc) { Write-Ready 'emulator-running' 20 $false $null }
    $windows = Get-Windows
    $emu = $windows | Where-Object { $_.Title -match '^Android Emulator' } |
        Select-Object -First 1
    if ($emu) {
        Write-Ready 'window-found' 35 $false $null
        $hidden = Hide-Clutter $windows
        Write-Ready 'clutter-hidden' 50 $false $null
        if (((Get-Date) - $lastArrange).TotalSeconds -ge 8 -or -not $arranged) {
            $arranged = Center-Phone $emu $windows
            $lastArrange = Get-Date
            if ($arranged.Focused) { Write-Ready 'centered-focused' 65 $false $null }
        }
    }
    if (-not $booted) {
        $devices = Invoke-Adb 'devices' 5000
        if ($devices -match 'emulator-5554\s+device') {
            Write-Ready 'adb-connected' 80 $false $null
            $done = Invoke-Adb '-s emulator-5554 shell getprop sys.boot_completed' 6000
            $anim = Invoke-Adb '-s emulator-5554 shell getprop init.svc.bootanim' 6000
            Log "boot_completed='$done' bootanim='$anim'"
            if ($done -eq '1' -and $anim -ne 'running') { $booted = $true }
        }
    }
    if ($booted -and $emu) {
        Write-Ready 'boot-completed' 95 $false $null
        # Final arrange after boot (window may have resized), then reveal.
        $windows = Get-Windows
        [void](Hide-Clutter $windows)
        $emu = $windows | Where-Object { $_.Title -match '^Android Emulator' } |
            Select-Object -First 1
        if ($emu) {
            $arranged = Center-Phone $emu $windows
            if ($arranged.Focused) {
                Write-Ready 'ready' 100 $true $null
                Log 'ready: booted, centered, focused, clutter hidden'
                exit 0
            }
        }
    }
    Start-Sleep -Seconds 2
}
Write-Ready 'timeout' 95 $false 'Android did not finish booting within 4 minutes. The stream may still show the emulator; check FREEHPGAMER or tap Stop game and relaunch.'
Log 'timeout waiting for boot/arrange'
