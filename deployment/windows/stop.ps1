$ErrorActionPreference = 'Stop'
$root = (Resolve-Path $PSScriptRoot).Path
$docker = Get-Command docker.exe -ErrorAction SilentlyContinue
if (-not $docker) { throw 'Docker Desktop is not installed or docker.exe is not on PATH.' }
& $docker.Source compose --project-directory $root -f (Join-Path $root 'compose.yaml') down
if ($LASTEXITCODE -ne 0) { throw 'Tempera services failed to stop.' }
