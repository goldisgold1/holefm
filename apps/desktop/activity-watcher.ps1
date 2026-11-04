param(
  [ValidateRange(250, 60000)]
  [int]$IntervalMilliseconds = 5000
)

$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Text;

public static class TranscendenceForegroundWindow {
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();

    [DllImport("user32.dll", SetLastError = true)]
    public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint processId);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern int GetWindowTextLengthW(IntPtr hWnd);

    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    public static extern int GetWindowTextW(IntPtr hWnd, StringBuilder text, int maxCount);
}
'@

Add-Type -AssemblyName UIAutomationClient
Add-Type -AssemblyName UIAutomationTypes

$browserProcesses = @(
  'brave.exe',
  'chrome.exe',
  'chromium.exe',
  'firefox.exe',
  'msedge.exe',
  'opera.exe',
  'vivaldi.exe'
)

# Walking a Chromium accessibility tree is the expensive part of foreground
# tracking. Reuse the last address-bar result while the native window and title
# remain unchanged, then refresh at a short bounded interval for live tab edits.
$browserCacheKey = ''
$browserCacheLocation = $null
$browserCacheObservedAt = [DateTimeOffset]::MinValue
$browserCacheTtlMilliseconds = 15000

function ConvertTo-BrowserLocation {
  param([AllowNull()][string]$Value)

  if ([string]::IsNullOrWhiteSpace($Value)) { return $null }
  $candidate = $Value.Trim()
  if ($candidate -match '\s') { return $null }

  $uri = $null
  $isAbsoluteWebUrl = [Uri]::TryCreate($candidate, [UriKind]::Absolute, [ref]$uri) -and
    ($uri.Scheme -eq 'http' -or $uri.Scheme -eq 'https')

  if (-not $isAbsoluteWebUrl) {
    # Modern address bars frequently hide the scheme. Requiring a dot (or
    # localhost) avoids interpreting a one-word search query as a hostname.
    if ($candidate -notmatch '^(?i)(localhost(?::\d+)?(?:/.*)?|(?:[^/:]+\.)+[^/:]+(?::\d+)?(?:/.*)?)$') {
      return $null
    }
    $uri = $null
    if (-not [Uri]::TryCreate("https://$candidate", [UriKind]::Absolute, [ref]$uri)) { return $null }
  }

  if ([string]::IsNullOrWhiteSpace($uri.IdnHost)) { return $null }
  return [PSCustomObject]@{
    siteHost = $uri.IdnHost.TrimEnd('.').ToLowerInvariant()
    url = $uri.AbsoluteUri
  }
}

function Get-WindowTitle {
  param([IntPtr]$Handle)

  $reportedLength = [TranscendenceForegroundWindow]::GetWindowTextLengthW($Handle)
  if ($reportedLength -le 0) { return $null }

  # Win32 window text is bounded at 32,767 characters. Preserve the complete
  # title within that OS boundary so categorization can use page/document names.
  $capacity = [Math]::Min($reportedLength, 32767) + 1
  $buffer = [Text.StringBuilder]::new($capacity)
  [void][TranscendenceForegroundWindow]::GetWindowTextW($Handle, $buffer, $capacity)
  $title = $buffer.ToString().Trim()
  if ([string]::IsNullOrWhiteSpace($title)) { return $null }
  return $title
}

function Get-BrowserActivity {
  param(
    [IntPtr]$Handle,
    [string]$App
  )

  if ($browserProcesses -notcontains $App.ToLowerInvariant()) { return $null }

  try {
    $root = [System.Windows.Automation.AutomationElement]::FromHandle($Handle)
    if ($null -eq $root) { return $null }

    $editCondition = [System.Windows.Automation.PropertyCondition]::new(
      [System.Windows.Automation.AutomationElement]::ControlTypeProperty,
      [System.Windows.Automation.ControlType]::Edit
    )
    $edits = $root.FindAll([System.Windows.Automation.TreeScope]::Descendants, $editCondition)

    foreach ($edit in $edits) {
      $name = $edit.Current.Name
      $automationId = $edit.Current.AutomationId
      $addressControl =
        $name -match '(?i)(address|search or enter|enter address|search with)' -or
        $automationId -match '(?i)(address|urlbar|omnibox)'
      if (-not $addressControl) { continue }

      $valuePattern = $null
      if (-not $edit.TryGetCurrentPattern(
        [System.Windows.Automation.ValuePattern]::Pattern,
        [ref]$valuePattern
      )) { continue }

      $location = ConvertTo-BrowserLocation $valuePattern.Current.Value
      if ($null -ne $location) { return $location }
    }
  } catch {
    # Elevated windows, browser updates, and accessibility settings can make
    # UI Automation unavailable. App-level tracking still remains useful.
  }

  return $null
}

function Get-CachedBrowserActivity {
  param(
    [IntPtr]$Handle,
    [string]$App,
    [AllowNull()][string]$WindowTitle
  )

  if ($browserProcesses -notcontains $App.ToLowerInvariant()) {
    $script:browserCacheKey = ''
    $script:browserCacheLocation = $null
    return $null
  }

  $key = "$($Handle.ToInt64())|$App|$WindowTitle"
  $observedAt = [DateTimeOffset]::UtcNow
  if (
    $script:browserCacheKey -eq $key -and
    ($observedAt - $script:browserCacheObservedAt).TotalMilliseconds -lt $script:browserCacheTtlMilliseconds
  ) {
    return $script:browserCacheLocation
  }

  $script:browserCacheKey = $key
  $script:browserCacheObservedAt = $observedAt
  $script:browserCacheLocation = Get-BrowserActivity -Handle $Handle -App $App
  return $script:browserCacheLocation
}

function Get-ForegroundSample {
  $handle = [TranscendenceForegroundWindow]::GetForegroundWindow()
  if ($handle -eq [IntPtr]::Zero) { return $null }

  [uint32]$foregroundProcessId = 0
  [void][TranscendenceForegroundWindow]::GetWindowThreadProcessId($handle, [ref]$foregroundProcessId)
  if ($foregroundProcessId -eq 0) { return $null }

  try {
    $foregroundProcess = Get-Process -Id $foregroundProcessId -ErrorAction Stop
  } catch {
    return $null
  }

  $app = $foregroundProcess.ProcessName
  if ([string]::IsNullOrWhiteSpace($app)) { return $null }
  if (-not $app.EndsWith('.exe', [StringComparison]::OrdinalIgnoreCase)) { $app = "$app.exe" }

  $sample = [ordered]@{
    capturedAt = [DateTimeOffset]::UtcNow.ToString('o')
    app = $app
    processId = [uint32]$foregroundProcessId
  }

  $windowTitle = Get-WindowTitle $handle
  if ($null -ne $windowTitle) { $sample.windowTitle = $windowTitle }

  $browserActivity = Get-CachedBrowserActivity -Handle $handle -App $app -WindowTitle $windowTitle
  if ($null -ne $browserActivity) {
    $sample.siteHost = $browserActivity.siteHost
    $sample.url = $browserActivity.url
  }

  return [PSCustomObject]$sample
}

# This helper deliberately has no keyboard APIs or hooks. It samples only the
# foreground window/process and (for supported browsers) the address-bar value.
while ($true) {
  try {
    $sample = Get-ForegroundSample
    if ($null -ne $sample) {
      [Console]::Out.WriteLine(($sample | ConvertTo-Json -Compress))
      [Console]::Out.Flush()
    }
  } catch {
    # A transient window/process race should not terminate the persistent sampler.
  }

  Start-Sleep -Milliseconds $IntervalMilliseconds
}
