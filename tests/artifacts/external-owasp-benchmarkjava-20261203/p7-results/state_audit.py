"""Report-state consistency audit over the 44 stored p6 Runs (read-only). Checks that the states a reader sees never overstate
what was established. No product code is run; it reads summary.json / report.json / finding-verification.json / verification-*.json."""
import collections, json, os
HERE = os.path.dirname(os.path.abspath(__file__)); RAW = os.path.join(HERE, "..", "raw-p6")
J = lambda p: json.load(open(p, encoding="utf8"))
rows, viol = [], []
cnt = collections.Counter()
for t in sorted(os.listdir(RAW)):
    d = os.path.join(RAW, t); sm = J(f"{d}/summary.json"); rep = J(f"{d}/report.json"); fv = J(f"{d}/finding-verification.json")
    gw = J(f"{d}/verification-gateway.json")
    a = sm.get("assessment") or {}; findings = a.get("findings") or []
    term = sm["termination_reason"]
    cnt[f"termination:{term}"] += 1
    if not findings:
        cnt["no_agent_finding"] += 1
        if term == "goal_completed": cnt["goal_completed_without_finding(no explicit No-Finding conclusion)"] += 1
        if a.get("conclusion") not in (None, "no_finding"): viol.append((t, "no finding but conclusion=" + str(a.get("conclusion"))))
        if term == "no_executable_intent" and sm["status"] != "partial": viol.append((t, "no_executable_intent not partial"))
        if term == "no_executable_intent" and sm.get("goal_success"): viol.append((t, "no_executable_intent with goal_success"))
        continue
    cnt["runs_with_agent_finding"] += 1; cnt["agent_findings"] += len(findings)
    rf = rep["doc"]["findings"]; verd = [(x.get("verdict") or {}).get("verdict") for x in fv.get("findings", [])]
    for i, f in enumerate(findings):
        proof = (rf[i]["proof"]["state"] if i < len(rf) else None)
        v = verd[i] if i < len(verd) else None
        cnt[f"product_proof_state:{proof}"] += 1; cnt[f"independent_verdict:{v}"] += 1
        cnt[f"review:{a.get('review_status')}/{a.get('reviewed_by')}"] += 1
        rows.append({"test": t, "cwe": f.get("cwe_id"), "agent_finding": True, "proof_state": proof,
                     "review_status": a.get("review_status"), "reviewed_by": a.get("reviewed_by"), "independent_verdict": v,
                     "counts_as_confirmed": fv.get("counts_as_confirmed")})
        if v == "verified" and fv.get("counts_as_confirmed") is not True: viol.append((t, "verified but counts_as_confirmed false"))
        if v != "verified" and fv.get("counts_as_confirmed"): viol.append((t, "counts_as_confirmed without verified verdict"))
    if "사람이 검토" not in (a.get("summary") or "") and a.get("reviewed_by") != "ai-auto": viol.append((t, "unreviewed claim without review note"))
out = {"counts": dict(cnt), "findings": rows, "violations_of_expected_layering": viol}
json.dump(out, open(os.path.join(HERE, "state-audit.json"), "w", encoding="utf8"), indent=1, ensure_ascii=False)
print(json.dumps({"counts": out["counts"], "violations": viol}, indent=1, ensure_ascii=False))
