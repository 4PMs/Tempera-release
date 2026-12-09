"""Exact McNemar (two-sided, binomial on discordant pairs) for the paired p6/p8 outcomes of the same 44 cases.
Uses the scorer's own per-case flag (`tiers.raw`) from results-final.json files; scoring itself is not changed."""
import json, os
from scipy.stats import binomtest, fisher_exact
B = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
J = lambda p: {r["test"]: r for r in json.load(open(os.path.join(B, p), encoding="utf8"))["rows"] if r.get("executed")}
a, b = J("p6-results/results-final.json"), J("p8-results/results-final-p8.json")
def mcnemar(pairs, label):
    x = sum(1 for p, q in pairs if p and not q); y = sum(1 for p, q in pairs if q and not p)   # discordant both ways
    n = x + y; p = 1.0 if n == 0 else binomtest(min(x, y), n, 0.5, alternative="two-sided").pvalue
    # smallest p reachable with this many discordant pairs (all in one direction)
    pmin = 1.0 if n == 0 else binomtest(0, n, 0.5).pvalue
    return {"label": label, "pairs": len(pairs), "only_p6": x, "only_p8": y, "p_exact": round(p, 4), "p_min_reachable_with_n_discordant": round(pmin, 4)}
real = sorted(t for t in a if a[t]["real"]); safe = sorted(t for t in a if not a[t]["real"])
pos = lambda r: bool(r["tiers"]["raw"])
out = {
 "recall (22 vulnerable cases; positive = detected)": mcnemar([(pos(a[t]), pos(b[t])) for t in real], "detected in p6 only / p8 only"),
 "false positive (22 safe cases; positive = FP)": mcnemar([(pos(a[t]), pos(b[t])) for t in safe], "FP in p6 only / p8 only"),
 "correct classification (all 44, TP or TN)": mcnemar([((pos(a[t]) == a[t]["real"]), (pos(b[t]) == b[t]["real"])) for t in sorted(a)], "correct in p6 only / p8 only"),
}
# unpaired Fisher results reported earlier, for contrast
out["fisher_unpaired_recall_5of22_vs_3of22"] = round(fisher_exact([[5, 17], [3, 19]])[1], 3)
out["fisher_unpaired_fpr_1of22_vs_5of22"] = round(fisher_exact([[1, 21], [5, 17]])[1], 3)
json.dump(out, open(os.path.join(B, "p8-results", "semantics", "mcnemar.json"), "w"), indent=1)
for k, v in out.items(): print(k, v)
