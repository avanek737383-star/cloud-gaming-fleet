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
$pct = 55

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
function Write-Ready($stage, $percent, $ready, $errorMsg, $rect) {
    if (Superseded) { return }
    $script:pct = [math]::Max($script:pct, $percent)
    if (-not $ready) { $script:pct = [math]::Min($script:pct, 95) }
    $obj = [ordered]@{
        system = 'android'; game = 'android16'; stage = $stage
        percent = $(if ($ready) { 100 } elseif ($stage -in @('stopped','window-missing')) { 0 } else { $script:pct })
        ready = [bool]$ready; error = $errorMsg
        at = $LaunchAt; updated = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
    }
    if ($rect) { $obj.rect = $rect }
    $tmp = "$readyPath.tmp"
    # No BOM: PS 5.1 Set-Content -Encoding UTF8 writes one, which
    # broke readiness parsing on Dec 30, 2026.
    [IO.File]::WriteAllText($tmp, ($obj | ConvertTo-Json -Compress),
        (New-Object Text.UTF8Encoding($false)))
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
    $cb = [FleetWin+EnumProc]{
        param($h, $l)
        if ([FleetWin]::IsWindowVisible($h)) {
            $sb = New-Object Text.StringBuilder 512
            [void][FleetWin]::GetWindowText($h, $sb, 512)
            $cb2 = New-Object Text.StringBuilder 256
            [void][FleetWin]::GetClassName($h, $cb2, 256)
            $wpid = 0; [void][FleetWin]::GetWindowThreadProcessId($h, [ref]$wpid)
            $r = New-Object FleetWin+RECT
            [void][FleetWin]::GetWindowRect($h, [ref]$r)
            [void]$list.Add([pscustomobject]@{
                Hwnd = $h; Title = $sb.ToString(); Class = $cb2.ToString()
                Pid = $wpid; L = $r.L; T = $r.T; W = $r.R - $r.L; H = $r.B - $r.T })
        }
        return $true
    }
    [void][FleetWin]::EnumWindows($cb, [IntPtr]::Zero)
    return $list
}

function Get-EmulatorPids {
    # Console window title/class did not match the old title regex
    # (netsim spam stayed visible Dec 16, 2026): identify the
    # console by owning process tree instead — emulator.exe spawns
    # conhost + qemu, qemu spawns netsimd.
    $all = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue
    $ids = @($all | Where-Object { $_.Name -in @('emulator.exe','qemu-system-x86_64.exe','netsimd.exe') } |
        ForEach-Object { $_.ProcessId })
    $ids += @($all | Where-Object { $ids -contains $_.ParentProcessId } |
        ForEach-Object { $_.ProcessId })
    return $ids
}

$script:minimizedOnce = @{}
function Hide-Clutter($windows) {
    # Andrew live test Dec 17, 2026: Teams window, desktop widgets
    # and a Zoom toast were all visible around the emulator. In an
    # Android session NOTHING but the phone belongs on screen:
    # minimize every visible titled window that is not the emulator
    # (shell desktop/tray excluded -- the filled phone covers them),
    # hide emulator console/extended-controls. Log once per window
    # (the 500ms guard loop otherwise spams the log forever).
    $hidden = 0
    $emuPids = Get-EmulatorPids
    foreach ($w in $windows) {
        if ($w.Title -match '^Android Emulator') { continue }
        if ($w.Class -match 'Shell_TrayWnd|Progman|WorkerW|Shell_SecondaryTrayWnd') { continue }
        $pn = (Get-Process -Id $w.Pid -ErrorAction SilentlyContinue).ProcessName
        $key = "$($w.Hwnd)|$($w.Title)"
        if ($w.Title -match 'Extended controls') {
            [void][FleetWin]::ShowWindow($w.Hwnd, 0)  # phone only
            $hidden++
            if (-not $script:minimizedOnce[$key]) {
                $script:minimizedOnce[$key] = $true; Log "hid extended controls"
            }
        } elseif (($emuPids -contains $w.Pid) -or
                  $w.Title -match 'netsim|android-launch' -or
                  ($w.Class -match 'ConsoleWindowClass|CASCADIA' -and $w.Title -match 'emulator')) {
            [void][FleetWin]::ShowWindow($w.Hwnd, 0)  # SW_HIDE console spam
            $hidden++
            if (-not $script:minimizedOnce[$key]) {
                $script:minimizedOnce[$key] = $true
                Log "hid console: pid=$($w.Pid) class=$($w.Class) [$($w.Title)]"
            }
        } elseif ($w.Title -and $w.W -gt 40 -and $w.H -gt 40) {
            [void][FleetWin]::ShowWindow($w.Hwnd, 6)  # SW_MINIMIZE clutter
            $hidden++
            if (-not $script:minimizedOnce[$key]) {
                $script:minimizedOnce[$key] = $true
                Log "minimized clutter: $pn [$($w.Title)]"
            }
        }
    }
    return $hidden
}

$script:captureIsVd = $false
function Test-PhysicalScreen($screen) {
    # FREEHPGAMER physical panel: 1920x1080 at 125% = 1536x864 logical.
    $b = $screen.Bounds
    return (($b.Width -eq 1536 -and $b.Height -eq 864) -or
            ($b.Width -eq 1920 -and $b.Height -eq 1080))
}
function Get-CaptureScreen($emu) {
    # MoonlightWeb attaches the virtual display at the client's
    # window shape AND makes it primary (0,0); the physical panel
    # shifts negative. Jan 1, 2027 Mac landscape: VD 2342x1178 at
    # 0,0, physical 1536x864 at -1920 -- the old "non-primary = VD"
    # rule moved the emulator onto the physical display while
    # Sunshine captured the empty VD desktop (icons, UAC, clickable
    # host). Capture = the screen that is not the physical panel;
    # if sizes tie, primary (the VD) wins. One screen = Display 1
    # fallback, overlay crops to the phone rect.
    $screens = [System.Windows.Forms.Screen]::AllScreens
    $script:captureIsVd = ($screens.Count -gt 1)
    if ($script:captureIsVd) {
        $vd = $screens | Where-Object { -not (Test-PhysicalScreen $_) } |
            Select-Object -First 1
        if ($vd) { return $vd }
        return [System.Windows.Forms.Screen]::PrimaryScreen
    }
    if ($emu) { return [System.Windows.Forms.Screen]::FromHandle($emu.Hwnd) }
    return [System.Windows.Forms.Screen]::PrimaryScreen
}
function Get-Topology {
    $screens = [System.Windows.Forms.Screen]::AllScreens
    $sig = ($screens | ForEach-Object {
        "$($_.Bounds.X),$($_.Bounds.Y),$($_.Bounds.Width)x$($_.Bounds.Height)" }) -join ';'
    $portrait = $screens |
        Where-Object { $_.Bounds.Height -gt $_.Bounds.Width } |
        Select-Object -First 1
    $capture = if ($screens.Count -gt 1) { Get-CaptureScreen $null } else { $null }
    return [pscustomobject]@{ Sig = $sig; Portrait = $portrait
                              Capture = $capture }
}

function Get-RectFractions($arranged) {
    # Fractions of the CAPTURE screen (virtual portrait display when
    # attached for an iPhone stream, else the emulator's screen) —
    # the overlay confinement test is in stream-frame coordinates.
    $bounds = $arranged.Bounds
    if (-not $bounds) { $bounds = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds }
    $fx = ($arranged.X - $bounds.X) / $bounds.Width
    $fy = ($arranged.Y - $bounds.Y) / $bounds.Height
    $fw = $arranged.W / $bounds.Width; $fh = $arranged.H / $bounds.Height
    # Clamp to frame: oversized window = full-frame rect, never the
    # nonsense negative/>1 rect confinement choked on Dec 17, 2026.
    $cx = [math]::Max(0.0, [math]::Min(1.0, $fx)); $cy = [math]::Max(0.0, [math]::Min(1.0, $fy))
    return [ordered]@{
        x = [math]::Round($cx, 4); y = [math]::Round($cy, 4)
        w = [math]::Round([math]::Min(1.0 - $cx, $fw), 4)
        h = [math]::Round([math]::Min(1.0 - $cy, $fh), 4) }
}

function Set-Taskbar($show) {
    $tb = [FleetWin]::FindWindow('Shell_TrayWnd', $null)
    if ($tb -ne [IntPtr]::Zero) {
        [void][FleetWin]::ShowWindow($tb, $(if ($show) { 5 } else { 0 }))
    }
}
function Restore-Confinement {
    [void][FleetWin]::ClipCursor([IntPtr]::Zero)
    Set-Taskbar $true
    Restore-NotificationSounds
    Log 'confinement restored: cursor clip + taskbar'
}

# Windows notification sounds must not come through the Android
# stream (Andrew Jan 1, 2027 evening): Sunshine captures host
# audio, so toast/IM/mail sounds played over Android. Silence the
# notification sound events for the session, restore exact
# originals on exit. Originals persist to a file so a killed
# guard cannot strand the PC silent.
$script:notifBackupPath = Join-Path $root 'notification-sounds-backup.json'
$script:notifEvents = @('Notification.Default','Notification.IM',
    'Notification.Mail','Notification.Reminder','Notification.SMS',
    'Notification.Proximity','SystemNotification')
function Silence-NotificationSounds {
    try {
        if (-not (Test-Path $script:notifBackupPath)) {
            $orig = @{}
            foreach ($ev in $script:notifEvents) {
                $key = "HKCU:\AppEvents\Schemes\Apps\.Default\$ev\.Current"
                $val = (Get-ItemProperty $key -ErrorAction SilentlyContinue).'(default)'
                $orig[$ev] = $val
            }
            [IO.File]::WriteAllText($script:notifBackupPath,
                ($orig | ConvertTo-Json -Compress),
                (New-Object Text.UTF8Encoding($false)))
        }
        foreach ($ev in $script:notifEvents) {
            $key = "HKCU:\AppEvents\Schemes\Apps\.Default\$ev\.Current"
            if (Test-Path $key) { Set-ItemProperty $key '(default)' '' }
        }
        Log 'windows notification sounds silenced for Android session'
    } catch { Log "notification silence failed: $_" }
}
function Restore-NotificationSounds {
    try {
        if (-not (Test-Path $script:notifBackupPath)) { return }
        $orig = Get-Content $script:notifBackupPath -Raw | ConvertFrom-Json
        foreach ($ev in $script:notifEvents) {
            $key = "HKCU:\AppEvents\Schemes\Apps\.Default\$ev\.Current"
            $val = $orig.$ev
            if ((Test-Path $key) -and $null -ne $val) {
                Set-ItemProperty $key '(default)' $val
            }
        }
        Remove-Item $script:notifBackupPath -Force
        Log 'windows notification sounds restored'
    } catch { Log "notification restore failed: $_" }
}

function Center-Phone($emu, $windows) {
    # Size to fill the capture height: portrait AVD 1440x3120, so
    # height = working-area height, width from the phone aspect
    # (plus a little for window chrome / side toolbar). The
    # emulator may enforce its own aspect; re-read and recenter.
    # iPhone path: MoonlightWeb attaches the virtual display at the
    # client's portrait shape for the stream — if a portrait screen
    # exists, the phone belongs centered on THAT capture, filling it.
    # No portrait screen (Mac/Display 1) keeps the emulator's screen.
    $screen = Get-CaptureScreen $emu
    $wa = $screen.WorkingArea
    if ($script:captureIsVd) {
        # Virtual-display capture, either orientation: Android fills
        # 100%, no borders/desktop (Andrew Dec 17 + Dec 30, 2026).
        # Full Bounds (not WorkingArea) + ~4% oversize so title bar
        # / borders sit OFF-capture; only Android pixels remain.
        # Jan 1, 2027 3:08 PM: the emulator window stayed portrait
        # (550x1196) inside the landscape VD; asking for a landscape
        # oversize made it shrink anchored at the left edge, then
        # the recenter was ignored -- phone left, desktop right,
        # fill attempts flashing. When window and capture aspects
        # disagree, fit the window's OWN aspect inside the capture
        # and center it; the overlay clips everything outside the
        # phone rect to black, so no desktop shows either way.
        $wa = $screen.Bounds
        $emuAspect = if ($emu.H -gt 0) { $emu.W / $emu.H } else { 0 }
        $capAspect = $wa.Width / $wa.Height
        if ($emuAspect -gt 0 -and
            (($emuAspect -ge 1) -ne ($capAspect -ge 1))) {
            if ($capAspect -gt $emuAspect) {
                $h = [int]($wa.Height * 1.04); $w = [int]($h * $emuAspect)
            } else {
                $w = [int]($wa.Width * 1.04); $h = [int]($w / $emuAspect)
            }
            Log "aspect mismatch emu=$([math]::Round($emuAspect,3)) cap=$([math]::Round($capAspect,3)): fit window aspect ${w}x${h}, centered"
        } else {
            $h = [int]($wa.Height * 1.04)
            $w = [int]($wa.Width * 1.04)
        }
    } else {
        # Physical Display 1 fallback: portrait phone centered; the
        # overlay crops the stream to this rect (black bars, never
        # the host desktop/Teams).
        $h = $wa.Height
        $w = [int]($h * 1440 / 3120) + 56
    }
    $x = $wa.X + [int](($wa.Width - $w) / 2)
    [void][FleetWin]::ShowWindow($emu.Hwnd, 9)  # SW_RESTORE
    # HWND_TOP, SWP_SHOWWINDOW
    [void][FleetWin]::SetWindowPos($emu.Hwnd, [IntPtr]::Zero, $x, $wa.Y, $w, $h, 0x0040)
    Start-Sleep -Milliseconds 400
    $r = New-Object FleetWin+RECT
    [void][FleetWin]::GetWindowRect($emu.Hwnd, [ref]$r)
    $actualW = $r.R - $r.L; $actualH = $r.B - $r.T
    if ($script:captureIsVd -and $actualW -gt 0 -and
        ($actualW -lt $wa.Width * 0.9 -or $actualH -lt $wa.Height * 0.9)) {
        # Emulator enforced its own aspect and shrank: ask oversize
        # by the shrink ratio so the actual window fills the capture.
        $scaleW = if ($actualW -gt 0) { $w / $actualW } else { 1 }
        $scaleH = if ($actualH -gt 0) { $h / $actualH } else { 1 }
        $scale = [math]::Max($scaleW, $scaleH)
        if ($scale -gt 1.02 -and $scale -lt 1.6) {
            [void][FleetWin]::SetWindowPos($emu.Hwnd, [IntPtr]::Zero,
                $wa.X, $wa.Y, [int]($w * $scale), [int]($h * $scale), 0x0040)
            Start-Sleep -Milliseconds 400
            [void][FleetWin]::GetWindowRect($emu.Hwnd, [ref]$r)
            $actualW = $r.R - $r.L; $actualH = $r.B - $r.T
            Log "capture fill oversize x$([math]::Round($scale,2)) -> ${actualW}x${actualH}"
        }
    }
    $x2 = $wa.X + [int](($wa.Width - $actualW) / 2)
    $y2 = $wa.Y + [int](($wa.Height - $actualH) / 2)
    [void][FleetWin]::SetWindowPos($emu.Hwnd, [IntPtr]::Zero, $x2, $y2, $actualW, $actualH, 0x0040)
    [void][FleetWin]::BringWindowToTop($emu.Hwnd)
    [void][FleetWin]::SetForegroundWindow($emu.Hwnd)
    Start-Sleep -Milliseconds 600
    # Settle re-read (Jan 1, 2027 landscape borders): the emulator
    # enforces its guest aspect AFTER SetWindowPos and shrinks
    # back portrait-ish; the pre-shrink rect claimed full-frame
    # in readiness, so the overlay never cropped and the host
    # desktop showed beside Android. Report the settled truth.
    $r2 = New-Object FleetWin+RECT
    [void][FleetWin]::GetWindowRect($emu.Hwnd, [ref]$r2)
    if (($r2.R - $r2.L) -gt 0 -and ($r2.B - $r2.T) -gt 0) {
        $x2 = $r2.L; $y2 = $r2.T
        $actualW = $r2.R - $r2.L; $actualH = $r2.B - $r2.T
    }
    $fg = [FleetWin]::GetForegroundWindow()
    Log "centered settled rect=$x2,$y2 ${actualW}x${actualH} work=$($wa.Width)x$($wa.Height) fgMatch=$($fg -eq $emu.Hwnd)"
    return [pscustomobject]@{ X = $x2; Y = $y2; W = $actualW; H = $actualH
        Bounds = $screen.Bounds
        WorkW = $wa.Width; WorkH = $wa.Height; Focused = ($fg -eq $emu.Hwnd) }
}

$script:lastWmAspect = 0
$script:lastWmCheck = [DateTime]::MinValue
function Sync-AndroidSize($bounds) {
    # Dynamic phone resolution (Andrew Dec 17, 2026): AVD native
    # 1440x3120 aspect never matches the Safari-viewport-shaped
    # virtual display, so the emulator letterboxed inside its
    # window and wallpaper strips showed at the edges. Resize the
    # Android display itself (adb wm size) to the capture aspect:
    # width 1178 portrait, density scaled to keep UI size. Only
    # when aspect changes >2% (topology/rotation), never per loop.
    if (-not $bounds -or $bounds.Width -le 0) { return $false }
    $aspect = $bounds.Width / $bounds.Height
    # Guest shape drift (Jan 1, 2027 evening): guest was landscape
    # 1752x1178 inside a portrait capture while lastWmAspect said
    # portrait, so the aspect cache returned early forever and
    # Android letterboxed with Windows slivers. Re-verify the
    # guest's ACTUAL size/rotation at most every 10s even when the
    # capture aspect is unchanged.
    if ($script:lastWmAspect -gt 0 -and
        [math]::Abs($aspect - $script:lastWmAspect) / $script:lastWmAspect -lt 0.02 -and
        ((Get-Date) - $script:lastWmCheck).TotalSeconds -lt 10) { return $false }
    $script:lastWmCheck = Get-Date
    function Even($n) { return [int]([math]::Round($n / 2) * 2) }
    if ($bounds.Height -ge $bounds.Width) {
        $w = 1178; $h = Even (1178 / $aspect)
    } else {
        $h = 1178; $w = Even (1178 * $aspect)
    }
    # Density from the SHORT side: width-based density would blow
    # UI up in landscape (w ~2556 -> density ~994).
    $density = [int](560 * [math]::Min($w, $h) / 1440)
    if ($density -lt 200) { $density = 200 }
    # Resume re-arms a fresh arrange process (lastWmAspect resets),
    # which re-ran wm size and flashed the guest (Jan 1, 2027).
    # Ask the guest what it already has; same size = no touch.
    $cur = Invoke-Adb "-s emulator-5554 shell wm size" 8000
    $wantRot = if ($bounds.Width -gt $bounds.Height) { 1 } else { 0 }
    $curRot = Invoke-Adb "-s emulator-5554 shell settings get system user_rotation" 8000
    if ($cur -match "Override size: ${w}x${h}" -and "$curRot" -eq "$wantRot") {
        $script:lastWmAspect = $aspect
        return $false
    }
    if ($cur -match "Override size: ${w}x${h}") {
        # Size right, rotation wrong (gyro/manual rotate): fix
        # rotation only, no wm resize flash.
        [void](Invoke-Adb "-s emulator-5554 shell settings put system accelerometer_rotation 0" 8000)
        [void](Invoke-Adb "-s emulator-5554 shell settings put system user_rotation $wantRot" 8000)
        $script:lastWmAspect = $aspect
        Log "wm size skipped; android rotation corrected to $wantRot for capture $($bounds.Width)x$($bounds.Height)"
        return $true
    }
    $out = Invoke-Adb "-s emulator-5554 shell wm size ${w}x${h}" 8000
    $out2 = Invoke-Adb "-s emulator-5554 shell wm density $density" 8000
    # Landscape size with portrait rotation letterboxes the launcher
    # inside the window; match rotation to the capture shape.
    $rot = if ($bounds.Width -gt $bounds.Height) { 1 } else { 0 }
    [void](Invoke-Adb "-s emulator-5554 shell settings put system accelerometer_rotation 0" 8000)
    [void](Invoke-Adb "-s emulator-5554 shell settings put system user_rotation $rot" 8000)
    $script:lastWmAspect = $aspect
    Log "android display resized wm size ${w}x${h} density $density for capture $($bounds.Width)x$($bounds.Height) ($out $out2)"
    return $true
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
Write-Ready 'starting' 55 $false $null
$booted = $false; $arranged = $null; $lastArrange = [DateTime]::MinValue
$script:lastTopo = ''; $script:lastFill = [DateTime]::MinValue
$script:fillAttempts = 0; $script:offStreak = 0
$script:lastRectSig = ''; $script:lastRectWrite = [DateTime]::MinValue
while ((Get-Date) -lt $deadline) {
    if (Superseded) { Log 'superseded by newer launch; exiting'; exit 0 }
    $proc = Get-Process qemu-system-x86_64 -ErrorAction SilentlyContinue
    if ($proc) { Write-Ready 'emulator-running' 65 $false $null }
    $windows = Get-Windows
    $emu = $windows | Where-Object { $_.Title -match '^Android Emulator' -and $_.W -gt 200 -and $_.H -gt 200 } |
        Select-Object -First 1
    if ($emu) {
        Write-Ready 'window-found' 75 $false $null
        $hidden = Hide-Clutter $windows
        Write-Ready 'clutter-hidden' 82 $false $null
        if (((Get-Date) - $lastArrange).TotalSeconds -ge 8 -or -not $arranged) {
            $arranged = Center-Phone $emu $windows
            $lastArrange = Get-Date
            if ($arranged.Focused) { Write-Ready 'centered-focused' 88 $false $null }
        }
    }
    if (-not $booted) {
        $devices = Invoke-Adb 'devices' 5000
        if ($devices -match 'emulator-5554\s+device') {
            Write-Ready 'adb-connected' 93 $false $null
            # Guest shape BEFORE reveal (Jan 1, 2027): wm size used
            # to sync only in the post-ready guard, ~4s after the
            # curtain lifted on a portrait guest in a landscape
            # window (borders/desktop). Sync as soon as adb answers.
            if ($emu) {
                $capEarly = Get-CaptureScreen $emu
                if ($script:captureIsVd) {
                    [void](Sync-AndroidSize $capEarly.Bounds)
                }
            }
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
        $emu = $windows | Where-Object { $_.Title -match '^Android Emulator' -and $_.W -gt 200 -and $_.H -gt 200 } |
            Select-Object -First 1
        if ($emu) {
            $capFinal = Get-CaptureScreen $emu
            if ($script:captureIsVd -and (Sync-AndroidSize $capFinal.Bounds)) {
                Start-Sleep -Milliseconds 800  # guest resize settles
            }
            $arranged = Center-Phone $emu $windows
            if ($arranged.Focused) {
                Write-Ready 'ready' 100 $true $null (Get-RectFractions $arranged)
                Log 'ready: booted, centered, focused, clutter hidden; confinement guard on'
                # Input confinement (Andrew, Dec 16, 2026): interaction
                # ONLY with the phone — no desktop/Start/taskbar.
                # Clip cursor to the phone rect, hide taskbar, keep
                # the emulator foreground until superseded/stopped.
                $script:guardStage = 'ready'
                Silence-NotificationSounds
                while ($true) {
                    # Superseded: the NEW guard owns confinement now;
                    # restoring taskbar/cursor here would unconfine
                    # the live session (Dec 30, 2026 desktop escape).
                    if (Superseded) { Log 'superseded; leaving confinement to new guard'; exit 0 }
                    if (-not (Get-Process qemu-system-x86_64 -ErrorAction SilentlyContinue)) {
                        Write-Ready 'stopped' 0 $false 'Android stopped — tap Retry to launch it again.'
                        Restore-Confinement; exit 0
                    }
                    $windows = Get-Windows
                    $emu = $windows | Where-Object { $_.Title -match '^Android Emulator' -and $_.W -gt 200 -and $_.H -gt 200 } |
                        Select-Object -First 1
                    if ($emu) {
                        [void](Hide-Clutter $windows)
                        Set-Taskbar $false
                        # Virtual display attaches AFTER arrange (stream
                        # start): when a portrait capture appears, or
                        # the phone is not filling it, move/fill now --
                        # foreground alone was true on the landscape
                        # desktop while the stream showed clutter
                        # (Dec 17, 2026 live test).
                        $topo = Get-Topology
                        if ($topo.Sig -ne $script:lastTopo) {
                            Log "topology sig=$($topo.Sig) captureIsVd=$script:captureIsVd capture=$($topo.Capture.Bounds)"
                            $script:lastTopo = $topo.Sig
                            $script:fillAttempts = 0; $script:offStreak = 0
                        }
                        $needsFill = $false
                        if ($topo.Capture) {
                            if (Sync-AndroidSize $topo.Capture.Bounds) {
                                # Guest aspect just changed: the window
                                # may fill now; re-arm fill attempts.
                                $script:fillAttempts = 0
                                $script:offStreak = 0
                                $script:lastFill = [DateTime]::MinValue
                                Start-Sleep -Milliseconds 800
                            }
                            $pwa = $topo.Capture.Bounds
                            $cx = $emu.L + $emu.W / 2; $cy = $emu.T + $emu.H / 2
                            if ($cx -lt $pwa.X -or $cx -gt $pwa.X + $pwa.Width -or
                                $cy -lt $pwa.Y -or $cy -gt $pwa.Y + $pwa.Height -or
                                $emu.W -lt $pwa.Width * 0.85 -or
                                $emu.H -lt $pwa.Height * 0.85) { $needsFill = $true }
                        }
                        # Settled guard (Dec 17, 2026 violent vibration):
                        # needsFill never cleared (emulator enforces its
                        # aspect), so guard recentered every loop forever,
                        # fighting the emulator. Now: 3 consecutive
                        # off-target checks, 15s cooldown, max 3 attempts
                        # per topology, then settled until topology
                        # changes. Best-fit accepted, no vibration.
                        if ($needsFill) { $script:offStreak++ } else { $script:offStreak = 0 }
                        if ($script:offStreak -ge 3 -and $script:fillAttempts -lt 1 -and
                            ((Get-Date) - $script:lastFill).TotalSeconds -ge 15) {
                            $script:fillAttempts++; $script:offStreak = 0
                            $script:lastFill = Get-Date
                            Log "fill recenter attempt $($script:fillAttempts)/1 sig=$($topo.Sig)"
                            $arranged = Center-Phone $emu $windows
                            Write-Ready 'ready' 100 $true $null (Get-RectFractions $arranged)
                            if ($script:fillAttempts -ge 1) { Log 'guard settled: best-fit accepted, no recenter loop' }
                        }
                        $fg = [FleetWin]::GetForegroundWindow()
                        if ($fg -ne $emu.Hwnd) {
                            $fgWin = $windows | Where-Object { $_.Hwnd -eq $fg } | Select-Object -First 1
                            if ($fgWin -and ($fgWin.Class -match 'Windows.UI.Core|Shell_TrayWnd|DV2ControlHost|MultitaskingViewFrame' -or $fgWin.Title -match '^Start$')) {
                                [FleetWin]::keybd_event(0x1B, 0, 0, [IntPtr]::Zero)
                                [FleetWin]::keybd_event(0x1B, 0, 2, [IntPtr]::Zero)
                                Log "shell UI foreground ($($fgWin.Class)/$($fgWin.Title)); Esc + refocus phone"
                            }
                            # Refocus ONLY -- full Center-Phone here was
                            # half the vibration fight (Dec 17, 2026).
                            [void][FleetWin]::BringWindowToTop($emu.Hwnd)
                            [void][FleetWin]::SetForegroundWindow($emu.Hwnd)
                        }
                        # Truthful rect follow (Jan 1, 2027): if the
                        # emulator shrank after settle, readiness
                        # must say so (throttled) so the overlay
                        # crops to Android only -- never desktop.
                        if ($topo.Capture) {
                            $liveRect = Get-RectFractions ([pscustomobject]@{
                                X = $emu.L; Y = $emu.T; W = $emu.W; H = $emu.H
                                Bounds = $topo.Capture.Bounds })
                            $rectSig = "$($liveRect.x),$($liveRect.y),$($liveRect.w),$($liveRect.h)"
                            if ($rectSig -ne $script:lastRectSig -and
                                ((Get-Date) - $script:lastRectWrite).TotalSeconds -ge 5) {
                                $script:lastRectSig = $rectSig
                                $script:lastRectWrite = Get-Date
                                $arranged = [pscustomobject]@{
                                    X = $emu.L; Y = $emu.T; W = $emu.W; H = $emu.H
                                    Bounds = $topo.Capture.Bounds }
                                Write-Ready 'ready' 100 $true $null $liveRect
                                Log "rect follow $rectSig emu=$($emu.L),$($emu.T) $($emu.W)x$($emu.H)"
                            }
                        }
                        $clip = New-Object FleetWin+RECT
                        $clip.L = $arranged.X; $clip.T = $arranged.Y
                        $clip.R = $arranged.X + $arranged.W
                        $clip.B = $arranged.Y + $arranged.H
                        [void][FleetWin]::ClipCursor([ref]$clip)
                        if ($script:guardStage -ne 'ready') {
                            $script:guardStage = 'ready'
                            Write-Ready 'ready' 100 $true $null (Get-RectFractions $arranged)
                        }
                    } else {
                        # qemu alive, window gone: keep clutter/taskbar
                        # hidden and tell the overlay to curtain the
                        # host instead of revealing the desktop.
                        [void](Hide-Clutter $windows)
                        Set-Taskbar $false
                        if ($script:guardStage -ne 'window-missing') {
                            $script:guardStage = 'window-missing'
                            Write-Ready 'window-missing' 0 $false 'Android window missing — tap Retry to launch it again.'
                        }
                    }
                    Start-Sleep -Milliseconds 500
                }
            }
        }
    }
    Start-Sleep -Seconds 2
}
Write-Ready 'timeout' 95 $false 'Android did not finish booting within 4 minutes. The stream may still show the emulator; check FREEHPGAMER or tap Stop game and relaunch.'
Log 'timeout waiting for boot/arrange'
