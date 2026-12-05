[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$InputDirectory = 'D:\AIStudio\Projects\Ritzz\Default\Ritzz_4_Master_Prompts\temp',
    [string]$GitHubRepository = 'sakshatshetty/RitzzStudio'
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $InputDirectory -PathType Container)) {
    throw "Input folder does not exist: $InputDirectory"
}
$textFiles = @(Get-ChildItem -LiteralPath $InputDirectory -File | Where-Object { $_.Extension -ieq '.txt' })
if ($textFiles.Count -ne 1) {
    throw "Expected exactly one Flow-ready .txt file in '$InputDirectory'; found $($textFiles.Count)."
}
if ($textFiles[0].Length -eq 0) { throw 'The Flow-ready text file must not be empty.' }

$utf8Strict = New-Object System.Text.UTF8Encoding($false, $true)
$text = [System.IO.File]::ReadAllText($textFiles[0].FullName, $utf8Strict)
$sections = @{}
$current = $null
foreach ($line in ($text -split "\r?\n")) {
    if ($line -match '^\s*#\s*(Project ID|Title|Word|Expected minutes|Script|Description|Tags|Sources|Storyboard)\s*$') {
        $current = $Matches[1].ToLowerInvariant()
        if ($sections.ContainsKey($current)) { throw "The Flow-ready text repeats the '#$($Matches[1])' section." }
        $sections[$current] = New-Object 'System.Collections.Generic.List[string]'
        continue
    }
    if ($null -ne $current) { $sections[$current].Add($line) }
}
foreach ($name in @('project id', 'title', 'word', 'expected minutes', 'script')) {
    if (-not $sections.ContainsKey($name) -or [string]::IsNullOrWhiteSpace(($sections[$name] -join "`n"))) {
        throw "The Flow-ready text is missing a non-empty '#$name' section."
    }
}
$projectId = ($sections['project id'] -join "`n").Trim()
if ($projectId -notmatch '^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$') {
    throw 'The #Project ID value must contain 1-80 letters, numbers, underscores, or hyphens.'
}
$title = ($sections['title'] -join "`n").Trim()
$scriptText = ($sections['script'] -join "`n").Trim()
$words = [regex]::Matches($scriptText, '\S+').Count
$claimed = ($sections['word'] -join "`n").Trim()
if ($claimed -notmatch '^\d+$' -or [int]$claimed -ne $words) {
    throw "Word count mismatch: header says '$claimed'; script contains $words."
}

$gh = Get-Command gh -ErrorAction SilentlyContinue
if ($null -eq $gh) { throw 'GitHub CLI (gh) was not found on PATH.' }
& $gh.Source auth status --hostname github.com
if ($LASTEXITCODE -ne 0) { throw 'GitHub CLI authentication failed. Run gh auth login, then retry.' }

$tag = "$projectId-narration"
$releaseJson = & $gh.Source release list --repo $GitHubRepository --limit 1000 --json tagName
if ($LASTEXITCODE -ne 0) { throw "Could not check existing releases for $GitHubRepository." }
$releaseList = @()
if (-not [string]::IsNullOrWhiteSpace(($releaseJson -join ''))) { $releaseList = @($releaseJson -join "`n" | ConvertFrom-Json) }
if ($releaseList | Where-Object { $_.tagName -ceq $tag }) {
    throw "A GitHub release with tag '$tag' already exists; no release was changed."
}

& $gh.Source release create $tag "$($textFiles[0].FullName)#Flow_Ready.txt" `
    --repo $GitHubRepository `
    --title "Narration: $title" `
    --notes "Flow-ready text for narration audio of project $projectId."
if ($LASTEXITCODE -ne 0) { throw "GitHub release creation or asset upload failed for tag '$tag'." }

Write-Host "Release created: https://github.com/$GitHubRepository/releases/tag/$tag" -ForegroundColor Green
Write-Host "Script: $words words."
Write-Host "Next: run the 'RITZZ Narration Audio' workflow, enter release tag '$tag', pick a voice, then download the narration artifact."
