$ErrorActionPreference = 'Stop'
$root = (Resolve-Path $PSScriptRoot).Path
$docker = Get-Command docker.exe -ErrorAction SilentlyContinue
if (-not $docker) { throw 'Docker Desktop is not installed or docker.exe is not on PATH.' }
# The Console asks for an operator password. A random one is created on the first start and kept in .env next to this script.
$envFile = Join-Path $root '.env'
$haveKey = (Test-Path $envFile) -and ((Get-Content -Raw $envFile) -match '(?m)^TEMPERA_OPERATOR_PASSWORD=\S+')
if (-not $haveKey) {
    $bytes = New-Object byte[] 18
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    $password = [Convert]::ToBase64String($bytes).Replace('+','-').Replace('/','_')
    Add-Content -Path $envFile -Value "TEMPERA_OPERATOR_PASSWORD=$password" -Encoding ascii
    Write-Host "Tempera operator sign-in: user 'operator', password $password (kept in $envFile)"
}
& $docker.Source compose --project-directory $root -f (Join-Path $root 'compose.yaml') up -d --wait --wait-timeout 90
if ($LASTEXITCODE -ne 0) { throw 'Tempera services failed to start. Run diagnose.ps1 for details.' }
$port = if ($env:TEMPERA_PORT) { $env:TEMPERA_PORT } else { '8080' }
Start-Process "http://127.0.0.1:$port/start"
