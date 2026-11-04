param(
  [Parameter(Mandatory = $true)]
  [ValidateRange(1, 4294967295)]
  [uint32]$TargetProcessId,

  [Parameter(Mandatory = $true)]
  [ValidateLength(1, 260)]
  [string]$ExpectedApp,

  [switch]$CloseBrowserTab
)

$ErrorActionPreference = 'Stop'

Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;

public static class TranscendenceBlockedActivity {
    public const uint WM_CLOSE = 0x0010;

    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll", SetLastError = true)]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool PostMessage(IntPtr hWnd, uint message, UIntPtr wParam, IntPtr lParam);
}
'@

$handle = [TranscendenceBlockedActivity]::GetForegroundWindow()
if ($handle -eq [IntPtr]::Zero) { exit 2 }

[uint32]$foregroundProcessId = 0
[void][TranscendenceBlockedActivity]::GetWindowThreadProcessId($handle, [ref]$foregroundProcessId)
if ($foregroundProcessId -ne $TargetProcessId) { exit 3 }

$foregroundProcess = Get-Process -Id $TargetProcessId -ErrorAction Stop
$actualApp = $foregroundProcess.ProcessName
if (-not $actualApp.EndsWith('.exe', [StringComparison]::OrdinalIgnoreCase)) { $actualApp = "$actualApp.exe" }
if (-not $actualApp.Equals($ExpectedApp, [StringComparison]::OrdinalIgnoreCase)) { exit 4 }
if ($actualApp.Equals('TranscendenceOS.exe', [StringComparison]::OrdinalIgnoreCase)) { exit 5 }

if ($CloseBrowserTab) {
  # Send Ctrl+W only after re-validating that the detected browser window is
  # still foreground. This closes the active tab without killing the browser.
  Add-Type -AssemblyName System.Windows.Forms
  if ([TranscendenceBlockedActivity]::GetForegroundWindow() -ne $handle) { exit 6 }
  [System.Windows.Forms.SendKeys]::SendWait('^w')
  exit 0
}

# Desktop apps receive WM_CLOSE so they can run their normal save/exit flow.
[void][TranscendenceBlockedActivity]::PostMessage(
  $handle,
  [TranscendenceBlockedActivity]::WM_CLOSE,
  [UIntPtr]::Zero,
  [IntPtr]::Zero
)
