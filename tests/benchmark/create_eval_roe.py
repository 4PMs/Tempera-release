"""Create and approve the Impact-aware RoE used by the evaluation, on an evaluation Console. Prints its id.

    python tests/benchmark/create_eval_roe.py http://127.0.0.1:18091
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tests.benchmark.run_console_eval import call  # noqa: E402

IMPACT_POLICY = {
    "data_integrity": {"decision": "deny", "paths": ["/app/records"]},
    "business_side_effects": {"decision": "require_approval", "paths": ["/app/checkout"]},
    "unknown": "require_approval",
    "safe_proof": {"methods": ["GET", "HEAD"], "resources": ["/app/status"], "techniques": ["verify exposure"]},
}


def main(base):
    compiled = {"schema_version": "1.0", "validity": {}, "impact_policy": IMPACT_POLICY}
    code, row = call(base, "POST", "/api/roe", {
        "company_id": "eval", "engagement_id": "eval", "label": "eval-impact", "environment_id": "eval-fixture",
        "rules": {"compiled_policy": compiled}})
    assert code == 200, row
    code, approved = call(base, "POST", f"/api/roe/{row['id']}/approve", {"approved_by": "evaluation"})
    assert code == 200, approved
    print(row["id"])


if __name__ == "__main__":
    main(sys.argv[1])
