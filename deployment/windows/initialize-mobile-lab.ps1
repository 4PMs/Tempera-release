[CmdletBinding()]
param(
    [string]$SdkRoot = $(if ($env:ANDROID_SDK_ROOT) { $env:ANDROID_SDK_ROOT } else { Join-Path $env:LOCALAPPDATA 'Android\Sdk' }),
    [string]$AvdName = 'Tempera_Mobile_Lab',
    [int]$ApiLevel = 30,
    [switch]$DownloadTrainingApk
)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path $PSScriptRoot).Path
$labRoot = Join-Path $root 'mobile-lab'
$toolsRoot = Join-Path $SdkRoot 'cmdline-tools'
$sdkManager = Join-Path $toolsRoot 'latest\bin\sdkmanager.bat'
$avdManager = Join-Path $toolsRoot 'latest\bin\avdmanager.bat'
$adb = Join-Path $SdkRoot 'platform-tools\adb.exe'
$emulator = Join-Path $SdkRoot 'emulator\emulator.exe'
$systemImage = "system-images;android-$ApiLevel;google_apis;x86_64"
$apkPath = Join-Path $labRoot 'UnCrackable-Level1.apk'
$enrollmentPath = Join-Path $root 'mobile-enrollments.json'

function Require-Command([string]$Path, [string]$Label) {
    if (-not (Test-Path -LiteralPath $Path)) { throw "$Label was not installed: $Path" }
}

function Install-CommandLineTools {
    if (Test-Path -LiteralPath $sdkManager) { return }
    New-Item -ItemType Directory -Force -Path $toolsRoot, $labRoot | Out-Null
    $archive = Join-Path $labRoot 'commandlinetools-win.zip'
    # The installer downloads only the official Android command-line tools. A
    # production offline package may place the same archive here beforehand.
    if (-not (Test-Path -LiteralPath $archive)) {
        Invoke-WebRequest -UseBasicParsing -Uri 'https://dl.google.com/android/repository/commandlinetools-win-13114758_latest.zip' -OutFile $archive
    }
    $staging = Join-Path $labRoot 'commandlinetools-staging'
    Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
    Expand-Archive -LiteralPath $archive -DestinationPath $staging -Force
    $source = Join-Path $staging 'cmdline-tools'
    if (-not (Test-Path -LiteralPath $source)) { throw 'Android command-line tools archive has an unexpected layout.' }
    New-Item -ItemType Directory -Force -Path $toolsRoot | Out-Null
    Remove-Item -LiteralPath (Join-Path $toolsRoot 'latest') -Recurse -Force -ErrorAction SilentlyContinue
    Move-Item -LiteralPath $source -Destination (Join-Path $toolsRoot 'latest')
    Remove-Item -LiteralPath $staging -Recurse -Force
}

function Wait-ForDevice {
    & $adb start-server | Out-Null
    $deadline = [DateTime]::UtcNow.AddMinutes(3)
    do {
        $match = & $adb devices | Select-String '^emulator-[0-9]+\s+device$' | Select-Object -First 1
        $serial = if ($match) { $match.Line.Split()[0] } else { $null }
        if ($serial) { return $serial }
        Start-Sleep -Seconds 2
    } while ([DateTime]::UtcNow -lt $deadline)
    throw 'The Tempera emulator did not become ready within three minutes.'
}

Install-CommandLineTools
Require-Command $sdkManager 'Android SDK manager'

1..200 | ForEach-Object { 'y' } | & $sdkManager "--sdk_root=$SdkRoot" --licenses | Out-Null
& $sdkManager "--sdk_root=$SdkRoot" 'platform-tools' 'emulator' "platforms;android-$ApiLevel" $systemImage | Out-Host
Require-Command $avdManager 'Android AVD manager'
Require-Command $adb 'Android Debug Bridge'
Require-Command $emulator 'Android Emulator'

$avdRoot = if ($env:ANDROID_AVD_HOME) { $env:ANDROID_AVD_HOME } else { Join-Path $env:USERPROFILE '.android\avd' }
if (-not (Test-Path -LiteralPath (Join-Path $avdRoot "$AvdName.avd"))) {
    'no' | & $avdManager "--sdk_root=$SdkRoot" create avd --force --name $AvdName --package $systemImage --device 'pixel_5' | Out-Host
}

$match = & $adb devices | Select-String '^emulator-[0-9]+\s+device$' | Select-Object -First 1
$serial = if ($match) { $match.Line.Split()[0] } else { $null }
if (-not $serial) {
    Start-Process -FilePath $emulator -ArgumentList "@$AvdName", '-no-snapshot', '-no-audio', '-gpu', 'swiftshader_indirect' | Out-Null
    $serial = Wait-ForDevice
}

New-Item -ItemType Directory -Force -Path $labRoot | Out-Null
if ($DownloadTrainingApk -and -not (Test-Path -LiteralPath $apkPath)) {
    # OWASP MASTG's maintained training crackme; this is an opt-in lab asset.
    Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/OWASP/mastg/v2.0.0/Crackmes/Android/Level_01/UnCrackable-Level1.apk' -OutFile $apkPath
}
if (Test-Path -LiteralPath $apkPath) {
    & $adb -s $serial install -r $apkPath | Out-Host
}

$packageName = 'owasp.mstg.uncrackable1'
if (-not ((& $adb -s $serial shell pm list packages $packageName) -match "package:$([regex]::Escape($packageName))")) {
    throw "The approved training APK is not installed. Run again with -DownloadTrainingApk or place it at $apkPath."
}

$sha = [System.Security.Cryptography.SHA256]::Create().ComputeHash([Text.Encoding]::UTF8.GetBytes($serial))
$deviceRef = 'android-' + (($sha | ForEach-Object { $_.ToString('x2') }) -join '').Substring(0, 16)
$enrollment = @{
    enrollments = @(@{
        device_ref = $deviceRef
        adb_serial = $serial
        approved_packages = @($packageName)
        allow_runtime_observation = $true
        allow_emulator_capture = $true
        allow_emulator_live_preview = $true
    })
}
# Windows PowerShell 5.1 writes a BOM with -Encoding utf8, which json.loads rejects.
$json = $enrollment | ConvertTo-Json -Depth 5
[IO.File]::WriteAllText($enrollmentPath, $json, (New-Object Text.UTF8Encoding($false)))

Write-Host "Tempera mobile lab is ready: $deviceRef"
Write-Host 'Only the opaque device reference is exposed to Console; the ADB serial remains in the local enrollment file.'
