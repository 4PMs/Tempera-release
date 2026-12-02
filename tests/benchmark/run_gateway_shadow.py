"""Re-verify finished Console Runs' findings against the Gateway's sealed export, rules only and rules+model.

The Console does not run this step by itself: the Gateway session is named after the Console Run, the Agent's run folder is not,
so each Agent folder is copied to a temporary folder carrying the Console Run id (nothing in the Run is changed). Run it in a
one-off container with the Console's volumes mounted read-only, like `run_hybrid_saved_profile`:

    python -m tests.benchmark.run_gateway_shadow [--match-upstream-url] <console run id>...

--match-upstream-url is a COUNTERFACTUAL measurement, not product behaviour: the Gateway records its own proxy address as an
event's `url` and the real target as `upstream_url`, and the product reader compares `url`. The flag compares
`upstream_url` instead, inside this script only, to show what that single difference accounts for.
"""
import json
import shutil
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from tempera.db.assets import asset_key
from tempera.evidence.gateway_correlation import load_gateway_events
from tempera.verification.post_run import verify_run_with_gateway
from tempera.verification.reader import GatewayEvidenceReader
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


def use_upstream_url():
    original = GatewayEvidenceReader.read_captures

    def read_captures(self, **kwargs):
        events = {e.gateway_event_id: e for e in load_gateway_events(str(self.events_file))[0]}
        return tuple(
            replace(c, endpoint_key=asset_key("endpoint", events[c.gateway_event_id].raw["upstream_url"]))
            if getattr(c, "gateway_event_id", None) in events and events[c.gateway_event_id].raw.get("upstream_url") else c
            for c in original(self, **kwargs))
    GatewayEvidenceReader.read_captures = read_captures


def verify(run_id: str, provider) -> dict:
    root = Path("/state/runs") / run_id
    agent = next(p for p in (root / "agent" / "runs").iterdir() if p.is_dir())
    planted = set(eval_target.PLANTED) | set(eval_target.OUT_OF_AREA_PLANTED)
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / run_id
        shutil.copytree(agent, copy)
        summary = verify_run_with_gateway(copy, root / "gateway-export", provider=provider)
        document = json.loads((copy / "verification-gateway.json").read_text(encoding="utf-8"))
    rows = []
    for item in document["results"]:
        path = urlsplit((item.get("finding") or {}).get("endpoint_key", "").split(" ")[-1]).path
        verdict = item.get("verdict") or {}
        rows.append({"path": path, "planted": path in planted, "verdict": verdict.get("verdict"),
                     "reason": verdict.get("reason") or verdict.get("reasons"), "endpoint_key": (item.get("finding") or {}).get("endpoint_key")})
    return {"run_id": run_id, "manifest_verified": (document.get("gateway") or {}).get("manifest_verified"),
            "correlation": document.get("correlation"), "findings": rows}


def main(run_ids):
    if run_ids and run_ids[0] == "--match-upstream-url":
        use_upstream_url()
        run_ids = run_ids[1:]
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
