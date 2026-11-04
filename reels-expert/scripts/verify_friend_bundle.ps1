param(
    [string]$ArchivePath = '',
    [switch]$IncludeCredentials
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$defaultPrefix = if ($IncludeCredentials) { 'reels-expert-inhouse-' } else { 'reels-expert-friend-' }
if (-not $ArchivePath) {
    $ArchivePath = Join-Path (Split-Path -Parent $PSScriptRoot) ("dist\$defaultPrefix" + (Get-Date -Format 'yyyy-MM-dd') + '.zip')
}
$archiveFullPath = [IO.Path]::GetFullPath($ArchivePath)
$tempBasePath = [IO.Path]::GetFullPath([IO.Path]::GetTempPath())
$testRootPath = [IO.Path]::GetFullPath((Join-Path $tempBasePath ("reels-expert-install-test-" + [guid]::NewGuid().ToString('N'))))

if (-not $testRootPath.StartsWith($tempBasePath, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to use unexpected test path: $testRootPath"
}

try {
    New-Item -ItemType Directory -Force -Path $testRootPath | Out-Null
    Expand-Archive -LiteralPath $archiveFullPath -DestinationPath $testRootPath

    $bundlePath = Join-Path $testRootPath 'reels-expert-friend-bundle'
    $fakeProfilePath = Join-Path $testRootPath 'friend-profile'
    $installerPath = Join-Path $bundlePath 'INSTALL_FRIEND.ps1'
    $setupPath = Join-Path $bundlePath 'reels-expert\setup.ps1'
    $connectionsPath = Join-Path $bundlePath 'reels-expert\CONNECT_SHARED_MCPS.ps1'
    New-Item -ItemType Directory -Force -Path $fakeProfilePath | Out-Null

    [void][scriptblock]::Create((Get-Content -Raw -LiteralPath $installerPath))
    [void][scriptblock]::Create((Get-Content -Raw -LiteralPath $setupPath))
    [void][scriptblock]::Create((Get-Content -Raw -LiteralPath $connectionsPath))

    $originalUserProfile = $env:USERPROFILE
    try {
        $env:USERPROFILE = $fakeProfilePath
        & $installerPath -SkipProjectSetup
    } finally {
        $env:USERPROFILE = $originalUserProfile
    }

    $validatorPath = Join-Path $originalUserProfile '.codex\skills\.system\skill-creator\scripts\quick_validate.py'
    $skillNames = @(
        'reels-expert', 'reels-batch-factory', 'kling-cli', 'chatcut-batch-editor',
        'computer-use', 'playwright', 'orca-cli', 'orchestration'
    )
    foreach ($skillName in $skillNames) {
        $installedSkill = Join-Path $fakeProfilePath ".codex\skills\$skillName"
        & python -X utf8 $validatorPath $installedSkill
        if ($LASTEXITCODE -ne 0) { throw "Installed $skillName skill validation failed." }
    }

    $installedReelsSkill = Join-Path $fakeProfilePath '.codex\skills\reels-expert'
    $installedSkillText = Get-Content -Raw -LiteralPath (Join-Path $installedReelsSkill 'SKILL.md')
    if ($installedSkillText -match '__REELS_EXPERT_PROJECT_ROOT__|__FRIEND_USERPROFILE__') {
        throw 'The installer left an unresolved portability token.'
    }

    $archiveHash = (Get-FileHash -Algorithm SHA256 -LiteralPath $archiveFullPath).Hash
    $hashRecord = (Get-Content -Raw -LiteralPath ($archiveFullPath + '.sha256.txt')).Trim()
    if (-not $hashRecord.StartsWith($archiveHash, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The SHA-256 sidecar does not match the archive.'
    }

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $archive = [IO.Compression.ZipFile]::OpenRead($archiveFullPath)
    try {
        $entryNames = @($archive.Entries.FullName | ForEach-Object { $_.Replace('\', '/') })
        $badEntries = $entryNames | Where-Object {
            ((-not $IncludeCredentials) -and $_ -match '(^|/)(\.env|\.synctoken|local\.config\.json|secrets)(/|$)') -or
            $_ -match '(^|/)(recovery|node_modules)(/|$)' -or
            $_ -match '(?i)(^|/)(sessions?|archived_sessions|thread_history[^/]*|history\.jsonl)(/|$)' -or
            $_ -match '(?i)(conversation|chat[_-]?history)' -or
            ($_ -match '(^|/)(state|competitors|outputs|uploads)(/|$)' -and $_ -notmatch '\.gitkeep$')
        }
        if ($badEntries) { throw "Forbidden archive entries: $($badEntries -join ', ')" }
        if ($IncludeCredentials) {
            $required = @(
                'reels-expert-friend-bundle/reels-expert/.env',
                'reels-expert-friend-bundle/reels-expert/.synctoken',
                'reels-expert-friend-bundle/reels-expert/local.config.json'
            )
            foreach ($name in $required) {
                if ($entryNames -notcontains $name) { throw "Missing in-house credential file: $name" }
            }
            if (-not ($entryNames | Where-Object { $_ -like 'reels-expert-friend-bundle/reels-expert/secrets/*' })) {
                throw 'Missing in-house secrets directory.'
            }
        }
        Write-Host "Archive entries: $($archive.Entries.Count)"
    } finally {
        $archive.Dispose()
    }

    Write-Host 'Install simulation: PASS' -ForegroundColor Green
    Write-Host 'Skill validation: PASS' -ForegroundColor Green
    Write-Host 'PowerShell syntax: PASS' -ForegroundColor Green
    Write-Host "SHA256: $archiveHash"
    Write-Host "Bytes: $((Get-Item -LiteralPath $archiveFullPath).Length)"
} finally {
    if (Test-Path -LiteralPath $testRootPath) {
        $resolvedTestRoot = [IO.Path]::GetFullPath($testRootPath)
        if (-not $resolvedTestRoot.StartsWith($tempBasePath, [StringComparison]::OrdinalIgnoreCase)) {
            throw "Refusing to remove unexpected test path: $resolvedTestRoot"
        }
        Remove-Item -Recurse -Force -LiteralPath $resolvedTestRoot
    }
}
