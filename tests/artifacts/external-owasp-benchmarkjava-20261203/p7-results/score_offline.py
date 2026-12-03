"""Score stored DeepSeek findings (as emitted in the p6 Runs) and offline model outputs against the frozen sample labels.
Same rule as ../score.py primary metric: a case is positive iff some finding's CWE equals the case CWE.
OFFLINE ANALYSIS ACCURACY ONLY - not a live vulnerability-detection result."""
import json, os, sys, collections
HERE = os.path.dirname(os.path.abspath(__file__)); BASE = os.path.join(HERE, "..")
sys.path[:0] = [HERE]
from refine_cwe import refine_cwe
J = lambda p: json.load(open(p, encoding="utf8"))
cases = {c["test"]: c for c in J(os.path.join(BASE, "sample.json"))["cases"]}

def deepseek(refine=False):
    out = {}
    for t in cases:
        sm = J(os.path.join(BASE, "raw-p6", t, "summary.json")); fs = (sm.get("assessment") or {}).get("findings") or []
        out[t] = [{"cwe": refine_cwe(f.get("cwe_id"), f.get("title"), f.get("summary")) if refine else f.get("cwe_id"),
                   "title": f.get("title")} for f in fs]
    return out

def models():
    d = os.path.join(HERE, "model-outputs"); r = {}
    if os.path.isdir(d):
        for f in sorted(os.listdir(d)):
            if f.endswith(".json"):
                r[f[:-5]] = {t: v.get("findings", []) for t, v in J(os.path.join(d, f))["cases"].items()}
    return r

def score(pred):
    tp = fp = tn = fn = 0; wrong_cwe_on_real = off_target_on_real = fp_cases = 0; nf = 0; per = collections.defaultdict(lambda: [0, 0])
    for t, c in cases.items():
        fs = pred.get(t, []); nf += len(fs)
        hit = any((f.get("cwe") or "").replace("CWE-", "") == c["cwe"] for f in fs)
        if c["real"]:
            if hit: tp += 1
            else:
                fn += 1
                if fs: wrong_cwe_on_real += 1
        else:
            if hit: fp += 1
            else: tn += 1
        any_f = bool(fs)
        per[c["category"]][0] += 1; per[c["category"]][1] += int(hit if c["real"] else 0)
    p = tp / (tp + fp) if tp + fp else None; r = tp / (tp + fn); fpr = fp / (fp + tn)
    return {"TP": tp, "FP": fp, "TN": tn, "FN": fn, "precision": None if p is None else round(p, 3), "recall": round(r, 3),
            "fpr": round(fpr, 3), "findings_total": nf, "fn_with_some_other_cwe_finding": wrong_cwe_on_real}

res = {"deepseek_flash_as_run (stored, agentic, 1 run)": score(deepseek()),
       "OFFLINE RELABEL ONLY (not detection): stored DeepSeek findings with parent->child CWE relabel": score(deepseek(True))}
for m, pred in models().items(): res[f"{m} (offline one-shot over stored observations)"] = score(pred)
json.dump(res, open(os.path.join(HERE, "offline-model-comparison.json"), "w", encoding="utf8"), indent=1)
for k, v in res.items(): print(k, json.dumps(v))
