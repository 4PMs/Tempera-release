$ErrorActionPreference = 'Stop'
$root = (Resolve-Path $PSScriptRoot).Path
$docker = Get-Command docker.exe -ErrorAction SilentlyContinue
if (-not $docker) { throw 'Docker Desktop is not installed or docker.exe is not on PATH.' }
& $docker.Source compose --project-directory $root -f (Join-Path $root 'compose.yaml') up -d --wait --wait-timeout 90
if ($LASTEXITCODE -ne 0) { throw 'Tempera services failed to start. Run diagnose.ps1 for details.' }
$port = if ($env:TEMPERA_PORT) { $env:TEMPERA_PORT } else { '8080' }
Start-Process "http://127.0.0.1:$port/start"
