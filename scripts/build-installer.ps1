$ErrorActionPreference = 'Stop'
$product = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$out = Join-Path $product 'deployment/windows/installers'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$stage = New-Item -ItemType Directory -Path (Join-Path $out ([guid]::NewGuid().ToString('N')))
try {
    Copy-Item -LiteralPath (Join-Path $product 'deployment/docker/compose.yaml') -Destination $stage.FullName
    $release = (Get-Content -Raw (Join-Path $product 'RELEASE')).Trim()
    $imageLines = @(Select-String -LiteralPath (Join-Path $stage.FullName 'compose.yaml') -Pattern '^\s*image:\s*(\S+)\s*$')
    if ($imageLines.Count -ne 1 -or $imageLines[0].Matches[0].Groups[1].Value -ne "tempera-console:$release") {
        throw "Staged Compose references a different release than $release"
    }
    docker image save --output (Join-Path $stage.FullName 'tempera-console.tar') "tempera-console:$release"
    if ($LASTEXITCODE -ne 0) { throw 'Docker image export failed' }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $package = Join-Path $stage.FullName 'release.zip'
    $zip = [IO.Compression.ZipFile]::Open($package, 'Create')
    try {
        foreach ($name in @('compose.yaml','tempera-console.tar')) {
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $stage.FullName $name), $name) | Out-Null
        }
    } finally { $zip.Dispose() }
    $exe = Join-Path $out "TemperaSetup-$release.exe"
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    & $compiler /nologo /codepage:65001 /target:exe /platform:x64 /optimize+ "/out:$exe" "/resource:$package,release.zip" /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll /r:System.Windows.Forms.dll (Join-Path $product 'deployment/windows/Setup.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Setup compilation failed' }
    Get-FileHash -LiteralPath $exe
} finally {
    $staged = (Resolve-Path $stage.FullName).Path
    if ((Split-Path -Parent $staged) -eq (Resolve-Path $out).Path -and (Split-Path -Leaf $staged) -match '^[0-9a-f]{32}$') {
        Remove-Item -LiteralPath $staged -Recurse -Force
    }
}
