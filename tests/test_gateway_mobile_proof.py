from __future__ import annotations

from hashlib import sha256
import sys
from pathlib import Path
from types import ModuleType

from tempera.mobile.gateway import read_mobile_safe_proof


_ROOT = Path(__file__).resolve().parents[1]
_GATEWAY_ROOT = _ROOT / "apps" / "gateway" / "observer" / "tempera_gateway"
# Test the proof collector without importing the Gateway's web server runtime.
# The production package initialiser imports Flask for the observer session,
# whereas this unit test needs only evidence storage and sealing.
_package = ModuleType("tempera_gateway")
_package.__path__ = [str(_GATEWAY_ROOT)]
sys.modules.setdefault("tempera_gateway", _package)
from tempera_gateway.evidence import EvidenceStore
from tempera_gateway.mobile_proof import MobileSafeProofRequest, collect_mobile_safe_proof
from tempera_gateway.mobile_safe_proof_runner import _profile
from tempera_gateway.seal import seal_export


def test_gateway_collects_only_a_hash_and_seals_a_readable_mobile_proof(tmp_path):
    store = EvidenceStore(tmp_path / "native", "run-1", upstream="http://example.invalid")
    store.initialize()
    transient_value = "transient-lab-value"
    result = collect_mobile_safe_proof(
        store,
        MobileSafeProofRequest(
            candidate_id="mobile-client-side-secret-guard-review",
            package_name="com.example.lab",
            apk_sha256="a" * 64,
            method_id="approved_lab_probe",
        ),
        next_sequence=0,
        receive_transient_value=lambda: transient_value,
    )
    store.finalize()
    export = tmp_path / "export"
    seal_export(store.run_dir, export)

    persisted = store.events_path.read_text(encoding="utf-8") + (export / "events.jsonl").read_text(encoding="utf-8")
    assert transient_value not in persisted
    assert result["proof_sha256"] == sha256(transient_value.encode()).hexdigest()
    evidence = read_mobile_safe_proof(
        export,
        run_id="run-1",
        candidate_id="mobile-client-side-secret-guard-review",
        apk_sha256="a" * 64,
    )
    assert evidence is not None
    assert evidence.proof_method_id == "approved_lab_probe"


def test_mobile_safe_proof_profile_accepts_only_deployment_owned_values(tmp_path, monkeypatch):
    script = tmp_path / "probe.js"
    script.write_text("// reviewed deployment probe", encoding="utf-8")
    monkeypatch.setenv("TEMPERA_MOBILE_SAFE_PROOF_CANDIDATE_ID", "mobile-client-side-secret-guard-review")
    monkeypatch.setenv("TEMPERA_MOBILE_SAFE_PROOF_PACKAGE", "com.example.lab")
    monkeypatch.setenv("TEMPERA_MOBILE_SAFE_PROOF_METHOD_ID", "approved_lab_probe")
    monkeypatch.setenv("TEMPERA_MOBILE_SAFE_PROOF_MARKER", "approved-control-bypass-observed")
    monkeypatch.setenv("TEMPERA_MOBILE_SAFE_PROOF_SCRIPT", str(script))
    monkeypatch.setenv("TEMPERA_MOBILE_FRIDA_ADDRESS", "host.docker.internal:27042")

    profile = _profile()

    assert profile.package_name == "com.example.lab"
    assert profile.script_path == script
