[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$InputDirectory,
    [string]$ThumbnailPath,
    [string]$GitHubRepository = 'sakshatshetty/RitzzStudio'
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $InputDirectory -PathType Container)) {
    throw "Claude video input folder does not exist: $InputDirectory"
}

$textFiles = @(
    Get-ChildItem -LiteralPath $InputDirectory -File |
        Where-Object { $_.Extension -ieq '.txt' }
)
$videoFiles = @(
    Get-ChildItem -LiteralPath $InputDirectory -File |
        Where-Object { $_.Extension -ieq '.mp4' }
)
if ($textFiles.Count -ne 1) {
    throw "Expected exactly one Flow-ready .txt file; found $($textFiles.Count)."
}
if ($videoFiles.Count -ne 1) {
    throw "Expected exactly one .mp4 video; found $($videoFiles.Count)."
}
if ($textFiles[0].Length -eq 0 -or $videoFiles[0].Length -eq 0) {
    throw 'The Flow-ready text and MP4 files must not be empty.'
}

if ([string]::IsNullOrWhiteSpace($ThumbnailPath)) {
    $ThumbnailPath = Join-Path $InputDirectory 'thumbnail.png'
}
if (-not (Test-Path -LiteralPath $ThumbnailPath -PathType Leaf)) {
    throw "thumbnail.png was not found: $ThumbnailPath"
}
if ((Get-Item -LiteralPath $ThumbnailPath).Length -eq 0) {
    throw 'thumbnail.png must not be empty.'
}

$utf8Strict = New-Object System.Text.UTF8Encoding($false, $true)
$text = [System.IO.File]::ReadAllText($textFiles[0].FullName, $utf8Strict)
$lines = $text -split "\r?\n"
$sections = @{}
$currentSection = $null
foreach ($line in $lines) {
    if ($line -match '^\s*#\s*(Project ID|Title|Word|Expected minutes|Script|Description|Tags|Sources|Storyboard)\s*$') {
        $currentSection = $Matches[1].ToLowerInvariant()
        if ($sections.ContainsKey($currentSection)) {
            throw "The Flow-ready text repeats the '#$($Matches[1])' section."
        }
        $sections[$currentSection] = New-Object 'System.Collections.Generic.List[string]'
        continue
    }
    if ($null -ne $currentSection) {
        $sections[$currentSection].Add($line)
    }
}
foreach ($requiredSection in @('project id', 'title', 'description', 'tags')) {
    if (
        -not $sections.ContainsKey($requiredSection) -or
        [string]::IsNullOrWhiteSpace(($sections[$requiredSection] -join "`n"))
    ) {
        throw "The Flow-ready text is missing a non-empty '#$requiredSection' section."
    }
}

$projectId = ($sections['project id'] -join "`n").Trim()
if ($projectId -notmatch '^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$') {
    throw 'The #Project ID value must contain 1-80 letters, numbers, underscores, or hyphens.'
}
$title = ($sections['title'] -join "`n").Trim()

$ghCommand = Get-Command gh -ErrorAction SilentlyContinue
if ($null -eq $ghCommand) {
    throw 'GitHub CLI (gh) was not found on PATH.'
}
& $ghCommand.Source auth status --hostname github.com
if ($LASTEXITCODE -ne 0) {
    throw 'GitHub CLI authentication failed. Run gh auth login, then retry.'
}

$releaseJson = & $ghCommand.Source release list `
    --repo $GitHubRepository `
    --limit 1000 `
    --json tagName
if ($LASTEXITCODE -ne 0) {
    throw "Could not check existing releases for $GitHubRepository."
}
$releaseList = @()
if (-not [string]::IsNullOrWhiteSpace(($releaseJson -join ''))) {
    $releaseList = @($releaseJson -join "`n" | ConvertFrom-Json)
}
if ($releaseList | Where-Object { $_.tagName -ceq $projectId }) {
    throw "A GitHub release with tag '$projectId' already exists; no release was changed."
}

$assetArguments = @(
    "$($videoFiles[0].FullName)#Video.mp4"
    "$($textFiles[0].FullName)#Flow_Ready.txt"
    "$ThumbnailPath#thumbnail.png"
)
& $ghCommand.Source release create `
    $projectId `
    $assetArguments `
    --repo $GitHubRepository `
    --title "Claude Video: $title" `
    --notes "Flow-ready YouTube metadata, final MP4, and thumbnail for project $projectId."
if ($LASTEXITCODE -ne 0) {
    throw "GitHub release creation or asset upload failed for tag '$projectId'."
}

Write-Host "Release created: https://github.com/$GitHubRepository/releases/tag/$projectId" -ForegroundColor Green
Write-Host "Assets: Video.mp4, Flow_Ready.txt, and thumbnail.png"
Write-Host "Next: run the Ritzz_Upload_Manually_Edited_Video workflow for release '$projectId' and approve the private upload."
