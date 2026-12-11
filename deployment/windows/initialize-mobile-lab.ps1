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
    # Extract next to the SDK under a short name: the archive holds paths near 200 characters, and a deep install
    # folder would push them past the 260-character Windows limit, which makes Expand-Archive fail half way.
    $staging = Join-Path $SdkRoot '.cl'
    Remove-Item -LiteralPath $staging -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Force -Path $SdkRoot | Out-Null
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

function Wait-ForBoot([string]$Serial) {
    # adb lists an emulator as 'device' long before Android has started its package service; installing then fails.
    $deadline = [DateTime]::UtcNow.AddMinutes(10)
    do {
        $booted = (& $adb -s $Serial shell getprop sys.boot_completed 2>$null | Out-String).Trim()
        if ($booted -eq '1' -and ((& $adb -s $Serial shell pm path android 2>$null | Out-String) -match 'package:')) { return }
        Start-Sleep -Seconds 3
    } while ([DateTime]::UtcNow -lt $deadline)
    throw 'The Tempera emulator did not finish booting within ten minutes.'
}

function Get-JavaMajor([string]$JavaExe) {
    # `java -version` writes to stderr; cmd.exe merges it so PowerShell does not turn it into an error.
    $text = & cmd.exe /c "`"$JavaExe`" -version 2>&1" | Out-String
    if ($text -match 'version "(\d+)(?:\.(\d+))?') {
        if ([int]$Matches[1] -eq 1 -and $Matches[2]) { return [int]$Matches[2] }
        return [int]$Matches[1]
    }
    return 0
}

function Ensure-Jdk {
    # The Android command-line tools need a JDK 17 or newer. A machine that only has Docker installed has none,
    # so fetch a private copy (Microsoft Build of OpenJDK) instead of asking the person to install Java.
    $found = Get-Command java.exe -ErrorAction SilentlyContinue
    if ($found -and (Get-JavaMajor $found.Source) -ge 17) { return }
    $jdkRoot = Join-Path $env:LOCALAPPDATA 'Tempera\jdk'
    $java = Get-ChildItem -LiteralPath $jdkRoot -Filter java.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $java) {
        Write-Host 'Java 17+ was not found; downloading a private JDK (about 190 MB)...'
        New-Item -ItemType Directory -Force -Path $jdkRoot | Out-Null
        $archive = Join-Path $env:LOCALAPPDATA 'Tempera\jdk.zip'
        Invoke-WebRequest -UseBasicParsing -Uri 'https://aka.ms/download-jdk/microsoft-jdk-17-windows-x64.zip' -OutFile $archive
        Expand-Archive -LiteralPath $archive -DestinationPath $jdkRoot -Force
        Remove-Item -LiteralPath $archive -Force
        $java = Get-ChildItem -LiteralPath $jdkRoot -Filter java.exe -Recurse | Select-Object -First 1
    }
    if (-not $java -or (Get-JavaMajor $java.FullName) -lt 17) { throw 'A usable JDK 17 could not be prepared.' }
    $env:JAVA_HOME = Split-Path (Split-Path $java.FullName)
    $env:PATH = "$($env:JAVA_HOME)\bin;$($env:PATH)"
}

function Assert-DiskSpace {
    # SDK + emulator + API image + a fresh AVD need about 8 GB; failing now is better than failing half way through a download.
    if (Test-Path -LiteralPath (Join-Path $SdkRoot "system-images\android-$ApiLevel")) { return }
    $drive = Get-PSDrive -Name ([IO.Path]::GetPathRoot($SdkRoot).Substring(0, 1)) -ErrorAction SilentlyContinue
    if ($drive -and $drive.Free -lt 8GB) { throw ('Not enough free disk space for the Android lab: about 8 GB is needed on ' + $drive.Name + ':, ' + [math]::Round($drive.Free / 1GB, 1) + ' GB is free.') }
}

function Assert-Acceleration {
    # Without hardware acceleration the emulator is too slow to boot Android. Say what to turn on instead of hanging.
    $report = & cmd.exe /c "`"$emulator`" -accel-check 2>&1" | Out-String
    if ($report -notmatch 'usable') {
        throw ('Hardware acceleration for the Android emulator is not available. Turn on the Windows feature "Windows Hypervisor Platform" (Turn Windows features on or off), restart, and run this again. Details: ' + $report.Trim())
    }
}


Assert-DiskSpace
Ensure-Jdk
Install-CommandLineTools
Require-Command $sdkManager 'Android SDK manager'

1..200 | ForEach-Object { 'y' } | & $sdkManager "--sdk_root=$SdkRoot" --licenses | Out-Null
& $sdkManager "--sdk_root=$SdkRoot" 'platform-tools' 'emulator' "platforms;android-$ApiLevel" $systemImage | Out-Host
Require-Command $avdManager 'Android AVD manager'
Require-Command $adb 'Android Debug Bridge'
Require-Command $emulator 'Android Emulator'
Assert-Acceleration

$avdRoot = if ($env:ANDROID_AVD_HOME) { $env:ANDROID_AVD_HOME } else { Join-Path $env:USERPROFILE '.android\avd' }
if (-not (Test-Path -LiteralPath (Join-Path $avdRoot "$AvdName.avd"))) {
    # avdmanager has no --sdk_root flag; it reads the SDK location from the environment.
    $env:ANDROID_SDK_ROOT = $SdkRoot
    'no' | & $avdManager create avd --force --name $AvdName --package $systemImage --device 'pixel_5' | Out-Host
}

$match = & $adb devices | Select-String '^emulator-[0-9]+\s+device$' | Select-Object -First 1
$serial = if ($match) { $match.Line.Split()[0] } else { $null }
if (-not $serial) {
    Start-Process -FilePath $emulator -ArgumentList "@$AvdName", '-no-snapshot', '-no-audio', '-gpu', 'swiftshader_indirect' | Out-Null
    $serial = Wait-ForDevice
}

Wait-ForBoot $serial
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
