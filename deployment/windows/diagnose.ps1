$ErrorActionPreference = 'Continue'
$root = (Resolve-Path $PSScriptRoot).Path
Write-Host "Tempera path: $root"
$docker = Get-Command docker.exe -ErrorAction SilentlyContinue
if (-not $docker) { Write-Host 'Docker: NOT FOUND'; exit 1 }
& $docker.Source version --format '{{.Server.Os}}/{{.Server.Arch}} {{.Server.Version}}'
& $docker.Source compose --project-directory $root -f (Join-Path $root 'compose.yaml') ps
& $docker.Source compose --project-directory $root -f (Join-Path $root 'compose.yaml') logs --tail 100 console gateway-controller
