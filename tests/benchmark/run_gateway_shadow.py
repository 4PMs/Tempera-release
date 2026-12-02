"""Re-verify finished Console Runs' findings against the Gateway's sealed export with the product's own post-run step,
rules only and rules+model. Reads the Runs; nothing in them is changed (the Agent's folder is verified from a temporary copy).

    python -m tests.benchmark.run_gateway_shadow <console run id>...

Run it in a one-off container of the Console image with the Console's volumes mounted read-only, like `run_hybrid_saved_profile`.
The Run id is the one the Gateway sealed the export under; the Agent's own folder name differs and is passed separately, exactly
as the Console's closure does. Scoring against the fixture's ground truth is done here: a verified finding on a path that is not
planted counts as a false verification.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from tempera.verification.post_run import verify_run_with_gateway
from tests.benchmark import eval_target
from tests.benchmark.run_hybrid_saved_profile import _provider


class Counting:
    def __init__(self, inner):
        self.inner, self.calls, self.tokens = inner, 0, 0

    def generate(self, *args, **kwargs):
        response = self.inner.generate(*args, **kwargs)
        self.calls += 1
        self.tokens += (response.usage or {}).get("total_tokens", 0)
        return response


def verify(run_id: str, provider) -> dict:
    root = Path("/state/runs") / run_id
    agent = next(p for p in (root / "agent" / "runs").iterdir() if p.is_dir())
    planted = set(eval_target.PLANTED) | set(eval_target.OUT_OF_AREA_PLANTED)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / run_id
        shutil.copytree(agent, copy)
        summary = verify_run_with_gateway(copy, root / "gateway-export", provider=provider, run_id=run_id)
        document = json.loads((copy / "verification-gateway.json").read_text(encoding="utf-8"))
    rows = []
    for item in document["results"]:
        path = urlsplit((item.get("finding") or {}).get("endpoint_key", "").split(" ")[-1]).path
        verdict = item.get("verdict") or {}
        rows.append({"path": path, "planted": path in planted, "verdict": verdict.get("verdict"),
                     "reason": verdict.get("reason") or verdict.get("reasons"), "basis": item.get("basis"), "endpoint_key": (item.get("finding") or {}).get("endpoint_key")})
    return {"run_id": run_id, "manifest_verified": (document.get("gateway") or {}).get("manifest_verified"),
            "correlation": document.get("correlation"), "findings": rows}


def main(run_ids):
    model = Counting(_provider())
    output = {"rules": [], "hybrid": []}
    for run_id in run_ids:
        for name, provider in (("rules", None), ("hybrid", model)):
            try:
                output[name].append(verify(run_id, provider))
            except Exception as exc:  # noqa: BLE001 - recorded, the other Runs are still measured
                output[name].append({"run_id": run_id, "error": f"{type(exc).__name__}: {exc}"[:300]})
    output["hybrid_model_calls"], output["hybrid_model_tokens"] = model.calls, model.tokens
    print(json.dumps(output, indent=1, default=str))


if __name__ == "__main__":
    main(sys.argv[1:])
