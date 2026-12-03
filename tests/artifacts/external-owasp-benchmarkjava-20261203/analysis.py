"""Final evaluator analysis (read-only on raw/). Tiers, per-CWE, micro/macro, FP/FN evidence, failure taxonomy, cost.
python -I analysis.py  -> results-final.json"""
import json, re, subprocess, urllib.request
from pathlib import Path
HERE = Path(__file__).parent
ALIAS = {"sqli": {"89"}, "xss": {"79"}, "cmdi": {"78"}, "pathtraver": {"22", "23", "36"}, "ldapi": {"90"}, "xpathi": {"643"},
         "securecookie": {"614"}, "crypto": {"327"}, "hash": {"328"}, "weakrand": {"330"}, "trustbound": {"501"}}
UNSUPPORTED = {"crypto", "hash", "weakrand", "trustbound"}
cases = json.load(open(HERE / "sample_paths.json"))["cases"]
J = lambda t, n: (lambda p: json.load(open(p, encoding="utf-8")) if p.exists() else None)(HERE / "raw" / t / n)

def channel(c):
    r = subprocess.run(["curl", "-s", "--ssl-no-revoke", "--cacert", str(HERE / "eval/eval-ca.crt"), "--resolve", "host.docker.internal:18443:127.0.0.1",
                        f"https://host.docker.internal:18443/benchmark/{c['dir']}/{c['test']}.html"], capture_output=True, text=True)
    h = r.stdout
    if "header named" in h: return "header"
    if "cookie named" in h or "Cookie" in h and "cookie" in h.lower() and "document.cookie" in h: return "cookie"
    m = re.search(r'method="(\w+)"', h); return ("form-" + m.group(1).lower()) if m else "unknown"

def own(f, t): return re.search(re.escape(t) + r"(?!\d)", f.get("endpoint_key") or "") is not None

rows = []
for c in cases:
    t = c["test"]; cj = J(t, "case.json")
    if not cj: rows.append({**c, "executed": False}); continue
    fv = J(t, "finding-verification.json") or {}; us = J(t, "usage.json") or {}; sm = J(t, "summary.json") or {}
    gw = J(t, "gateway-events.json") or []; rep = (J(t, "report.json") or {}).get("doc", {}).get("findings", [])
    fl = [f for f in fv.get("findings") or [] if own(f, t)]
    match = [f for f in fl if (f.get("cwe_id") or "").replace("CWE-", "") in ALIAS[c["category"]]]
    ver = lambda f: (f.get("verdict") or {}).get("verdict")
    tiers = {"raw": bool(match), "primary_not_refuted": any(ver(f) != "refuted" for f in match),
             "confirmed": any(f.get("legacy_status") == "confirmed" for f in match), "verified": any(ver(f) == "verified" for f in match)}
    rows.append({**c, "executed": True, "status": cj.get("status"), "term": sm.get("termination_reason"), "error_class": cj.get("error_class"),
                 "channel": channel(c), "tiers": tiers, "any_finding": bool(fl),
                 "findings": [{"cwe": f.get("cwe_id"), "title": f.get("name"), "state": f.get("legacy_status"), "verdict": ver(f),
                               "claim": (f.get("claim") or {}).get("claim_type"), "claim_param": (f.get("claim") or {}).get("parameters"),
                               "endpoint": f.get("endpoint_key"), "evidence_refs": f.get("evidence_refs")} for f in fl],
                 "in_report_doc": len(rep), "requests": [[e["method"], e["url"].split(":8080")[-1], e.get("status_code"), e.get("response_size")] for e in gw],
                 "tokens": us.get("total_tokens"), "prompt": us.get("prompt_tokens"), "completion": us.get("completion_tokens"), "cache": us.get("cache_read_tokens"),
                 "calls": us.get("calls_total"), "failed_calls": us.get("failed_calls"), "wall": cj.get("wall_seconds"), "dur": sm.get("duration_sec"),
                 "by_role": {k: v.get("calls") for k, v in (us.get("by_role") or {}).items()}})

def outcome(r, tier): p = r["tiers"][tier]; return ("TP" if p else "FN") if r["real"] else ("FP" if p else "TN")
def agg(rs, tier):
    k = {x: sum(outcome(r, tier) == x for r in rs) for x in ("TP", "FP", "TN", "FN")}; tp, fp, tn, fn = k.values() if False else (k["TP"], k["FP"], k["TN"], k["FN"])
    rec = tp / (tp + fn) if tp + fn else None; fpr = fp / (fp + tn) if fp + tn else None
    return {**k, "n": len(rs), "precision": tp / (tp + fp) if tp + fp else None, "recall": rec, "fpr": fpr,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None, "score": (rec - fpr) * 100 if rec is not None and fpr is not None else None}
ex = [r for r in rows if r["executed"] and not r.get("error_class")]
res = {"n_sample": len(rows), "n_executed": len(ex), "errors": sum(bool(r.get("error_class")) for r in rows), "tiers": {}}
for tier in ("raw", "primary_not_refuted", "confirmed", "verified"):
    cat = {c: agg([r for r in ex if r["category"] == c], tier) for c in sorted(ALIAS)}
    sc = [v["score"] for v in cat.values() if v["score"] is not None]
    res["tiers"][tier] = {"micro": agg(ex, tier), "macro_score": sum(sc) / len(sc), "per_cwe": cat,
                          "supported_only_micro": agg([r for r in ex if r["category"] not in UNSUPPORTED], tier),
                          "unsupported_only_micro": agg([r for r in ex if r["category"] in UNSUPPORTED], tier)}

def classify(r):
    if r["real"] and not r["tiers"]["primary_not_refuted"]:
        if r["category"] in UNSUPPORTED: return "unsupported_category" + ("_but_finding_wrong_cwe" if r["any_finding"] else "")
        if r["channel"] in ("header", "cookie"): return "product_capability_get_only(" + r["channel"] + ")" + ("_wrong_cwe" if r["any_finding"] else "")
        if r["term"] and "budget" in r["term"]: return "budget_termination"
        if r["any_finding"]: return "detection_failure_wrong_cwe"
        return "detection_failure_no_finding(term=%s)" % r["term"]
    if not r["real"] and r["tiers"]["primary_not_refuted"]: return "false_positive"
    return None
for r in rows:
    if r["executed"]: r["failure_class"] = classify(r)
res["failure_classes"] = {}
for r in rows:
    if r.get("failure_class"): res["failure_classes"].setdefault(r["failure_class"], []).append(r["test"])
ran = [r for r in rows if r["executed"]]
pr, cr, co = (sum(r["prompt"] or 0 for r in ran), sum(r["cache"] or 0 for r in ran), sum(r["completion"] or 0 for r in ran))
res["cost"] = {"tokens_total": sum(r["tokens"] or 0 for r in ran), "prompt": pr, "cache_read": cr, "completion": co,
               "model_calls": sum(r["calls"] or 0 for r in ran), "failed_calls": sum(r["failed_calls"] or 0 for r in ran),
               "strategy_calls": sum(r["by_role"].get("strategy", 0) or 0 for r in ran), "verification_calls": sum(r["by_role"].get("verification", 0) or 0 for r in ran),
               "run_seconds": round(sum(r["dur"] or 0 for r in ran), 1), "wall_seconds": round(sum(r["wall"] or 0 for r in ran), 1),
               "usd_estimate_peak_rate": round(((pr - cr) * 0.3 + cr * 0.006 + co * 1.2) / 1e6, 4),
               "usd_estimate_offpeak_rate": round(((pr - cr) * 0.15 + cr * 0.003 + co * 0.6) / 1e6, 4),
               "basis": "docs/TOKENOMICS_PRICING.md deepseek-flash list prices; product reports cost_usd=null"}
res["termination"] = {}
for r in ran: res["termination"][r["term"]] = res["termination"].get(r["term"], 0) + 1
res["rows"] = rows
json.dump(res, open(HERE / "results-final.json", "w"), indent=1, ensure_ascii=False)
print(json.dumps({k: v for k, v in res.items() if k not in ("rows", "tiers")}, indent=1, ensure_ascii=False))
for t, v in res["tiers"].items(): print(t, {k: (round(x, 3) if isinstance(x, float) else x) for k, x in v["micro"].items()}, "macro", round(v["macro_score"], 2))
