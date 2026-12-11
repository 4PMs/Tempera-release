$ErrorActionPreference = 'Stop'
$product = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$out = Join-Path $product 'deployment/windows/installers'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$stage = New-Item -ItemType Directory -Path (Join-Path $out ([guid]::NewGuid().ToString('N')))
try {
    Copy-Item -LiteralPath (Join-Path $product 'deployment/docker/compose.yaml') -Destination $stage.FullName
    foreach ($name in @('start.bat','start-mobile-lab.bat','stop.bat','diagnose.bat','start.ps1','initialize-mobile-lab.ps1','stop.ps1','diagnose.ps1','README.md')) {
        Copy-Item -LiteralPath (Join-Path $product "deployment/windows/$name") -Destination $stage.FullName
    }
    Copy-Item -LiteralPath (Join-Path $product 'apps/console/frontend/logo-header.png') -Destination $stage.FullName
    Copy-Item -LiteralPath (Join-Path $product 'deployment/windows/Tempera.ico') -Destination $stage.FullName
    $release = (Get-Content -Raw (Join-Path $product 'RELEASE')).Trim()
    $composeText = Get-Content -Raw (Join-Path $stage.FullName 'compose.yaml')
    if ($composeText -notmatch [regex]::Escape("tempera-console:$release")) {
        throw "Staged Compose references a different release than $release"
    }
    Push-Location $product
    try {
        if (-not $env:TEMPERA_TOOL_RUNNER_TOKEN) {
            $env:TEMPERA_TOOL_RUNNER_TOKEN = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')
        }
        docker compose build console tool-runner kali-lab
        if ($LASTEXITCODE -ne 0) { throw 'Docker image build failed' }
    } finally { Pop-Location }
    docker image save --output (Join-Path $stage.FullName 'tempera-images.tar') "tempera-console:$release" 'tempera-tool-runner:20261210.1' 'tempera-kali:20261210.1'
    if ($LASTEXITCODE -ne 0) { throw 'Docker image export failed' }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $package = Join-Path $stage.FullName 'release.zip'
    $zip = [IO.Compression.ZipFile]::Open($package, 'Create')
    try {
        foreach ($name in @('compose.yaml','tempera-images.tar','logo-header.png','Tempera.ico','start.bat','start-mobile-lab.bat','stop.bat','diagnose.bat','start.ps1','initialize-mobile-lab.ps1','stop.ps1','diagnose.ps1','README.md')) {
            [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, (Join-Path $stage.FullName $name), $name) | Out-Null
        }
    } finally { $zip.Dispose() }
    $exe = Join-Path $out "TemperaSetup-$release.exe"
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    & $compiler /nologo /codepage:65001 /target:winexe /platform:x64 /optimize+ "/win32icon:$(Join-Path $product 'deployment/windows/Tempera.ico')" "/out:$exe" "/resource:$package,release.zip" /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll /r:System.Windows.Forms.dll /r:System.Drawing.dll /r:Microsoft.CSharp.dll (Join-Path $product 'deployment/windows/Setup.cs')
    if ($LASTEXITCODE -ne 0) { throw 'Setup compilation failed' }
    Get-FileHash -LiteralPath $exe
} finally {
    $staged = (Resolve-Path $stage.FullName).Path
    if ((Split-Path -Parent $staged) -eq (Resolve-Path $out).Path -and (Split-Path -Leaf $staged) -match '^[0-9a-f]{32}$') {
        Remove-Item -LiteralPath $staged -Recurse -Force
    }
}
