$ErrorActionPreference = 'Stop'
$root = (Resolve-Path $PSScriptRoot).Path
$docker = Get-Command docker.exe -ErrorAction SilentlyContinue
if (-not $docker) { throw 'Docker Desktop is not installed or docker.exe is not on PATH.' }
$profileArgs = if ((Test-Path (Join-Path $root '.with-ollama')) -or $env:TEMPERA_WITH_OLLAMA -eq '1') { @('--profile', 'ollama') } else { @() }
& $docker.Source compose --project-directory $root @profileArgs -f (Join-Path $root 'compose.yaml') down
if ($LASTEXITCODE -ne 0) { throw 'Tempera services failed to stop.' }
