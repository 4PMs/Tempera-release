param(
    [switch]$Stop,
    [ValidateRange(1, 65535)][int]$Port = 5173
)
$ErrorActionPreference = 'Stop'
$product = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
# deployment/docker/compose.yaml declares TEMPERA_TOOL_RUNNER_TOKEN with `:?`, so every
# compose command in this project fails while it is missing - including `build console`.
# Ensure .env carries a generated value instead of reproducing that failure here.
& (Join-Path $PSScriptRoot 'init-env.ps1')
$docker = Get-Command docker.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
if ($docker) {
    $cli = $docker.Source
} else {
    $cli = @(
        (Join-Path $env:LOCALAPPDATA 'Programs/DockerDesktop/resources/bin/docker.exe')
        (Join-Path $env:ProgramFiles 'Docker/Docker/resources/bin/docker.exe')
    ) | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
    if (-not $cli) { throw 'Docker Desktop CLI is required.' }
}
$compose = @('compose', '--project-directory', $product, '-p', 'tempera-console-dev',
    '-f', (Join-Path $product 'compose.yaml'))
$previousPort = $env:TEMPERA_PORT
$previousBind = $env:TEMPERA_BIND_ADDR
try {
    $env:TEMPERA_PORT = [string]$Port
    $env:TEMPERA_BIND_ADDR = '127.0.0.1'
    if ($Stop) {
        & $cli @compose stop console
        if ($LASTEXITCODE -ne 0) { throw 'Console stop failed.' }
        return
    }
    & $cli @compose up -d --no-build --pull never --wait --wait-timeout 90 console
    if ($LASTEXITCODE -ne 0) {
        throw 'Console startup failed. Run docker compose build console first, then check Docker Desktop and the selected port.'
    }
    Write-Host "Tempera Console: http://127.0.0.1:$Port/"
} finally {
    $env:TEMPERA_PORT = $previousPort
    $env:TEMPERA_BIND_ADDR = $previousBind
}
