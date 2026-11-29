param([switch]$Stop)
$ErrorActionPreference = 'Stop'
$product = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$frontend = Join-Path (Split-Path $product) 'Tempera_proxmox_server/console/frontend'
if (-not $Stop -and -not (Test-Path (Join-Path $frontend 'node_modules/vite/package.json'))) {
    throw "Install the frontend dependencies with npm ci in $frontend"
}
$uiScript = Join-Path $PSScriptRoot 'dev-ui.mjs'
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
$compose = @('--host', 'npipe:////./pipe/dockerDesktopLinuxEngine', 'compose',
    '--project-directory', $product, '-p', 'tempera-console-dev',
    '-f', (Join-Path $product 'deployment/docker/compose.yaml'),
    '-f', (Join-Path $product 'deployment/docker/compose.dev.yaml'))
$previousPort = $env:TEMPERA_PORT
try {
    $env:TEMPERA_PORT = '8081'
    if ($Stop) {
        $instances = Get-CimInstance Win32_Process -Filter "Name = 'node.exe'" |
            Where-Object { $_.CommandLine -and $_.CommandLine.Contains($uiScript) }
        foreach ($instance in $instances) { Stop-Process -Id $instance.ProcessId }
        & $cli @compose stop
        if ($LASTEXITCODE -ne 0) { throw 'Dev API stop failed.' }
        return
    }
    $node = (Get-Command node.exe -CommandType Application | Select-Object -First 1).Source
    if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains 5173) {
        throw 'Port 5173 is already in use. If the dev UI is running, open http://127.0.0.1:5173/'
    }
    & $cli @compose up -d --no-build --pull never --wait --wait-timeout 90
    if ($LASTEXITCODE -ne 0) { throw 'Dev API startup failed. Check the release image, Docker Desktop and port 8081.' }
    try {
        & $node $uiScript $frontend
        if ($LASTEXITCODE -ne 0) { throw 'Dev UI exited with an error.' }
    } finally {
        & $cli @compose stop
    }
} finally {
    $env:TEMPERA_PORT = $previousPort
}
