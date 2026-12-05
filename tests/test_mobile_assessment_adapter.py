from __future__ import annotations

from datetime import date
import zipfile

from console.contracts.models import EnvironmentAssetCreate, EnvironmentCreate
from tempera.evidence.evidence_store import EvidenceStore
from tempera.executor.http_executor import HttpExecutor
from tempera.executor.protocol import ExecutorBinding
from tempera.mobile.adapter import MobileAssessmentAdapter
from tempera.mobile.adb import AdbDevice
from tempera.mobile.apk import ApkMetadata, _exported_components
from tempera.mobile.contracts import MobileAssessmentPolicy, MobileStaticSignal
from tempera.mobile.static import StaticApkAnalyzer
from tempera.mobile.executor import MobileAssessmentExecutor
from tempera.router.execution_grant import ExecutionGrantIssuer
from tempera.router.executor_router import ExecutorRouter
from tempera.state.agent_state import ActionProposal
from tempera.tools.registry import get_tool_capability


class FakeAdbTransport:
    def __init__(self, *, state: str = "device", patch: str = "2026-11-01", boot: str = "green") -> None:
        self.state = state
        self.patch = patch
        self.boot = boot
        self.baseline_called = False

    def devices(self):
        return (AdbDevice(serial="test-device", state=self.state),)

    def baseline_properties(self, serial: str):
        self.baseline_called = True
        assert serial == "test-device"
        return {
            "ro.product.manufacturer": "test-maker",
            "ro.product.model": "test-model",
            "ro.build.version.release": "15",
            "ro.build.version.sdk": "35",
            "ro.build.version.security_patch": self.patch,
            "ro.boot.verifiedbootstate": self.boot,
        }

    def pull_base_apk(self, serial: str, package_name: str, destination):
        assert serial == "test-device"
        assert package_name == "owasp.mstg.uncrackable1"
        with zipfile.ZipFile(destination, "w") as archive:
            archive.writestr("classes.dex", b"approved-test-apk")
        return destination

    def launch_approved_package(self, serial: str, package_name: str):
        assert serial == "test-device"
        assert package_name == "owasp.mstg.uncrackable1"
        return True

    def foreground_package_matches(self, serial: str, package_name: str):
        assert serial == "test-device"
        assert package_name == "owasp.mstg.uncrackable1"
        return True


class FakeApkInspector:
    def inspect(self, apk_path):
        with zipfile.ZipFile(apk_path) as archive:
            assert archive.read("classes.dex") == b"approved-test-apk"
        return ApkMetadata(
            package_name="owasp.mstg.uncrackable1",
            version_name="1.0",
            min_sdk=19,
            target_sdk=28,
            allow_backup=True,
            debuggable=False,
            exported_components=(),
            requested_permissions=(),
        )


def test_apk_manifest_parser_keeps_only_explicitly_exported_components():
    manifest = """
      E: manifest (line=2)
        E: application (line=5)
          E: activity (line=9)
            A: android:name(0x01010003)="com.example.Exported" (Raw: "com.example.Exported")
            A: android:exported(0x01010010)=(type 0x12)0xffffffff
          E: service (line=15)
            A: android:name(0x01010003)="com.example.Internal" (Raw: "com.example.Internal")
            A: android:exported(0x01010010)=(type 0x12)0x0
    """

    assert _exported_components(manifest) == ("activity:com.example.Exported",)


def test_static_apk_analysis_returns_categories_not_raw_code_or_secrets(tmp_path):
    apk = tmp_path / "approved.apk"
    with zipfile.ZipFile(apk, "w") as archive:
        archive.writestr("classes.dex", b"root detected Magisk CodeCheck secret=do-not-export")
        archive.writestr("lib/x86/libguard.so", b"native")

    signals = StaticApkAnalyzer().inspect(apk)

    categories = {signal.category for signal in signals}
    assert {"root_tamper_detection", "secret_handling", "native_code"}.issubset(categories)
    assert "do-not-export" not in str([signal.__dict__ for signal in signals])


def test_app_profile_marks_code_signal_combination_for_independent_review():
    class StaticSignals:
        def inspect(self, apk_path):
            return (
                MobileStaticSignal("mobile-static-root-tamper-detection", "root_tamper_detection", "root indicator", 2),
                MobileStaticSignal("mobile-static-secret-handling", "secret_handling", "secret indicator", 1),
            )

    policy = MobileAssessmentPolicy(device_serial="test-device", approved_packages=("owasp.mstg.uncrackable1",))
    result = MobileAssessmentAdapter(
        policy, FakeAdbTransport(), inspector=FakeApkInspector(), static_analyzer=StaticSignals(),
    ).inspect_approved_application("owasp.mstg.uncrackable1")

    assert "mobile-client-side-secret-guard-review" in {finding.id for finding in result.findings}
    assert {signal.category for signal in result.static_signals} == {"root_tamper_detection", "secret_handling"}


def test_baseline_never_exposes_raw_serial_or_unapproved_data():
    transport = FakeAdbTransport()
    result = MobileAssessmentAdapter(
        MobileAssessmentPolicy(device_serial="test-device"), transport, today=date(2026, 12, 3)
    ).collect_baseline()

    assert result.status == "completed"
    assert result.baseline is not None
    assert result.baseline.device.reference.startswith("android-")
    assert "test-device" not in result.to_dict().__str__()
    assert transport.baseline_called is True


def test_unapproved_or_unavailable_device_is_blocked_before_property_reads():
    transport = FakeAdbTransport(state="unauthorized")
    result = MobileAssessmentAdapter(MobileAssessmentPolicy(device_serial="test-device"), transport).collect_baseline()

    assert result.status == "blocked"
    assert transport.baseline_called is False


def test_old_patch_is_review_required_not_a_confirmed_vulnerability():
    result = MobileAssessmentAdapter(
        MobileAssessmentPolicy(device_serial="test-device", max_security_patch_age_days=365),
        FakeAdbTransport(patch="2025-08-01"),
        today=date(2026, 12, 3),
    ).collect_baseline()

    assert result.status == "completed"
    assert [item.status for item in result.findings] == ["review_required"]
    assert "vulnerability" not in result.findings[0].title.lower()


def test_console_contract_and_tool_registry_recognize_mobile_assets_without_exposing_serial():
    environment = EnvironmentCreate(
        name="mobile-lab",
        base_url="adb://local/mobile-lab",
        asset_type="mobile-device",
    )
    app = EnvironmentAssetCreate(
        id="approved-demo-app",
        name="Approved demo application",
        asset_type="mobile-application",
        platform="android",
    )

    assert environment.asset_type == "mobile-device"
    assert app.asset_type == "mobile-application"
    capability = get_tool_capability("mobile_device_baseline")
    assert capability is not None
    assert capability.read_only is True
    assert capability.allowed_by_default is False


def test_router_executes_only_an_enrolled_opaque_mobile_device_reference():
    policy = MobileAssessmentPolicy(device_serial="test-device")
    adapter = MobileAssessmentAdapter(policy, FakeAdbTransport(), today=date(2026, 12, 3))
    executor = MobileAssessmentExecutor({policy.device.reference: adapter})
    issuer = ExecutionGrantIssuer()
    router = ExecutorRouter(
        HttpExecutor(),
        execution_grant_issuer=issuer,
        executor_bindings=(
            ExecutorBinding(
                action_type="mobile_device_baseline",
                executor=executor,
                authorization_factory=lambda action, approval_id, token: object(),
            ),
        ),
    )
    action = ActionProposal(
        action_type="mobile_device_baseline",
        device_ref=policy.device.reference,
        reason="Collect an approved mobile posture baseline",
    )
    grant = issuer.issue(action)

    result = router.execute(action, execution_grant=grant)

    assert result["error"] is None
    assert result["response"]["assessment"]["status"] == "completed"
    assert "test-device" not in str(result)


def test_router_blocks_a_mobile_reference_that_is_not_enrolled():
    policy = MobileAssessmentPolicy(device_serial="test-device")
    issuer = ExecutionGrantIssuer()
    executor = MobileAssessmentExecutor({})
    router = ExecutorRouter(
        HttpExecutor(),
        execution_grant_issuer=issuer,
        executor_bindings=(
            ExecutorBinding(
                action_type="mobile_device_baseline",
                executor=executor,
                authorization_factory=lambda action, approval_id, token: object(),
            ),
        ),
    )
    action = ActionProposal(
        action_type="mobile_device_baseline",
        device_ref=policy.device.reference,
        reason="Collect an approved mobile posture baseline",
    )

    result = router.execute(action, execution_grant=issuer.issue(action))

    assert result["wire_attempted"] is False
    assert "unenrolled" in result["error"]


def test_app_profile_reads_only_one_policy_approved_package():
    policy = MobileAssessmentPolicy(
        device_serial="test-device",
        approved_packages=("owasp.mstg.uncrackable1",),
    )
    result = MobileAssessmentAdapter(
        policy,
        FakeAdbTransport(),
        inspector=FakeApkInspector(),
    ).inspect_approved_application("owasp.mstg.uncrackable1")

    assert result.status == "completed"
    assert result.application is not None
    assert result.application.package_name == "owasp.mstg.uncrackable1"
    assert {finding.id for finding in result.findings} == {
        "mobile-target-sdk-review",
        "mobile-allow-backup-review",
    }


def test_app_profile_blocks_an_unapproved_package_before_any_apk_access():
    policy = MobileAssessmentPolicy(
        device_serial="test-device",
        approved_packages=("owasp.mstg.uncrackable1",),
    )
    result = MobileAssessmentAdapter(
        policy,
        FakeAdbTransport(),
        inspector=FakeApkInspector(),
    ).inspect_approved_application("com.example.unapproved")

    assert result.status == "blocked"
    assert "not approved" in result.error


def test_runtime_observation_launches_only_an_explicitly_approved_package():
    policy = MobileAssessmentPolicy(
        device_serial="test-device", approved_packages=("owasp.mstg.uncrackable1",),
        allow_runtime_observation=True,
    )
    adapter = MobileAssessmentAdapter(policy, FakeAdbTransport(), inspector=FakeApkInspector())

    observation = adapter.observe_approved_application_runtime("owasp.mstg.uncrackable1")

    assert observation.status == "observed"
    assert observation.launch_requested is True
    assert observation.foreground_observed is True
    assert adapter.observe_approved_application_runtime("com.example.denied").status == "not_approved"


def test_mobile_baseline_evidence_keeps_only_the_opaque_device_reference(tmp_path):
    policy = MobileAssessmentPolicy(device_serial="test-device")
    adapter = MobileAssessmentAdapter(policy, FakeAdbTransport(), today=date(2026, 12, 3))
    executor = MobileAssessmentExecutor({policy.device.reference: adapter})
    issuer = ExecutionGrantIssuer()
    router = ExecutorRouter(
        HttpExecutor(),
        execution_grant_issuer=issuer,
        executor_bindings=(
            ExecutorBinding(
                action_type="mobile_device_baseline",
                executor=executor,
                authorization_factory=lambda action, approval_id, token: object(),
            ),
        ),
    )
    action = ActionProposal(
        action_type="mobile_device_baseline",
        device_ref=policy.device.reference,
        reason="Collect an approved mobile posture baseline",
    )

    result = router.execute(action, execution_grant=issuer.issue(action))
    saved = EvidenceStore(tmp_path, run_id="mobile-run").save_effect(action, result)

    assert saved is not None
    assert policy.device.reference in saved.summary
    assert "test-device" not in saved.summary
    record = (tmp_path / "evidence" / f"{saved.event_id}.json").read_text(encoding="utf-8")
    assert policy.device.reference in record
    assert "test-device" not in record


def test_mobile_app_profile_evidence_keeps_only_approved_package_and_opaque_reference(tmp_path):
    policy = MobileAssessmentPolicy(
        device_serial="test-device",
        approved_packages=("owasp.mstg.uncrackable1",),
    )
    adapter = MobileAssessmentAdapter(
        policy,
        FakeAdbTransport(),
        inspector=FakeApkInspector(),
    )
    issuer = ExecutionGrantIssuer()
    router = ExecutorRouter(
        HttpExecutor(),
        execution_grant_issuer=issuer,
        executor_bindings=(
            ExecutorBinding(
                action_type="mobile_app_profile",
                executor=MobileAssessmentExecutor({policy.device.reference: adapter}),
                authorization_factory=lambda action, approval_id, token: object(),
            ),
        ),
    )
    action = ActionProposal(
        action_type="mobile_app_profile",
        device_ref=policy.device.reference,
        package_name="owasp.mstg.uncrackable1",
        reason="Inspect one approved Android package manifest",
    )

    result = router.execute(action, execution_grant=issuer.issue(action))
    saved = EvidenceStore(tmp_path, run_id="mobile-app-run").save_effect(action, result)

    assert saved is not None
    assert policy.device.reference in saved.summary
    assert "owasp.mstg.uncrackable1" in saved.summary
    record = (tmp_path / "evidence" / f"{saved.event_id}.json").read_text(encoding="utf-8")
    assert "test-device" not in record


def test_router_executes_an_approved_mobile_app_profile_only():
    policy = MobileAssessmentPolicy(
        device_serial="test-device",
        approved_packages=("owasp.mstg.uncrackable1",),
    )
    adapter = MobileAssessmentAdapter(
        policy,
        FakeAdbTransport(),
        inspector=FakeApkInspector(),
    )
    issuer = ExecutionGrantIssuer()
    router = ExecutorRouter(
        HttpExecutor(),
        execution_grant_issuer=issuer,
        executor_bindings=(
            ExecutorBinding(
                action_type="mobile_app_profile",
                executor=MobileAssessmentExecutor({policy.device.reference: adapter}),
                authorization_factory=lambda action, approval_id, token: object(),
            ),
        ),
    )
    action = ActionProposal(
        action_type="mobile_app_profile",
        device_ref=policy.device.reference,
        package_name="owasp.mstg.uncrackable1",
        reason="Inspect one approved Android package manifest",
    )

    result = router.execute(action, execution_grant=issuer.issue(action))

    assert result["error"] is None
    assert result["response"]["assessment"]["application"]["package_name"] == "owasp.mstg.uncrackable1"
