<#
.SYNOPSIS
  Create .env from .env.example and fill TEMPERA_TOOL_RUNNER_TOKEN.

.DESCRIPTION
  deployment/docker/compose.yaml declares TEMPERA_TOOL_RUNNER_TOKEN with `:?`, so a
  missing or empty value aborts every compose command in this repository - build, up,
  config, stop, down - before any service is selected, even when the command names an
  unrelated service such as `console`.

  That requirement is deliberate. packages/tempera-agent/.../container_shell_executor.py
  selects the Tool Runner only when the URL and the token are both present; an empty
  token is a configuration the Agent must not silently paper over.

  This script makes the value exist so the documented entry points work, without
  weakening the gate. It is idempotent: an existing .env and an existing non-empty
  token are left untouched.

.PARAMETER Force
  Replace an existing token with a freshly generated one.

.EXAMPLE
  scripts\init-env.ps1
#>
[CmdletBinding()]
param([switch]$Force)

$ErrorActionPreference = 'Stop'
$product = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$envPath = Join-Path $product '.env'
$examplePath = Join-Path $product '.env.example'
$key = 'TEMPERA_TOOL_RUNNER_TOKEN'

if (-not (Test-Path -LiteralPath $envPath)) {
    Copy-Item -LiteralPath $examplePath -Destination $envPath
    Write-Host "Created .env from .env.example"
}

$lines = @(Get-Content -LiteralPath $envPath)
$pattern = '^\s*' + [regex]::Escape($key) + '\s*=(.*)$'
$index = -1
for ($i = 0; $i -lt $lines.Count; $i++) {
    if ($lines[$i] -match $pattern) { $index = $i; break }
}
$current = if ($index -ge 0) { ($lines[$index] -replace $pattern, '$1').Trim() } else { '' }

if ($current -and -not $Force) {
    return
}

$bytes = New-Object byte[] 32
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$token = -join ($bytes | ForEach-Object { $_.ToString('x2') })
$line = "$key=$token"
if ($index -ge 0) {
    $lines[$index] = $line
} else {
    $lines += ''
    $lines += $line
}
[IO.File]::WriteAllLines($envPath, $lines, (New-Object Text.UTF8Encoding($false)))
Write-Host "$key written to .env ($($token.Length) hex chars)."
