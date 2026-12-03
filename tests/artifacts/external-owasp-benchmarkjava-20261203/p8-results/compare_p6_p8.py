"""Same-sample comparison of two stored product Runs (p6 = 4eb4d26, p8 = e8996e6). Read-only. Product results only:
no offline relabel, no model re-analysis. Scoring numbers come from the unchanged analysis.py (see results-p8.txt)."""
import glob, json, os, collections
B = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
J = lambda p: json.load(open(p, encoding="utf8"))
S = {c["test"]: c for c in J(os.path.join(B, "sample.json"))["cases"]}
def LP(p):
    return glob.glob(os.path.abspath(p))
def collect(tag):
    raw, st = os.path.join(B, f"raw-{tag}"), os.path.join(B, f"state-{tag}")
    m = collections.Counter(); per = {}
    for t in sorted(S):
        sm = J(f"{raw}/{t}/summary.json"); us = J(f"{raw}/{t}/usage.json"); cs = J(f"{raw}/{t}/case.json")
        a = sm.get("assessment") or {}; f = a.get("findings") or []
        fv = J(f"{raw}/{t}/finding-verification.json")
        pe = LP(f"{st}/{t}/agent/runs/*/planner-errors/*.json")
        sr = us["by_role"].get("strategy", {}); vr = us["by_role"].get("verification", {})
        m["planner_rejected_tool_calls"] += len(pe); m["planner_calls"] += sr.get("calls", 0)
        m["tokens_total"] += us["total_tokens"]; m["tokens_planner"] += sr.get("total_tokens", 0); m["tokens_verification"] += vr.get("total_tokens", 0)
        m["run_seconds"] += sm.get("duration_sec") or 0; m["wall_seconds"] += cs.get("wall_seconds") or 0
        m["term:" + str(sm["termination_reason"])] += 1
        m["agent_reported_findings"] += len(f)
        m["ai_accepted_runs"] += int(a.get("review_status") == "accepted" and a.get("reviewed_by") == "ai-auto" and bool(f))
        m["independently_verified"] += sum((x.get("verdict") or {}).get("verdict") == "verified" for x in fv.get("findings", []))
        m["inconclusive"] += sum((x.get("verdict") or {}).get("verdict") == "inconclusive" for x in fv.get("findings", []))
        m["env_or_api_error_cases"] += int(cs.get("status") == "not_started" or bool(cs.get("harness_stopped")) or any(v != 200 for v in (cs.get("api_http") or {}).values()))
        m["run_error_field_set"] += int(bool(sm.get("error")))
        m["failed_model_calls"] += us.get("failed_calls", 0)
        per[t] = {"term": sm["termination_reason"], "tokens": us["total_tokens"], "findings": [x.get("cwe_id") for x in f]}
    return dict(m), per
out = {}
for tag in ("p6", "p8"): out[tag], out[tag + "_per_case"] = collect(tag)
json.dump(out, open(os.path.join(B, "p8-results", "compare_p6_p8.json"), "w", encoding="utf8"), indent=1)
keys = sorted(set(out["p6"]) | set(out["p8"]))
for k in keys: print(f"{k:34} p6={out['p6'].get(k,0):>10}  p8={out['p8'].get(k,0):>10}")
