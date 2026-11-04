# Reels Expert — one-shot bootstrap for a new machine (operator OR girlfriend).
# Usage:  powershell -ExecutionPolicy Bypass -File setup.ps1
# Gets a fresh PC ready to drive the SAME shared factory on the VPS: deps, CLIs, key perms, connection test.
$ErrorActionPreference = "Stop"
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $here

Write-Host "== Reels Expert setup ==" -ForegroundColor Cyan

# 1. Python venv + deps
if (-not (Test-Path ".venv")) {
  Write-Host "creating venv..."
  python -m venv .venv
}
& ".\.venv\Scripts\python.exe" -m pip install --quiet --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install --quiet -r clients\requirements.txt
Write-Host "deps installed." -ForegroundColor Green

# 2. ffmpeg check
if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
  Write-Host "ffmpeg not found. Install with: winget install Gyan.FFmpeg" -ForegroundColor Yellow
} else { Write-Host "ffmpeg OK." }

# 3. Generation CLIs (WaveSpeed + Kling) — the gen lanes shell out to these
if (Get-Command npm -ErrorAction SilentlyContinue) {
  foreach ($pkg in @(@("wavespeed", "@wavespeed/cli"), @("kling", "@klingai/cli-global"))) {
    if (-not (Get-Command $pkg[0] -ErrorAction SilentlyContinue)) {
      Write-Host "installing $($pkg[1]) ..."
      npm install -g $pkg[1] 2>&1 | Out-Null
    }
  }
  $ws = if (Get-Command wavespeed -ErrorAction SilentlyContinue) { "OK" } else { "MISSING" }
  $kl = if (Get-Command kling -ErrorAction SilentlyContinue) { "OK" } else { "MISSING" }
  Write-Host "CLIs: wavespeed $ws | kling $kl" -ForegroundColor Green
  Write-Host "  (auth once when you first generate locally: 'wavespeed login --api-key <key>' and 'kling login')" -ForegroundColor DarkGray
} else {
  Write-Host "npm not found — install Node.js to get the wavespeed/kling CLIs (optional; the VPS already has them)." -ForegroundColor Yellow
}

# 4. .env + local.config from examples (secrets travel with a FOLDER copy, so these usually already exist)
if (-not (Test-Path ".env")) {
  if (Test-Path ".env.example") { Copy-Item ".env.example" ".env" }
  Write-Host "created .env (fill in keys, or ask the operator for the shared .env)." -ForegroundColor Yellow
}
if (-not (Test-Path "local.config.json")) {
  if (Test-Path "local.config.json.example") { Copy-Item "local.config.json.example" "local.config.json" }
  Write-Host "created local.config.json (set your machine paths, or leave blank — the VPS holds the assets)." -ForegroundColor Yellow
}

# 5. Connect to the shared VPS (portable key in secrets/, fixes perms + tests SSH)
Write-Host "`n== connecting to the shared factory (VPS) ==" -ForegroundColor Cyan
try {
  & ".\.venv\Scripts\python.exe" -m core.vps test
  # pull the live shared state so THIS folder picks up exactly where the factory is now
  Write-Host "syncing latest shared state from the server..."
  & ".\.venv\Scripts\python.exe" -m core.vps pull-state
} catch {
  Write-Host "VPS connect failed. Check that secrets\openclaw_nerve_vps exists (it travels with the folder)." -ForegroundColor Yellow
}

# 6. Is the shared dashboard reachable?
try {
  $r = Invoke-WebRequest -Uri "http://194.233.80.34:8765" -TimeoutSec 8 -UseBasicParsing -ErrorAction Stop
} catch {
  $code = $_.Exception.Response.StatusCode.value__
  if ($code -eq 401) { Write-Host "shared dashboard reachable (needs the password) — OK" -ForegroundColor Green }
  else { Write-Host "dashboard check: $($_.Exception.Message)" -ForegroundColor Yellow }
}

# 7. readiness snapshot
Write-Host "`n== readiness ==" -ForegroundColor Cyan
try { & ".\.venv\Scripts\python.exe" onboard\onboard.py } catch { Write-Host "(onboard snapshot skipped)" -ForegroundColor DarkGray }

Write-Host "`n== You're set. ==" -ForegroundColor Green
Write-Host "  Dashboard:  use the configured dashboard URL and credentials"
Write-Host "  Telegram :  message the configured approval bot and tap Start"
Write-Host "  Locally  :  open this folder in Codex and ask it to make reels"
Write-Host "  See HANDOFF.md + knowledge\GF_GUIDE.md for the walkthrough." -ForegroundColor DarkGray
