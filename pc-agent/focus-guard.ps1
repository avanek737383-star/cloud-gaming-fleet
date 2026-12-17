# Cloud Gaming Fleet — game focus guard + input confinement.
# Andrew (Dec 16, 2026): Mac keyboard reached Windows desktop/Start
# menu but NOT Mario Kart, because Cemu was not the foreground
# window (Android + Azahar were competing on the same desktop).
# Input must be confined/routed to the game; desktop functions
# blocked. This guard runs in Owner's interactive session for every
# confined game system (dolphin/cemu/azahar/android-legacy; Android
# proper has arrange-android.ps1 with the same duties):
#   - game window maximized, foreground, focus-verified -> ready
#   - taskbar hidden, cursor clipped to the game window rect
#   - Start menu / other windows stealing foreground: Esc + refocus
#   - other emulators' windows + clutter minimized
# Exits (restoring taskbar + cursor clip) when superseded by a newer
# launch or the game process is gone. Never kills anything itself;
# single-active-session enforcement lives in the PC agent.
param([string]$System = '', [string]$Proc = '', [double]$LaunchAt = 0)
$ErrorActionPreference = 'SilentlyContinue'
$root = $PSScriptRoot
$readyPath = Join-Path $root 'readiness.json'
$reqPath = Join-Path $root 'launch-request.json'
$logPath = Join-Path $root 'focus-guard.log'
function Log($msg) { "$(Get-Date -Format o) [$System] $msg" | Add-Content $logPath }
function Superseded {
    if ($LaunchAt -eq 0) { return $false }
    try {
        $req = Get-Content $reqPath -Raw | ConvertFrom-Json
        return ([math]::Abs([double]$req.at - $LaunchAt) -gt 0.01)
    } catch { return $false }
}
function Write-Ready($stage, $percent, $ready, $errorMsg, $rect) {
    if (Superseded) { return }
    $obj = [ordered]@{
        system = $System; game = $null; stage = $stage
        percent = $(if ($ready) { 100 } else { [math]::Min($percent, 95) })
        ready = [bool]$ready; error = $errorMsg
        at = $LaunchAt; updated = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    }
    try {
        $req = Get-Content $reqPath -Raw | ConvertFrom-Json
        $obj.game = $req.game
    } catch {}
    if ($rect) { $obj.rect = $rect }
    $tmp = "$readyPath.tmp"
    ($obj | ConvertTo-Json -Compress) | Set-Content $tmp -Encoding UTF8
    # Atomic replace: Move-Item -Force deletes first, and a reader
    # in that window saw "idle/ready" mid-launch (Dec 16, 2026 sim).
    if (Test-Path $readyPath) {
        [IO.File]::Replace($tmp, $readyPath, "$readyPath.bak")
    } else {
        [IO.File]::Move($tmp, $readyPath)
    }
    Log "stage=$stage pct=$($obj.percent) ready=$ready $errorMsg"
}

Add-Type -AssemblyName System.Windows.Forms
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class FleetGuard {
    public delegate bool EnumProc(IntPtr h, IntPtr l);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumProc cb, IntPtr l);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr h);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    public static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)]
    public static extern int GetClassName(IntPtr h, StringBuilder s, int n);
    [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int cmd);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool BringWindowToTop(IntPtr h);
    [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr h, out uint pid);
    [DllImport("user32.dll")] public static extern bool ClipCursor(ref RECT r);
    [DllImport("user32.dll")] public static extern bool ClipCursor(IntPtr r);
    [DllImport("user32.dll")] public static extern IntPtr FindWindow(string cls, string title);
    [DllImport("user32.dll")] public static extern void keybd_event(byte vk, byte scan, uint flags, IntPtr extra);
    [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
}
"@

# NOTE: never name the out-var $pid — it is PowerShell's automatic
# variable for the current process, so [ref]$pid silently keeps the
# guard's own pid for every window (focus-guard never matched the
# game window, Dec 16, 2026 live test).
function Get-Windows {
    $list = New-Object System.Collections.ArrayList
    $cb = [FleetGuard+EnumProc]{
        param($h, $l)
        if ([FleetGuard]::IsWindowVisible($h)) {
            $sb = New-Object Text.StringBuilder 512
            [void][FleetGuard]::GetWindowText($h, $sb, 512)
            $cb2 = New-Object Text.StringBuilder 256
            [void][FleetGuard]::GetClassName($h, $cb2, 256)
            $wpid = 0; [void][FleetGuard]::GetWindowThreadProcessId($h, [ref]$wpid)
            $r = New-Object FleetGuard+RECT
            [void][FleetGuard]::GetWindowRect($h, [ref]$r)
            [void]$list.Add([pscustomobject]@{
                Hwnd = $h; Title = $sb.ToString(); Class = $cb2.ToString()
                Pid = $wpid; L = $r.L; T = $r.T; W = $r.R - $r.L; H = $r.B - $r.T })
        }
        return $true
    }
    [void][FleetGuard]::EnumWindows($cb, [IntPtr]::Zero)
    return $list
}

$otherEmus = @('Dolphin','Cemu','azahar','VirtualBoxVM','qemu-system-x86_64','emulator')
function Hide-Clutter($windows, $keepPids) {
    foreach ($w in $windows) {
        if ($keepPids -contains $w.Pid) { continue }
        $pn = (Get-Process -Id $w.Pid -ErrorAction SilentlyContinue).ProcessName
        if ($w.Title -match 'HP Support Assistant' -or $pn -eq 'chrome' -or
            ($otherEmus -contains $pn)) {
            [void][FleetGuard]::ShowWindow($w.Hwnd, 6)  # SW_MINIMIZE
        }
    }
}

function Set-Taskbar($show) {
    $tb = [FleetGuard]::FindWindow('Shell_TrayWnd', $null)
    if ($tb -ne [IntPtr]::Zero) {
        [void][FleetGuard]::ShowWindow($tb, $(if ($show) { 5 } else { 0 }))
    }
}
function Restore {
    [void][FleetGuard]::ClipCursor([IntPtr]::Zero)
    Set-Taskbar $true
    Log 'guard exit: cursor clip + taskbar restored'
}

Log "guard start proc=$Proc launchAt=$LaunchAt"
$seen = $false; $readyWritten = $false
$deadline = (Get-Date).AddHours(12)
while ((Get-Date) -lt $deadline) {
    if (Superseded) { Restore; exit 0 }
    $procs = Get-Process $Proc -ErrorAction SilentlyContinue
    if (-not $procs) {
        if ($seen) { Restore; exit 0 }
        Start-Sleep -Milliseconds 500
        continue
    }
    $seen = $true
    $pids = @($procs | ForEach-Object { $_.Id })
    $windows = Get-Windows
    $game = $windows | Where-Object { $pids -contains $_.Pid -and $_.W -gt 200 -and $_.H -gt 200 } |
        Sort-Object { $_.W * $_.H } -Descending | Select-Object -First 1
    if (-not $game) { Start-Sleep -Milliseconds 500; continue }
    Hide-Clutter $windows $pids
    Set-Taskbar $false
    # Maximize (fullscreen games already cover the capture; windowed
    # ones like Azahar single-window fill it too).
    [void][FleetGuard]::ShowWindow($game.Hwnd, 3)  # SW_MAXIMIZE
    $fg = [FleetGuard]::GetForegroundWindow()
    if ($fg -ne $game.Hwnd) {
        $fgWin = $windows | Where-Object { $_.Hwnd -eq $fg } | Select-Object -First 1
        if ($fgWin -and ($fgWin.Class -match 'Windows.UI.Core|Shell_TrayWnd|DV2ControlHost|MultitaskingViewFrame' -or
                         $fgWin.Title -match '^Start$')) {
            # Start menu / shell UI stole focus: close it, refocus game.
            [FleetGuard]::keybd_event(0x1B, 0, 0, [IntPtr]::Zero)
            [FleetGuard]::keybd_event(0x1B, 0, 2, [IntPtr]::Zero)
            Log "shell UI foreground ($($fgWin.Class)/$($fgWin.Title)); Esc + refocus"
        }
        [void][FleetGuard]::BringWindowToTop($game.Hwnd)
        [void][FleetGuard]::SetForegroundWindow($game.Hwnd)
        Start-Sleep -Milliseconds 250
        $fg = [FleetGuard]::GetForegroundWindow()
    }
    $r = New-Object FleetGuard+RECT
    [void][FleetGuard]::GetWindowRect($game.Hwnd, [ref]$r)
    [void][FleetGuard]::ClipCursor([ref]$r)
    if ($fg -eq $game.Hwnd -and -not $readyWritten) {
        $bounds = [System.Windows.Forms.Screen]::FromHandle($game.Hwnd).Bounds
        $rect = [ordered]@{
            x = [math]::Round($r.L / $bounds.Width, 4)
            y = [math]::Round($r.T / $bounds.Height, 4)
            w = [math]::Round(($r.R - $r.L) / $bounds.Width, 4)
            h = [math]::Round(($r.B - $r.T) / $bounds.Height, 4) }
        Write-Ready 'ready' 100 $true $null $rect
        Log "ready: $($game.Title) rect=$($r.L),$($r.T) $($r.R-$r.L)x$($r.B-$r.T) focused, taskbar hidden, cursor clipped"
        $readyWritten = $true
    }
    Start-Sleep -Milliseconds 500
}
Restore
