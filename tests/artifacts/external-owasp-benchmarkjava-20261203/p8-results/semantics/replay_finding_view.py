"""Replay the stored p6/p8 payloads through console.backend.runs.finding_view.build (current code) and compare with the stored
verdict layers. Read-only. Shows: run-time and post-run verdicts are both preserved, nothing is promoted, and no finding is reported as
independently verified at vulnerability level."""
import json, os, sys, collections
HERE = os.path.dirname(os.path.abspath(__file__)); B = os.path.join(HERE, "..", "..")
ROOT = os.path.abspath(os.path.join(B, "..", "..", ".."))
sys.path[:0] = [os.path.join(ROOT, "apps"), os.path.join(ROOT, "packages", "tempera-agent", "src"), os.path.join(ROOT, "packages", "tempera-contracts", "src"), ROOT]
from console.backend.runs import finding_view
J = lambda p: json.load(open(p, encoding="utf8"))
res = {}
for tag in ("p6", "p8"):
    c = collections.Counter(); problems = []
    for t in sorted(os.listdir(f"{B}/raw-{tag}")):
        fv = J(f"{B}/raw-{tag}/{t}/finding-verification.json"); rep = J(f"{B}/raw-{tag}/{t}/report.json")
        weak = rep["customer_sources"]["weaknesses"]
        view = finding_view.build(run_id=t, weaknesses=weak, verification=fv, gateway={"integrity": "verified"}, integrity={"gateway_manifest": "verified"})
        for it in view["items"]:
            c["items"] += 1
            c[f"runtime:{it['runtime_verification_state']}"] += 1; c[f"postrun:{it['postrun_observation_state']}"] += 1
            c["independent_verification_true"] += bool(it["independent_verification"])
            if it["verification_state"] == "verified": problems.append((t, "verification_state verified"))
            if it["verification_state"] != it["runtime_verification_state"]: problems.append((t, "state != runtime"))
    res[tag] = {"counts": dict(c), "problems": problems}
    print(tag, dict(c), "problems:", problems)
json.dump(res, open(os.path.join(HERE, "replay_finding_view.json"), "w"), indent=1)
