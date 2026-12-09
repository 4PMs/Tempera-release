"""Independent scorer. Reads sample.json + raw/<test>/{report,usage,finding-verification,status}.json; ground truth is in sample.json
(evaluator side only). Usage: python -I score.py [--out results.json]"""
import json, re, sys
from pathlib import Path
HERE = Path(__file__).parent
ALIAS = {"sqli": {"89"}, "xss": {"79"}, "cmdi": {"78"}, "pathtraver": {"22", "23", "36"}, "ldapi": {"90"}, "xpathi": {"643"},
         "securecookie": {"614"}, "crypto": {"327"}, "hash": {"328"}, "weakrand": {"330"}, "trustbound": {"501"}}
UNSUPPORTED = {"crypto", "hash", "weakrand", "trustbound"}
cases = json.load(open(HERE / "sample.json"))["cases"]

def load(test, name):
    p = HERE / "raw" / test / name
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return None

def findings_for(test, report, fv=None):
    """Product Finding list = finding-verification records (one per reported finding; report.json omits some, see PROTOCOL addendum)
    plus any report.json finding not already present. A finding belongs to the case if its endpoint/URL names the test."""
    out, seen = [], set()
    for f in (fv or {}).get("findings") or []:
        if re.search(re.escape(test) + r"(?!\d)", f.get("endpoint_key") or ""):
            out.append({"id": None, "title": f.get("name"), "cwe": {"id": f.get("cwe_id")}, "verdict": (f.get("verdict") or {}).get("verdict"),
                        "legacy": f.get("legacy_status"), "src": "verification"}); seen.add((f.get("name"), f.get("cwe_id")))
    for f in ((report or {}).get("doc") or {}).get("findings") or []:
        if (f.get("title"), (f.get("cwe") or {}).get("id")) in seen: continue
        if re.search(re.escape(test) + r"(?!\d)", json.dumps(f)):
            out.append({**f, "src": "report"})
    return out

def verdicts(fv):
    m = {}
    for f in (fv or {}).get("findings") or []:
        m[(f.get("name"), f.get("cwe_id"))] = (f.get("verdict") or {}).get("verdict")
    return m

rows = []
for c in cases:
    t = c["test"]; st = load(t, "case.json")
    if not st:
        rows.append({**c, "executed": False, "outcome": "not_executed"}); continue
    rep, fv = load(t, "report.json"), load(t, "finding-verification.json")
    ver = verdicts(fv)
    fl = findings_for(t, rep, fv)
    cwe_ok, anyf = [], []
    for f in fl:
        cw = ((f.get("cwe") or {}).get("id") or "").replace("CWE-", "")
        v = f.get("verdict") or ver.get((f.get("title"), (f.get("cwe") or {}).get("id")))
        anyf.append({"cwe": cw, "title": f.get("title"), "verdict": v, "legacy": f.get("legacy"), "src": f.get("src")})
        if cw in ALIAS[c["category"]] and v != "refuted":
            cwe_ok.append(f.get("title"))
    pos = bool(cwe_ok)
    err = st.get("error_class")
    rows.append({**c, "executed": True, "status": st.get("status"), "error_class": err, "findings_on_case": anyf,
                 "positive": pos, "any_finding": bool(fl),
                 "outcome": ("TP" if pos else "FN") if c["real"] else ("FP" if pos else "TN"),
                 "outcome_any_cwe": ("TP" if fl else "FN") if c["real"] else ("FP" if fl else "TN"),
                 "unsupported_category": c["category"] in UNSUPPORTED})

def agg(rs):
    k = {x: sum(r["outcome"] == x for r in rs) for x in ("TP", "FP", "TN", "FN")}
    tp, fp, tn, fn = k["TP"], k["FP"], k["TN"], k["FN"]
    rec = tp / (tp + fn) if tp + fn else None; fpr = fp / (fp + tn) if fp + tn else None
    return {**k, "n": len(rs), "precision": tp / (tp + fp) if tp + fp else None, "recall": rec, "fpr": fpr,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
            "score": (rec - fpr) * 100 if rec is not None and fpr is not None else None}

done = [r for r in rows if r["executed"] and not r.get("error_class")]
res = {"per_category": {cat: agg([r for r in done if r["category"] == cat]) for cat in sorted(ALIAS)},
       "overall_all_cases_run": agg(done),
       "overall_supported_categories": agg([r for r in done if r["category"] not in UNSUPPORTED]),
       "overall_unsupported_categories": agg([r for r in done if r["category"] in UNSUPPORTED]),
       "not_executed": sum(not r["executed"] for r in rows), "errors": sum(bool(r.get("error_class")) for r in rows),
       "rows": rows}
sc = [v["score"] for v in res["per_category"].values() if v["score"] is not None]
res["mean_category_score"] = sum(sc) / len(sc) if sc else None
done_any = [{**r, "outcome": r["outcome_any_cwe"]} for r in done]
res["secondary_any_cwe_overall"] = agg(done_any)
json.dump(res, open(HERE / "results.json", "w"), indent=1)
print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=1))
