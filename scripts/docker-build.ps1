<#
.SYNOPSIS
  Build the Tempera Console image without piling up tags and build cache.

.DESCRIPTION
  Evaluation builds reuse ONE moving tag (tempera-console:eval) instead of a new
  eval-<commit> tag per build. Release builds pass -Tag explicitly (the tag that
  deployment/docker/compose*.yaml references) and are never pruned here.

  After the build, it removes only what nothing uses:
    - tempera-console:eval-*, e2e-* and validation-* tags that no
      container (running or stopped) references
    - dangling images
    - build cache older than -CacheHours (default 24h)
  Volumes, containers and release tags are never touched.

.EXAMPLE
  scripts\docker-build.ps1                          # eval build -> tempera-console:eval
  scripts\docker-build.ps1 -Tag 20261203.1-name     # release build
  scripts\docker-build.ps1 -PruneOnly               # clean up only, no build
  scripts\docker-build.ps1 -PruneOnly -DryRun       # show what would be removed
#>
param(
    [string]$Tag = "eval",
    [switch]$PruneOnly,
    [switch]$DryRun,
    [int]$CacheHours = 24
)

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$image = "tempera-console"

if (-not $PruneOnly) {
    Push-Location $repo
    try {
        docker build -f deployment/docker/Dockerfile -t "${image}:${Tag}" .
        if ($LASTEXITCODE -ne 0) { throw "docker build failed" }
    } finally { Pop-Location }
}

# Image IDs that any container still references (running or stopped).
$inUse = @{}
foreach ($cid in (docker ps -a -q)) {
    $imageId = docker inspect --format '{{.Image}}' $cid
    if ($imageId) { $inUse[$imageId] = $true }
}

$stale = @()
foreach ($line in (docker images $image --format '{{.Repository}}:{{.Tag}} {{.ID}}')) {
    $ref, $short = $line -split ' '
    $tag = $ref.Substring($image.Length + 1)
    if ($tag -notmatch '^(eval-|e2e-|validation-)') { continue }
    $full = docker image inspect --format '{{.Id}}' $ref
    if (-not $inUse[$full]) { $stale += $ref }
}

if ($stale.Count -gt 0) {
    Write-Host "Stale tags (no container uses them): $($stale -join ', ')"
    if (-not $DryRun) { docker rmi @stale | Out-Null }
}
if (-not $DryRun) {
    docker image prune -f | Out-Null
    docker builder prune -f --filter "until=${CacheHours}h" | Out-Null
}
docker system df
