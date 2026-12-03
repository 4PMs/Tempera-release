# Mobile Assessment Adapter MVP

## Scope

This adapter enrolls one explicitly approved Android device over local USB ADB
and supports two minimal **read-only** actions: a posture baseline and an
approved-package manifest profile. It is deliberately not a generic ADB
terminal and it does not inspect a person's private device data.

## Allowed in this first release

- check whether the exact enrolled device is ADB-authorized;
- read manufacturer, model, Android release/API level, security patch date,
  and Verified Boot state;
- compare the patch date with an explicit policy threshold;
- write a Console-safe device reference derived from a one-way hash of the
  ADB serial.
- inspect exactly one policy-approved installed package by copying only its
  base APK to a temporary local directory and reading its manifest metadata:
  package/version, SDK targets, backup/debug flags, explicitly exported
  components, declared permissions, and APK SHA-256.

## Explicitly not implemented

- app inventory, contacts, messages, photos, accounts, or device files;
- global logcat, arbitrary `adb shell`, network proxying, or data upload;
- APK installation, screen capture, app data, or app-specific logs;
- LLM access to raw device observations.

The approved APK copy is deleted after inspection. A package cannot be
enumerated or inspected unless its exact package name is in the local policy.

## Console integration contract

The Console should represent the execution environment as a `mobile-device`
asset and the later approved APK as a `mobile-application` asset.  The raw
ADB serial remains local to the connector; the Console receives only the
`android-<sha256-prefix>` device reference.

A mobile Run therefore contains only this Console-safe selection:

```json
{
  "mobile": {
    "device_ref": "android-<sha256-prefix>",
    "package_name": "org.example.approved"
  }
}
```

The host that owns ADB resolves it using `TEMPERA_MOBILE_ENROLLMENTS_FILE`.
This file is local connector configuration, must not be committed, and must
not be uploaded to the Console or copied into a Run directory:

```json
{
  "enrollments": [
    {
      "device_ref": "android-<sha256-prefix>",
      "adb_serial": "local-adb-serial",
      "approved_packages": ["org.example.approved"]
    }
  ]
}
```

The mobile Runner refuses an unknown device reference, an unapproved package,
or an ambiguous registry match before it invokes ADB.

## Console asset and run flow

The Console now exposes a minimal mobile panel on the Run start page. It is
intentionally functional rather than visual-polish complete:

1. The connector operator prepares the local enrollment file above. Its raw
   ADB serial never becomes a Console asset or API response.
2. In the mobile panel, select the returned opaque device reference and its
   approved package, then register them in the chosen environment using the
   existing environment asset and asset-link APIs.
3. Registration creates a `mobile-device` asset, a `mobile-application`
   asset, and an `installed-on` graph link. Only the opaque reference and
   package name are stored.
4. Enter a request such as "백업 설정만 확인해줘" and start the mobile run.
   The runner maps a recognized request to approved read-only checks. Unknown
   or mutation-oriented requests are blocked before ADB execution.

The Console process and the local mobile runner must receive the same
`TEMPERA_MOBILE_ENROLLMENTS_FILE` path. In a container deployment this should
be mounted as a connector-local read-only configuration file, never bundled
into the frontend or committed to the repository.

### Docker Desktop emulator connection

For a Windows Android Emulator, Docker Desktop reaches the host ADB server at
`host.docker.internal:5037`. The release compose file installs Linux `adb` and
`aapt`, mounts the enrollment file read-only at `/input/mobile/enrollments.json`,
and passes only the ADB server address to the Console. Before starting the
Console, set the host path of the private registry for that PowerShell session:

```powershell
$env:TEMPERA_MOBILE_ENROLLMENTS_FILE = "C:\\secure-local-path\\mobile-enrollments.json"
docker compose up -d --build console
```

For the OWASP UnCrackable L1 training APK, the actual Android package name is
`owasp.mstg.uncrackable1`. It is an educational target only; a completed
profile can emit `review_required` candidates but cannot confirm a
vulnerability.

## Outcome semantics

An old Android patch is emitted as `review_required`, not as a confirmed
vulnerability. The same applies to older target SDKs, backup eligibility,
debuggable builds, and explicitly exported components: they are review inputs,
not proof of an exploitable weakness. Only a later verification workflow may
establish a finding.

## Local smoke run

The local connector reads the raw serial only from a process environment
variable.  It wraps the adapter in an `ExecutorRouter` binding and a one-time
execution grant; the emitted JSON contains only the derived device reference.

```powershell
$env:TEMPERA_MOBILE_ADB_SERIAL = "<approved serial>"
$env:TEMPERA_ADB_EXECUTABLE = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
python scripts/mobile_baseline.py
```

For a package profile, the local policy must name the package explicitly. The
router receives an opaque device reference and the approved package name; it
does not receive the raw serial.

```powershell
$env:TEMPERA_MOBILE_ADB_SERIAL = "<approved serial>"
$env:TEMPERA_MOBILE_APPROVED_PACKAGE = "<approved package name>"
$env:TEMPERA_ADB_EXECUTABLE = "$env:LOCALAPPDATA\Android\Sdk\platform-tools\adb.exe"
$env:TEMPERA_AAPT_EXECUTABLE = "$env:LOCALAPPDATA\Android\Sdk\build-tools\<version>\aapt.exe"
python scripts/mobile_app_profile.py
```
