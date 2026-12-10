[CmdletBinding()]
param([switch]$MobileLab)

$ErrorActionPreference = 'Stop'
$scriptRoot = (Resolve-Path $PSScriptRoot).Path
$root = if (Test-Path (Join-Path $scriptRoot 'compose.yaml')) {
    $scriptRoot
} else {
    (Resolve-Path (Join-Path $scriptRoot '..\..')).Path
}
$projectFile = Join-Path $root 'tempera-project.txt'
if (-not $env:TEMPERA_COMPOSE_PROJECT -and (Test-Path -LiteralPath $projectFile)) {
    $env:TEMPERA_COMPOSE_PROJECT = (Get-Content -LiteralPath $projectFile -Raw).Trim()
}
$portFile = Join-Path $root 'tempera-port.txt'
if (-not $env:TEMPERA_PORT -and (Test-Path -LiteralPath $portFile)) {
    $env:TEMPERA_PORT = (Get-Content -LiteralPath $portFile -Raw).Trim()
}
$docker = Get-Command docker.exe -ErrorAction SilentlyContinue
if (-not $docker) { throw 'Docker Desktop is not installed or docker.exe is not on PATH.' }
if ($MobileLab) {
    & (Join-Path $scriptRoot 'initialize-mobile-lab.ps1') -DownloadTrainingApk
    if ($LASTEXITCODE -ne 0) { throw 'Tempera mobile lab setup failed.' }
    $env:TEMPERA_MOBILE_ENROLLMENTS_FILE = Join-Path $scriptRoot 'mobile-enrollments.json'
}
# A fresh control token for this start. It is passed to the Console and redeemed once by the browser.
$bytes = New-Object byte[] 24
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$env:TEMPERA_CONTROL_TOKEN = [Convert]::ToBase64String($bytes).Replace('+','-').Replace('/','_').TrimEnd('=')
$env:TEMPERA_TOOL_RUNNER_TOKEN = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
$project = if ($env:TEMPERA_COMPOSE_PROJECT) { $env:TEMPERA_COMPOSE_PROJECT } else { '' }
$composeArgs = @('compose', '--project-directory', $root)
if ($project) { $composeArgs += @('-p', $project) }
$composeArgs += @('-f', (Join-Path $root 'compose.yaml'), 'up', '-d', '--no-build', '--pull', 'never', '--wait', '--wait-timeout', '90')
& $docker.Source @composeArgs
if ($LASTEXITCODE -ne 0) { throw 'Tempera services failed to start. Run diagnose.ps1 for details.' }
$port = if ($env:TEMPERA_PORT) { $env:TEMPERA_PORT } else { '8080' }
if ($env:TEMPERA_START_NO_BROWSER -ne '1') {
    Start-Process "http://127.0.0.1:$port/start?control=$($env:TEMPERA_CONTROL_TOKEN)"
}
