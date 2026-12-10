param(
    [string]$ProjectRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$SkillsRoot = (Join-Path $env:USERPROFILE '.codex\skills'),
    [string]$OutputDirectory = (Join-Path (Split-Path -Parent $PSScriptRoot) 'dist'),
    [switch]$IncludeCredentials
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$projectRootPath = [IO.Path]::GetFullPath($ProjectRoot)
$skillsRootPath = [IO.Path]::GetFullPath($SkillsRoot)
$outputDirectoryPath = [IO.Path]::GetFullPath($OutputDirectory)
$tempRootPath = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$stagePath = [IO.Path]::GetFullPath((Join-Path $tempRootPath ("reels-expert-friend-" + [guid]::NewGuid().ToString('N'))))

if (-not $stagePath.StartsWith($tempRootPath, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to stage outside the temporary directory: $stagePath"
}

$bundleName = 'reels-expert-friend-bundle'
$bundlePath = Join-Path $stagePath $bundleName
$projectDestination = Join-Path $bundlePath 'reels-expert'
$bundledSkillsDestination = Join-Path $bundlePath 'skills'
$stamp = Get-Date -Format 'yyyy-MM-dd'
$archivePrefix = if ($IncludeCredentials) { 'reels-expert-inhouse' } else { 'reels-expert-friend' }
$archivePath = Join-Path $outputDirectoryPath ("$archivePrefix-$stamp.zip")
$hashPath = "$archivePath.sha256.txt"
$skillNames = @(
    'reels-expert',
    'reels-batch-factory',
    'kling-cli',
    'chatcut-batch-editor',
    'computer-use',
    'playwright',
    'orca-cli',
    'orchestration'
)

$excludedSegments = @(
    '.agents', '.browser-profile', '.claude', '.claude-plugin', '.git', '.playwright-cli',
    '.tmp.driveupload', '__pycache__', 'assets', 'cache', 'competitors', 'dist', 'events',
    'indexes', 'logs', 'node_modules', 'outputs', 'recovery', 'reports', 'secrets', 'state',
    'tmp', 'uploads'
)
$excludedExtensions = @('.7z', '.exe', '.jpg', '.jpeg', '.key', '.log', '.mp4', '.pem', '.png', '.pyo', '.pyc', '.tgz', '.zip')
$excludedNamePatterns = @(
    '*build_friend_bundle*', '*verify_friend_bundle*', '*claude*', '*gf-machine*', '*openclaw*',
    '*reels-expert-skill-upgraded*', '*transcendence*', '*two-machine-sync*', '*vps-nerve*'
)
if ($IncludeCredentials) {
    $excludedSegments = @($excludedSegments | Where-Object { $_ -ne 'secrets' })
    $excludedExtensions = @($excludedExtensions | Where-Object { $_ -notin @('.key', '.pem') })
    $excludedNamePatterns = @($excludedNamePatterns | Where-Object { $_ -ne '*openclaw*' })
}

function Test-PortableRelativePath {
    param([Parameter(Mandatory)][string]$RelativePath)
    $segments = $RelativePath -split '[\\/]'
    foreach ($segment in $segments) {
        if ($excludedSegments -contains $segment.ToLowerInvariant()) { return $false }
        foreach ($pattern in $excludedNamePatterns) {
            if ($segment -like $pattern) { return $false }
        }
    }
    if ($excludedExtensions -contains ([IO.Path]::GetExtension($RelativePath).ToLowerInvariant())) { return $false }
    return $true
}

function Copy-PortableTree {
    param(
        [Parameter(Mandatory)][string]$Source,
        [Parameter(Mandatory)][string]$Destination
    )
    if (-not (Test-Path -LiteralPath $Source)) { return }
    $sourceFull = [IO.Path]::GetFullPath($Source)
    Get-ChildItem -Recurse -File -Force -LiteralPath $sourceFull | ForEach-Object {
        $relative = $_.FullName.Substring($sourceFull.TrimEnd('\').Length).TrimStart('\')
        if (-not (Test-PortableRelativePath $relative)) { return }
        $target = Join-Path $Destination $relative
        $targetParent = Split-Path -Parent $target
        New-Item -ItemType Directory -Force -Path $targetParent | Out-Null
        Copy-Item -LiteralPath $_.FullName -Destination $target -Force
    }
}

function Set-JsonPropertyIfPresent {
    param(
        [Parameter(Mandatory)]$Object,
        [Parameter(Mandatory)][string]$Name,
        $Value
    )
    if ($null -ne $Object -and $Object.PSObject.Properties.Name -contains $Name) {
        $Object.$Name = $Value
    }
}

function Sanitize-Config {
    param([Parameter(Mandatory)][string]$Path)
    $config = Get-Content -Raw -LiteralPath $Path | ConvertFrom-Json

    Set-JsonPropertyIfPresent $config.dashboard 'public_origin' ''

    foreach ($name in @('chrome_profile_path', 'instagram_cookie_file', 'holeai_inbox_folder', 'holeai_review_folder')) {
        Set-JsonPropertyIfPresent $config.browser_lanes $name ''
    }

    foreach ($name in @('avatar_library', 'outfit_references', 'holeai_automation_root', 'holeai_dir', 'default_teeth_reference', 'model_identity_set')) {
        Set-JsonPropertyIfPresent $config.assets $name ''
    }

    foreach ($name in @('name', 'host', 'user', 'key', 'remote_dir', 'adspower_api')) {
        Set-JsonPropertyIfPresent $config.vps $name ''
    }

    Set-JsonPropertyIfPresent $config.kling 'adspower_profile' ''
    Set-JsonPropertyIfPresent $config.refpic 'gpt_adspower_profile' ''
    Set-JsonPropertyIfPresent $config.refpic 'avatars' @()
    Set-JsonPropertyIfPresent $config.refpic 'outfits' @()
    Set-JsonPropertyIfPresent $config.adspower 'scan_profile' ''
    Set-JsonPropertyIfPresent $config.market 'our_handles' @()
    Set-JsonPropertyIfPresent $config.watchlist 'handles' @()
    Set-JsonPropertyIfPresent $config 'competitors' @()
    Set-JsonPropertyIfPresent $config.autopilot 'telegram_chat_id' ''

    if ($null -ne $config.funnels) {
        Set-JsonPropertyIfPresent $config.funnels 'profiles' @()
        if ($null -ne $config.funnels.sources) {
            foreach ($sourceName in @('oopsie', 'fanvue')) {
                $source = $config.funnels.sources.$sourceName
                Set-JsonPropertyIfPresent $source 'adspower_profile' ''
                Set-JsonPropertyIfPresent $source 'chrome_user_data_dir' ''
            }
        }
    }

    $jsonText = $config | ConvertTo-Json -Depth 100
    [IO.File]::WriteAllText($Path, $jsonText, [Text.UTF8Encoding]::new($false))
}

function Replace-TextLiteral {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Old,
        [Parameter(Mandatory)][string]$New
    )
    if (-not (Test-Path -LiteralPath $Path)) { return }
    $content = Get-Content -Raw -LiteralPath $Path
    if ($content.Contains($Old)) {
        [IO.File]::WriteAllText($Path, $content.Replace($Old, $New), [Text.UTF8Encoding]::new($false))
    }
}

function Write-Utf8File {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][AllowEmptyString()][string]$Content
    )
    $parent = Split-Path -Parent $Path
    if ($parent) { New-Item -ItemType Directory -Force -Path $parent | Out-Null }
    [IO.File]::WriteAllText($Path, $Content, [Text.UTF8Encoding]::new($false))
}

try {
    New-Item -ItemType Directory -Force -Path $projectDestination, $bundledSkillsDestination, $outputDirectoryPath | Out-Null

    $projectDirectories = @(
        'bridge', 'clients', 'core', 'dashboard', 'knowledge', 'methods', 'onboard', 'prompts',
        'references', 'schemas', 'scripts', 'tests', 'mcp_server', 'whiteboard\public', 'whiteboard\src'
    )
    foreach ($relativeDirectory in $projectDirectories) {
        $source = Join-Path $projectRootPath $relativeDirectory
        $destination = Join-Path $projectDestination $relativeDirectory
        Copy-PortableTree -Source $source -Destination $destination
    }

    $whiteboardRootFiles = @('.gitignore', '.oxlintrc.json', 'index.html', 'package-lock.json', 'package.json', 'README.md', 'tsconfig.app.json', 'tsconfig.json', 'tsconfig.node.json', 'vite.config.ts')
    foreach ($name in $whiteboardRootFiles) {
        $source = Join-Path $projectRootPath (Join-Path 'whiteboard' $name)
        if (Test-Path -LiteralPath $source) {
            $destination = Join-Path $projectDestination (Join-Path 'whiteboard' $name)
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $destination) | Out-Null
            Copy-Item -LiteralPath $source -Destination $destination -Force
        }
    }

    $projectRootFiles = @(
        '.env.example', 'AGENTS.md', 'FEATURES.md', 'HANDOFF.md', 'LESSONS.md', 'OPERATIONS.md',
        'ORCA_OPERATIONS.md', 'PORTABILITY.md', 'README.md', 'ROADMAP.md', 'SOP.md', 'config.json',
        'local.config.json.example', 'skills-lock.json', 'test_all.py', 'verify.py'
    )
    if ($IncludeCredentials) {
        $projectRootFiles += @('.env', '.synctoken', 'local.config.json')
    }
    foreach ($name in $projectRootFiles) {
        $source = Join-Path $projectRootPath $name
        if (Test-Path -LiteralPath $source) {
            Copy-Item -LiteralPath $source -Destination (Join-Path $projectDestination $name) -Force
        }
    }
    if ($IncludeCredentials) {
        Replace-TextLiteral -Path (Join-Path $projectDestination 'local.config.json') -Old 'C:/Users/Administrator' -New '__FRIEND_USERPROFILE__'
        Replace-TextLiteral -Path (Join-Path $projectDestination 'local.config.json') -Old 'C:\Users\Administrator' -New '__FRIEND_USERPROFILE__'
    }

    $architectureSource = Join-Path $projectRootPath 'handoff\ICP_POSITIONING_TOOLSET_ARCHITECTURE.md'
    if (Test-Path -LiteralPath $architectureSource) {
        $architectureDestination = Join-Path $projectDestination 'handoff\ICP_POSITIONING_TOOLSET_ARCHITECTURE.md'
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $architectureDestination) | Out-Null
        Copy-Item -LiteralPath $architectureSource -Destination $architectureDestination -Force
    }

    if ($IncludeCredentials) {
        Copy-PortableTree -Source (Join-Path $projectRootPath 'secrets') -Destination (Join-Path $projectDestination 'secrets')
    }

    foreach ($skillName in $skillNames) {
        $source = Join-Path $skillsRootPath $skillName
        if (-not (Test-Path -LiteralPath (Join-Path $source 'SKILL.md'))) {
            throw "Missing required skill: $source"
        }
        Copy-PortableTree -Source $source -Destination (Join-Path $bundledSkillsDestination $skillName)
    }

    $skillTextExtensions = @('.cmd', '.json', '.md', '.ps1', '.py', '.toml', '.txt', '.yaml', '.yml')
    Get-ChildItem -Recurse -File -Force -LiteralPath $bundledSkillsDestination | Where-Object {
        $skillTextExtensions -contains $_.Extension.ToLowerInvariant()
    } | ForEach-Object {
        Replace-TextLiteral -Path $_.FullName -Old 'C:/Users/Administrator' -New '__FRIEND_USERPROFILE__'
        Replace-TextLiteral -Path $_.FullName -Old 'C:\Users\Administrator' -New '__FRIEND_USERPROFILE__'
        if (-not $IncludeCredentials) {
            Replace-TextLiteral -Path $_.FullName -Old '<YOUR_VPS_IP>' -New '<operator-vps-host>'
        }
    }

    $stagedSkill = Join-Path $bundledSkillsDestination 'reels-expert\SKILL.md'
    Replace-TextLiteral -Path $stagedSkill -Old 'C:/Users/Administrator/Documents/reels-expert' -New '__REELS_EXPERT_PROJECT_ROOT__'
    Replace-TextLiteral -Path $stagedSkill -Old 'C:\Users\Administrator\Documents\reels-expert' -New '__REELS_EXPERT_PROJECT_ROOT__'

    Replace-TextLiteral -Path (Join-Path $projectDestination 'AGENTS.md') -Old 'C:\Users\Administrator\.codex\skills\reels-expert' -New '%USERPROFILE%\.codex\skills\reels-expert'
    Replace-TextLiteral -Path (Join-Path $projectDestination 'README.md') -Old 'C:\Users\Administrator\Documents\reels-expert' -New '%USERPROFILE%\Documents\reels-expert'
    Replace-TextLiteral -Path (Join-Path $projectDestination 'README.md') -Old 'C:\Users\Administrator\.codex\skills\reels-expert' -New '%USERPROFILE%\.codex\skills\reels-expert'
    Replace-TextLiteral -Path (Join-Path $projectDestination 'ORCA_OPERATIONS.md') -Old 'C:\Users\Administrator\Documents\reels-expert' -New '%USERPROFILE%\Documents\reels-expert'
    Replace-TextLiteral -Path (Join-Path $projectDestination 'dashboard\README.md') -Old 'C:\Users\Administrator\Documents\reels-expert' -New '%USERPROFILE%\Documents\reels-expert'
    Replace-TextLiteral -Path (Join-Path $projectDestination 'methods\01_motion_control\HOLEAI_PORT_SPEC.md') -Old 'C:/Users/Administrator/Documents/Hole AI/main.js' -New '<local Hole AI source>/main.js'

    Replace-TextLiteral -Path (Join-Path $projectDestination 'core\browser_bridge.py') -Old 'Path(C.get("assets.holeai_dir", r"C:/Users/Administrator/Documents/Hole AI"))' -New 'Path(C.get("assets.holeai_dir", str(Path.home() / "Documents" / "Hole AI")))'
    Replace-TextLiteral -Path (Join-Path $projectDestination 'core\finish.py') -Old 'r"C:/Users/Administrator/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe/ffmpeg-8.1.1-full_build/bin/ffmpeg.exe"' -New 'str(Path.home() / "AppData" / "Local" / "Microsoft" / "WinGet" / "Packages" / "Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe" / "ffmpeg-8.1.1-full_build" / "bin" / "ffmpeg.exe")'
    Replace-TextLiteral -Path (Join-Path $projectDestination 'core\finish.py') -Old 'r"C:/Users/Administrator/Documents/Hole AI/vendor/ffmpeg/ffmpeg.exe"' -New 'str(Path.home() / "Documents" / "Hole AI" / "vendor" / "ffmpeg" / "ffmpeg.exe")'
    Replace-TextLiteral -Path (Join-Path $projectDestination 'core\finish.py') -Old 'Path(r"C:/Users/Administrator/Documents/Hole AI/assets/fonts/TikTokSans36pt-Bold.ttf")' -New '(Path.home() / "Documents" / "Hole AI" / "assets" / "fonts" / "TikTokSans36pt-Bold.ttf")'
    Replace-TextLiteral -Path (Join-Path $projectDestination 'core\finish.py') -Old 'Path(r"C:/Users/Administrator/Documents/Hole AI/assets/fonts")' -New '(Path.home() / "Documents" / "Hole AI" / "assets" / "fonts")'
    Replace-TextLiteral -Path (Join-Path $projectDestination 'test_all.py') -Old 'cands = [os.environ.get("TEST_SRC", ""), r"C:\Users\Administrator\Desktop\AI OFM\Reeleds\24.5\0524.mp4"]' -New 'cands = [os.environ.get("TEST_SRC", "")]'

    if (-not $IncludeCredentials) {
        Sanitize-Config -Path (Join-Path $projectDestination 'config.json')
    }

    foreach ($directoryName in @('competitors', 'outputs', 'state', 'uploads')) {
        $directory = Join-Path $projectDestination $directoryName
        New-Item -ItemType Directory -Force -Path $directory | Out-Null
        Write-Utf8File -Path (Join-Path $directory '.gitkeep') -Content ''
    }

    $safeGitIgnore = @'
.env
.synctoken
local.config.json
secrets/
.browser-profile/
.playwright-cli/
.venv/
__pycache__/
*.pyc
*.pyo
state/**
!state/.gitkeep
competitors/**
!competitors/.gitkeep
outputs/**
!outputs/.gitkeep
uploads/**
!uploads/.gitkeep
reports/
logs/
cache/
dist/
recovery/
tmp/
core/state/
whiteboard/node_modules/
whiteboard/dist/
'@
    Write-Utf8File -Path (Join-Path $projectDestination '.gitignore') -Content $safeGitIgnore

    $safeSetup = @'
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $projectRoot

Write-Host '== Reels Expert private setup ==' -ForegroundColor Cyan
if (-not (Test-Path '.venv')) { python -m venv .venv }
& '.\.venv\Scripts\python.exe' -m pip install --quiet --upgrade pip
& '.\.venv\Scripts\python.exe' -m pip install --quiet -r 'clients\requirements.txt'

if (-not (Test-Path '.env')) { Copy-Item -LiteralPath '.env.example' -Destination '.env' }
if (-not (Test-Path 'local.config.json')) { Copy-Item -LiteralPath 'local.config.json.example' -Destination 'local.config.json' }

if (-not (Get-Command ffmpeg -ErrorAction SilentlyContinue)) {
    Write-Host 'ffmpeg is missing. Install it with: winget install Gyan.FFmpeg' -ForegroundColor Yellow
}
if (Get-Command npm -ErrorAction SilentlyContinue) {
    if (-not (Get-Command wavespeed -ErrorAction SilentlyContinue)) { npm install -g '@wavespeed/cli' }
    if (-not (Get-Command kling -ErrorAction SilentlyContinue)) { npm install -g '@klingai/cli-global' }
} else {
    Write-Host 'Node.js/npm is missing; install it before using WaveSpeed or Kling CLI lanes.' -ForegroundColor Yellow
}

Write-Host 'Setup complete. Add only your own credentials to .env and your own paths to local.config.json.' -ForegroundColor Green
try { & '.\.venv\Scripts\python.exe' 'onboard\onboard.py' } catch { Write-Host 'Readiness check needs attention.' -ForegroundColor Yellow }
'@
    Write-Utf8File -Path (Join-Path $projectDestination 'setup.ps1') -Content $safeSetup
    if ($IncludeCredentials) {
        Replace-TextLiteral -Path (Join-Path $projectDestination 'setup.ps1') `
            -Old 'Setup complete. Add only your own credentials to .env and your own paths to local.config.json.' `
            -New 'Setup complete. Shared credentials are installed; update only machine-specific local paths if needed.'
    }

    $researchMcpLauncher = @'
@echo off
cd /d "%~dp0"
"%~dp0.venv\Scripts\python.exe" -m mcp_server.research_server
'@
    Write-Utf8File -Path (Join-Path $projectDestination 'run_reels_research_mcp.cmd') -Content $researchMcpLauncher

    $connectionInstaller = @'
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not (Get-Command codex -ErrorAction SilentlyContinue)) {
    Write-Host 'Codex CLI is unavailable. Open Codex once, then rerun this script.' -ForegroundColor Yellow
    exit 1
}

function Add-McpIfMissing {
    param(
        [Parameter(Mandatory)][string]$Name,
        [string]$Url,
        [string]$Command
    )
    & codex mcp get $Name --json *> $null
    if ($LASTEXITCODE -eq 0) {
        Write-Host "MCP already configured: $Name"
        return
    }
    if ($Url) {
        & codex mcp add $Name --url $Url
    } else {
        & codex mcp add $Name -- $Command
    }
    if ($LASTEXITCODE -ne 0) { throw "Could not register MCP: $Name" }
    Write-Host "Registered MCP: $Name" -ForegroundColor Green
}

Add-McpIfMissing -Name 'aiofm' -Url 'https://aio.fm/mcp'
Add-McpIfMissing -Name 'chatcut' -Url 'https://api.chatcut.io/api/external-mcp/mcp'
Add-McpIfMissing -Name 'zernio' -Url 'https://mcp.zernio.com/mcp'
Add-McpIfMissing -Name 'reels_research' -Command (Join-Path $projectRoot 'run_reels_research_mcp.cmd')

Write-Host ''
Write-Host 'MCP registration complete.' -ForegroundColor Cyan
Write-Host 'Authenticate the same provider accounts with:'
Write-Host '  codex mcp login aiofm'
Write-Host '  codex mcp login chatcut'
Write-Host '  codex mcp login zernio'
'@
    Write-Utf8File -Path (Join-Path $projectDestination 'CONNECT_SHARED_MCPS.ps1') -Content $connectionInstaller

    $installer = @'
param([switch]$SkipProjectSetup)
$ErrorActionPreference = 'Stop'
$bundleRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Join-Path $bundleRoot 'reels-expert'
$sourceSkills = Join-Path $bundleRoot 'skills'
$targetSkills = Join-Path $env:USERPROFILE '.codex\skills'
$timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
New-Item -ItemType Directory -Force -Path $targetSkills | Out-Null

foreach ($skillName in @('reels-expert', 'reels-batch-factory', 'kling-cli', 'chatcut-batch-editor', 'computer-use', 'playwright', 'orca-cli', 'orchestration')) {
    $source = Join-Path $sourceSkills $skillName
    $target = Join-Path $targetSkills $skillName
    if (-not (Test-Path -LiteralPath (Join-Path $source 'SKILL.md'))) { throw "Missing bundled skill: $source" }
    if (Test-Path -LiteralPath $target) {
        $backup = "$target.backup-$timestamp"
        Move-Item -LiteralPath $target -Destination $backup
        Write-Host "Backed up existing skill to $backup"
    }
    Copy-Item -LiteralPath $source -Destination $target -Recurse -Force
    Write-Host "Installed $skillName"
}

$portableProjectRoot = $projectRoot.Replace('\', '/')
$portableUserProfile = $env:USERPROFILE.Replace('\', '/')
foreach ($skillName in @('reels-expert', 'reels-batch-factory', 'kling-cli', 'chatcut-batch-editor', 'computer-use', 'playwright', 'orca-cli', 'orchestration')) {
    Get-ChildItem -Recurse -File -Force -LiteralPath (Join-Path $targetSkills $skillName) | Where-Object {
        $_.Extension.ToLowerInvariant() -in @('.cmd', '.json', '.md', '.ps1', '.py', '.toml', '.txt', '.yaml', '.yml')
    } | ForEach-Object {
        $text = Get-Content -Raw -LiteralPath $_.FullName
        if ($null -ne $text) {
            $text = $text.Replace('__REELS_EXPERT_PROJECT_ROOT__', $portableProjectRoot).Replace('__FRIEND_USERPROFILE__', $portableUserProfile)
            [IO.File]::WriteAllText($_.FullName, $text, [Text.UTF8Encoding]::new($false))
        }
    }
}

Get-ChildItem -Recurse -File -Force -LiteralPath $projectRoot | Where-Object {
    $_.Extension.ToLowerInvariant() -in @('.cmd', '.json', '.md', '.ps1', '.py', '.toml', '.txt', '.yaml', '.yml')
} | ForEach-Object {
    $text = Get-Content -Raw -LiteralPath $_.FullName
    if ($null -ne $text) {
        $text = $text.Replace('__REELS_EXPERT_PROJECT_ROOT__', $portableProjectRoot).Replace('__FRIEND_USERPROFILE__', $portableUserProfile)
        [IO.File]::WriteAllText($_.FullName, $text, [Text.UTF8Encoding]::new($false))
    }
}

if (-not $SkipProjectSetup) {
    & (Join-Path $projectRoot 'setup.ps1')
    & (Join-Path $projectRoot 'CONNECT_SHARED_MCPS.ps1')
}
Write-Host 'Restart Codex, open the bundled reels-expert folder, and ask it to read AGENTS.md and SOP.md.' -ForegroundColor Cyan
'@
    Write-Utf8File -Path (Join-Path $bundlePath 'INSTALL_FRIEND.ps1') -Content $installer

    $credentialInstallNote = if ($IncludeCredentials) {
        'This in-house package includes the shared API keys, sync token, local configuration and VPS SSH key. Keep them in place.'
    } else {
        'This portable package excludes credentials. Add only the recipient''s own keys and logins.'
    }
    $credentialContentsNote = if ($IncludeCredentials) {
        'The in-house build includes shared API keys, sync configuration, scraper cookie files, and the VPS SSH key; shared live state remains on the VPS.'
    } else {
        'The clean build excludes API keys, sync tokens, local configuration, scraper cookies, and VPS SSH keys; shared live state remains on the VPS.'
    }
    $credentialSetupNote = if ($IncludeCredentials) {
        '5. Keep the bundled shared credentials in place. Add machine-specific paths only if her PC uses different local folders.'
    } else {
        '5. Create the local configuration during onboarding and add authorized credentials through a secure channel; do not paste them into Codex chat.'
    }
    $providerSetupNote = if ($IncludeCredentials) {
        '7. Kie, WaveSpeed, and the VPS use the bundled shared API credentials and SSH key. Kie is integrated directly in Reels Expert, so a separate Kie MCP is not required.'
    } else {
        '7. Configure authorized Kie, WaveSpeed, and VPS credentials locally. Kie is integrated directly in Reels Expert, so a separate Kie MCP is not required.'
    }
    $connectionNote = if ($IncludeCredentials) {
        'connects to the shared provider accounts and VPS after the required local clients are installed.'
    } else {
        'can connect to the authorized provider accounts and VPS after local credentials and required clients are configured.'
    }
    $startHere = @"
# Reels Expert clean in-house project

Built: $stamp

This package contains the current Reels Expert source, prompts, operating manuals,
research method, dashboard source, and every custom Codex skill installed for this workflow:
reels-expert, reels-batch-factory, kling-cli, chatcut-batch-editor, computer-use,
playwright, orca-cli, and orchestration.

$credentialInstallNote

It contains no Codex or ChatGPT conversations, thread databases, archived sessions, or chat exports.
It excludes the full browser profile, model identity assets, private captures, generated media,
competitor downloads, and local live-state snapshots. $credentialContentsNote

## Install

1. Extract the entire ZIP to a writable folder. Do not run the installer from inside the ZIP preview.
2. Run:

   powershell -ExecutionPolicy Bypass -File .\INSTALL_FRIEND.ps1

3. Restart Codex and open the extracted reels-expert folder.
4. Ask Codex: Use the reels-expert skill. Read AGENTS.md and SOP.md, then run the free health checks.
$credentialSetupNote
6. The installer registers aio.fm, ChatCut, Zernio, and the local Reels Research MCP. Authenticate the
   same provider accounts when prompted, or run codex mcp login aiofm, codex mcp login chatcut,
   and codex mcp login zernio afterward.
$providerSetupNote
8. Kling uses browser OAuth. Run kling login once and sign into the same shared Kling account.
9. Run python -m unittest discover -s tests -p 'test_*.py' before paid generation.

Paid generation and live social actions require the recipient's explicit approval. The in-house build
$connectionNote
"@
    Write-Utf8File -Path (Join-Path $bundlePath 'START-HERE.md') -Content $startHere

    $projectContext = @"
# Reels Expert operating context

This file is the conversation-free bootstrap for a fresh Codex project. The detailed source of truth
is reels-expert/AGENTS.md followed by reels-expert/SOP.md. Use the installed reels-expert skill
for production, research, tests, Storyboards, WAN, Seedance, Kling Motion Control, SCAIL, and Carousel work.

## Deterministic OFM rules

- Each account is its own funnel and keeps its test evidence isolated.
- Account Qualification and Stage A use 100% direct, source-linked market recreations.
- A qualification or Stage A matrix is three distinct ECs with three edited RVs per EC.
- Generate one master for each EC; RVs vary captions, opening text, crop, or a restrained punch-in.
- Stage B allows faithful adaptations, evidence-linked remixes, and new concepts built from mapped market
  and owned-winning DNA. A scored B_PASS unlocks the continuing EC Factory.
- C1 and C2 are optional lanes. There is no Confirmation stage.
- Missing or immature evidence remains UNSCORED. Equal-age reads and raw numerator/denominator evidence
  control decisions; visible percentages alone never advance a stage.

## Video routing

- WAN 3.0 through Kie: default for most straightforward 1:1 character, outfit, or background copies.
- Kling 3.0 Pro Motion Control: talking-head copies.
- AIO SCAIL-2: dance, choreography, and movement-only copies.
- Seedance 2.0 through Kie: complicated action, long narrative, multiple characters, or difficult blocking.
  Storyboard is its default method.
- WAN and Seedance choose video input per Reel. Use it when exact motion, camera, and timing justify the
  input-duration charge; otherwise use the approved reference images, clean first frame, or Storyboard.
- Reels are 9:16. Seedance and WAN default to 720p; Kling defaults to 1080p and Motion Control inherits
  the source aspect ratio.

## Storyboards and identity

- Resolve and QA a matching background or clean plate before Storyboard generation.
- Build fresh Storyboards from the approved identity and body references; never use an old Storyboard as
  an identity reference for a new one.
- Source-derived Storyboards use eight ordered panels and exactly two distinct identity views.
- Seedance receives the approved Storyboard plus the identity references. WAN continuous-copy jobs default
  to face, body, and one clean opening frame; submit a Storyboard to WAN only when cuts are intentional.

## Reels versus Carousels

- Reels and Carousels have independent Cluster taxonomies, tests, stages, evidence, and production progress.
- New scraped media enters its matching Uncategorized queue until analyzed and assigned.
- Carousel progression is Baseline -> Stage A -> Stage B -> Production and may run alongside Reels.
- Carousel assets default to 3:4, 2K images; Reels remain 9:16.

## Research and creative evidence

- A market EC is authored sequentially in its own review document after watching the complete source,
  extracting distributed frames, capturing the full timestamped transcript, and mapping H/S/T/A/Q/P.
- Dialogue must inherit observed market cadence and vocabulary from cited transcript evidence. Do not
  mass-draft shallow ECs or invent source lineage.
- Strategy Cluster means Context x Core Tension. Format remains delivery grammar and is never a synonym.

## Access and safety

- This in-house build carries the shared API credentials, sync token, local configuration, scraper cookies,
  and VPS key. It contains no conversations or Codex thread/session databases.
- AIO.fm, ChatCut, Zernio, and Reels Research are registered by CONNECT_SHARED_MCPS.ps1. Provider OAuth
  may still require a one-time login on a different machine because browser OAuth sessions are device-bound.
- Kie is called directly by Reels Expert from the shared API configuration. WaveSpeed and Kling use their
  installed CLIs; Kling requires browser OAuth once on a new machine.
- Paid generation and live social actions still require approval of the exact plan unless a matching saved
  automation rule already authorizes that action.
"@
    Write-Utf8File -Path (Join-Path $bundlePath 'PROJECT-CONTEXT.md') -Content $projectContext

    $credentialManifest = if ($IncludeCredentials) {
        "- Shared .env API credentials, sync token, local configuration and VPS SSH key"
    } else {
        "- No credentials or private connection material"
    }
    $manifest = @"
REELS EXPERT CLEAN IN-HOUSE PROJECT
Built: $stamp

Included:
- Portable Reels Expert project source, dashboard source, prompts, knowledge, methods, schemas, and tests
- All current custom workflow skills: reels-expert, reels-batch-factory, kling-cli,
  chatcut-batch-editor, computer-use, playwright, orca-cli, and orchestration
- Current competitor Positioning and ICP research architecture
- Safe first-time setup and skill installer
$credentialManifest

Excluded:
- Codex and ChatGPT conversations, session databases, archived threads, and chat exports
- Full browser profiles
- Model identity assets, generated media, private captures, uploads, and competitor downloads
- Live state snapshots, account metrics, research evidence cache, and Sheet identifiers
- Claude-specific files and historical Claude memory

Live intelligence note:
The methodology and operating intelligence are included. The operator's live research database and
Google Sheet are not included because they are separate data-access decisions.
"@
    Write-Utf8File -Path (Join-Path $bundlePath 'PACKAGE-MANIFEST.txt') -Content $manifest

    $validator = Join-Path $env:USERPROFILE '.codex\skills\.system\skill-creator\scripts\quick_validate.py'
    if (Test-Path -LiteralPath $validator) {
        foreach ($skillName in $skillNames) {
            & python -X utf8 $validator (Join-Path $bundledSkillsDestination $skillName)
            if ($LASTEXITCODE -ne 0) { throw "Bundled $skillName skill validation failed." }
        }
    }

    $pythonFiles = Get-ChildItem -Recurse -File -LiteralPath $projectDestination -Filter '*.py'
    foreach ($file in $pythonFiles) {
        & python -c "import ast,pathlib,sys; ast.parse(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8-sig'), filename=sys.argv[1])" $file.FullName
        if ($LASTEXITCODE -ne 0) { throw "Python syntax validation failed: $($file.FullName)" }
    }

    $forbiddenPathPatterns = @(
        '(^|/)(state|competitors|outputs|uploads|reports|logs|recovery|node_modules|\.browser-profile|\.playwright-cli)($|/)',
        '(^|/).*claude.*($|/)'
    )
    if (-not $IncludeCredentials) {
        $forbiddenPathPatterns += '(^|/)(\.env|\.synctoken|local\.config\.json|secrets)($|/)'
    }
    $relativeFiles = Get-ChildItem -Recurse -File -Force -LiteralPath $bundlePath | ForEach-Object {
        $_.FullName.Substring($bundlePath.TrimEnd('\').Length).TrimStart('\').Replace('\', '/')
    }
    foreach ($relativeFile in $relativeFiles) {
        foreach ($pattern in $forbiddenPathPatterns) {
            if ($relativeFile -match $pattern -and $relativeFile -notmatch '\.env\.example$' -and $relativeFile -notmatch 'local\.config\.json\.example$' -and $relativeFile -notmatch '/(state|competitors|outputs|uploads)/\.gitkeep$') {
                throw "Forbidden path in package: $relativeFile"
            }
        }
    }

    $contentPatterns = @('C:[/\\]Users[/\\]Administrator', '(sessionid|ds_user_id|csrftoken)=')
    if (-not $IncludeCredentials) {
        $contentPatterns += @(
            '194\.233\.80\.34',
            'BEGIN (RSA |OPENSSH |EC )?PRIVATE KEY',
            '(?m)^(WAVESPEED_API_KEY|GEMINI_API_KEY|OPENAI_API_KEY)\s*=\s*\S+'
        )
    }
    $textExtensions = @('.cmd', '.css', '.html', '.js', '.json', '.jsonl', '.md', '.mjs', '.ps1', '.py', '.svg', '.toml', '.ts', '.tsx', '.txt', '.yaml', '.yml')
    $textFiles = Get-ChildItem -Recurse -File -Force -LiteralPath $bundlePath | Where-Object {
        $textExtensions -contains $_.Extension.ToLowerInvariant() -and $_.Length -lt 10MB
    }
    foreach ($pattern in $contentPatterns) {
        $hits = $textFiles | Select-String -Pattern $pattern -ErrorAction SilentlyContinue
        if ($hits) {
            $hitPaths = ($hits | Select-Object -ExpandProperty Path -Unique) -join ', '
            throw "Sensitive or non-portable content matched '$pattern': $hitPaths"
        }
    }

    if (Test-Path -LiteralPath $archivePath) { Remove-Item -LiteralPath $archivePath -Force }
    if (Test-Path -LiteralPath $hashPath) { Remove-Item -LiteralPath $hashPath -Force }
    Compress-Archive -LiteralPath $bundlePath -DestinationPath $archivePath -CompressionLevel Optimal
    $hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $archivePath).Hash
    Write-Utf8File -Path $hashPath -Content "$hash  $([IO.Path]::GetFileName($archivePath))"

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $zip = [IO.Compression.ZipFile]::OpenRead($archivePath)
    try {
        $entryCount = $zip.Entries.Count
        $archiveBytes = (Get-Item -LiteralPath $archivePath).Length
        Write-Host "Created: $archivePath" -ForegroundColor Green
        Write-Host "SHA256: $hash"
        Write-Host "Entries: $entryCount | Bytes: $archiveBytes"
    } finally {
        $zip.Dispose()
    }
} finally {
    if (Test-Path -LiteralPath $stagePath) {
        $resolvedStage = [IO.Path]::GetFullPath($stagePath)
        if (-not $resolvedStage.StartsWith($tempRootPath, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to remove unexpected staging path: $resolvedStage"
        }
        Remove-Item -Recurse -Force -LiteralPath $resolvedStage
    }
}
