import json

from tempera.mobile.safe_proof import MobileSafeProof


def test_safe_proof_hashes_a_transient_runtime_value_before_event_projection():
    raw_value = "lab-only-transient-value"
    proof = MobileSafeProof.from_runtime_value(
        candidate_id="mobile-client-side-secret-guard-review",
        package_name="com.example.lab",
        apk_sha256="a" * 64,
        method_id="lab_runtime_probe",
        runtime_value=raw_value,
    )

    event = proof.gateway_event(run_id="run-1")
    rendered = json.dumps(event)

    assert raw_value not in rendered
    assert event["attributes"]["proof_sha256"] == proof.proof_sha256
    assert event["attributes"]["proof_method_id"] == "lab_runtime_probe"
