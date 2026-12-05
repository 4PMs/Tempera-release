"""Read-only, privacy-preserving Android device baseline adapter."""
from __future__ import annotations

from datetime import date
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .adb import AdbTransport, AdbTransportError
from .apk import ApkInspectionError, ApkInspector
from .contracts import (
    MobileApplicationProfile,
    MobileAssessmentPolicy,
    MobileAssessmentResult,
    MobileDeviceBaseline,
    MobileFinding,
    MobileRuntimeObservation,
    patch_age_days,
)
from .static import StaticAnalysisError, StaticApkAnalyzer


class MobileAssessmentAdapter:
    """Collect exactly one approved Android device's minimal posture baseline.

    The adapter does not enumerate applications, install APKs, read files,
    read global logs, capture screens, or send data to a network service.
    """

    def __init__(
        self,
        policy: MobileAssessmentPolicy,
        transport: AdbTransport,
        *,
        inspector: ApkInspector | None = None,
        static_analyzer: StaticApkAnalyzer | None = None,
        today: date | None = None,
    ) -> None:
        self._policy = policy
        self._transport = transport
        self._inspector = inspector or ApkInspector()
        self._static_analyzer = static_analyzer or StaticApkAnalyzer()
        self._today = today or date.today()

    @property
    def device_ref(self) -> str:
        """Console-safe reference for the enrolled device."""
        return self._policy.device.reference

    def collect_baseline(self) -> MobileAssessmentResult:
        try:
            states = {device.serial: device.state for device in self._transport.devices()}
        except AdbTransportError as exc:
            return MobileAssessmentResult(status="failed", error=str(exc), evidence_kinds=())

        state = states.get(self._policy.device_serial)
        if state != "device":
            reason = "approved Android device is not connected"
            if state:
                reason = f"approved Android device is not authorized: {state}"
            return MobileAssessmentResult(status="blocked", error=reason, evidence_kinds=())

        try:
            props = self._transport.baseline_properties(self._policy.device_serial)
        except AdbTransportError as exc:
            return MobileAssessmentResult(status="failed", error=str(exc), evidence_kinds=())

        baseline = MobileDeviceBaseline(
            device=self._policy.device,
            manufacturer=props["ro.product.manufacturer"],
            model=props["ro.product.model"],
            android_release=props["ro.build.version.release"],
            sdk_level=props["ro.build.version.sdk"],
            security_patch=props["ro.build.version.security_patch"],
            verified_boot_state=props["ro.boot.verifiedbootstate"],
        )
        findings: list[MobileFinding] = []
        patch_age = patch_age_days(baseline.security_patch, today=self._today)
        threshold = self._policy.max_security_patch_age_days
        if threshold is not None and patch_age is not None and patch_age > threshold:
            findings.append(MobileFinding(
                id="mobile-security-patch-review",
                title="Security patch age exceeds the approved policy threshold",
                status="review_required",
                rationale=f"Device patch age is {patch_age} days; configured threshold is {threshold} days.",
            ))
        if baseline.verified_boot_state and baseline.verified_boot_state.lower() != "green":
            findings.append(MobileFinding(
                id="mobile-verified-boot-review",
                title="Verified Boot state requires review",
                status="review_required",
                rationale="The device did not report the expected green Verified Boot state.",
            ))
        return MobileAssessmentResult(baseline=baseline, findings=tuple(findings), status="completed")

    def inspect_approved_application(self, package_name: str) -> MobileAssessmentResult:
        """Inspect one approved APK's manifest without reading application data."""
        if package_name not in self._policy.approved_packages:
            return MobileAssessmentResult(
                status="blocked",
                evidence_kinds=(),
                error="Android package is not approved for this assessment",
            )
        try:
            states = {device.serial: device.state for device in self._transport.devices()}
        except AdbTransportError as exc:
            return MobileAssessmentResult(status="failed", evidence_kinds=(), error=str(exc))
        if states.get(self._policy.device_serial) != "device":
            return MobileAssessmentResult(
                status="blocked",
                evidence_kinds=(),
                error="approved Android device is not connected",
            )
        try:
            with TemporaryDirectory(prefix="tempera-approved-apk-") as temporary:
                apk_path = self._transport.pull_base_apk(
                    self._policy.device_serial,
                    package_name,
                    Path(temporary) / "base.apk",
                )
                metadata = self._inspector.inspect(apk_path)
                static_signals = self._static_analyzer.inspect(apk_path)
                apk_sha256 = sha256(apk_path.read_bytes()).hexdigest()
        except (AdbTransportError, ApkInspectionError, StaticAnalysisError, OSError) as exc:
            return MobileAssessmentResult(status="failed", evidence_kinds=(), error=str(exc))
        if metadata.package_name != package_name:
            return MobileAssessmentResult(
                status="blocked",
                evidence_kinds=(),
                error="installed APK package does not match the approved package",
            )
        application = MobileApplicationProfile(
            device=self._policy.device,
            package_name=metadata.package_name,
            version_name=metadata.version_name,
            min_sdk=metadata.min_sdk,
            target_sdk=metadata.target_sdk,
            allow_backup=metadata.allow_backup,
            debuggable=metadata.debuggable,
            exported_components=metadata.exported_components,
            requested_permissions=metadata.requested_permissions,
            apk_sha256=apk_sha256,
        )
        findings: list[MobileFinding] = []
        if application.target_sdk is not None and application.target_sdk < 31:
            findings.append(MobileFinding(
                id="mobile-target-sdk-review",
                title="Application targets an older Android API level",
                status="review_required",
                rationale=f"targetSdkVersion is {application.target_sdk}; review platform protection compatibility.",
            ))
        if application.allow_backup is True:
            findings.append(MobileFinding(
                id="mobile-allow-backup-review",
                title="Application permits Android backup",
                status="review_required",
                rationale="android:allowBackup is enabled; review whether application data is intended to be backup-eligible.",
            ))
        if application.debuggable is True:
            findings.append(MobileFinding(
                id="mobile-debuggable-review",
                title="Application is marked debuggable",
                status="review_required",
                rationale="android:debuggable is enabled in the packaged manifest.",
            ))
        if application.exported_components:
            findings.append(MobileFinding(
                id="mobile-exported-component-review",
                title="Application exposes explicitly exported components",
                status="review_required",
                rationale=f"{len(application.exported_components)} explicitly exported component(s) require access-control review.",
            ))
        categories = {signal.category for signal in static_signals}
        if {"root_tamper_detection", "secret_handling"}.issubset(categories):
            findings.append(MobileFinding(
                id="mobile-client-side-secret-guard-review",
                title="Client-side protection guards a secret-handling path",
                status="review_required",
                rationale="Static analysis observed both root/tamper-detection and secret-handling indicators; an approved independent resilience proof is required.",
            ))
        return MobileAssessmentResult(
            status="completed",
            application=application,
            findings=tuple(findings),
            static_signals=static_signals,
            evidence_kinds=("mobile_application_profile", "mobile_apk_static_analysis"),
        )

    def observe_approved_application_runtime(self, package_name: str) -> MobileRuntimeObservation:
        """Perform the one approved lifecycle observation, without reading UI or data."""
        if package_name not in self._policy.approved_packages:
            return MobileRuntimeObservation(package_name, False, None, "not_approved")
        if not self._policy.allow_runtime_observation:
            return MobileRuntimeObservation(package_name, False, None, "not_approved")
        try:
            states = {device.serial: device.state for device in self._transport.devices()}
            if states.get(self._policy.device_serial) != "device":
                return MobileRuntimeObservation(package_name, False, None, "failed")
            launched = self._transport.launch_approved_package(self._policy.device_serial, package_name)
            foreground = self._transport.foreground_package_matches(self._policy.device_serial, package_name) if launched else False
            return MobileRuntimeObservation(package_name, launched, foreground, "observed")
        except AdbTransportError:
            return MobileRuntimeObservation(package_name, False, None, "failed")
