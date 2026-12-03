"""Run-to-run agreement across three independent product Runs of the same cases: p5 (f1ad073, 34 cases), p6 (4eb4d26), p8 (e8996e6).
Outcome = scorer's own `tiers.raw` + sample label. Read-only."""
import json, os, itertools, collections
B = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
J = lambda p: json.load(open(os.path.join(B, p), encoding="utf8"))
R = {"p5": J("results-final.json")["rows"], "p6": J("p6-results/results-final.json")["rows"], "p8": J("p8-results/results-final-p8.json")["rows"]}
R = {k: {r["test"]: r for r in v if r.get("executed")} for k, v in R.items()}
def outcome(r): return (("TP" if r["tiers"]["raw"] else "FN") if r["real"] else ("FP" if r["tiers"]["raw"] else "TN"))
def reqs(r): return {(m, u.split("?")[0]) for m, u, *_ in r.get("requests", [])}
def full(r): return {(m, u) for m, u, *_ in r.get("requests", [])}
out = {}
for a, b in itertools.combinations(("p5", "p6", "p8"), 2):
    common = sorted(set(R[a]) & set(R[b])); n = len(common)
    same_out = sum(outcome(R[a][t]) == outcome(R[b][t]) for t in common)
    same_det = sum(bool(R[a][t]["tiers"]["raw"]) == bool(R[b][t]["tiers"]["raw"]) for t in common)
    same_term = sum(R[a][t]["term"] == R[b][t]["term"] for t in common)
    same_reqs = sum(full(R[a][t]) == full(R[b][t]) for t in common)
    same_path = sum(reqs(R[a][t]) == reqs(R[b][t]) for t in common)
    jac = sum(len(full(R[a][t]) & full(R[b][t])) / max(1, len(full(R[a][t]) | full(R[b][t]))) for t in common) / n
    out[f"{a}-{b}"] = {"n": n, "same_outcome": same_out, "same_positive_flag": same_det, "same_termination": same_term, "identical_request_set": same_reqs,
                       "identical_request_paths_ignoring_query": same_path, "mean_jaccard_requests": round(jac, 2)}
    print(a, b, out[f"{a}-{b}"])
# per-case triplet for the 34 common
tri = {}
for t in sorted(set(R["p5"]) & set(R["p6"]) & set(R["p8"])):
    tri[t] = [outcome(R[k][t]) for k in ("p5", "p6", "p8")]
flips = {t: v for t, v in tri.items() if len(set(v)) > 1}
print("cases (34 common) whose outcome differs in at least one of the three Runs:", len(flips), "of", len(tri))
for t, v in flips.items(): print("  ", t, R["p8"][t]["category"], v)
sc = {k: collections.Counter(outcome(r) for r in R[k].values()) for k in R}
print({k: dict(v) for k, v in sc.items()})
# on the 34 common cases only
for k in ("p5", "p6", "p8"):
    c = collections.Counter(outcome(R[k][t]) for t in tri); tp, fp, tn, fn = (c[x] for x in ("TP", "FP", "TN", "FN"))
    print(k, "34 common:", dict(c), "recall", round(tp / (tp + fn), 3), "fpr", round(fp / (fp + tn), 3))
json.dump({"pairwise": out, "triplets_34": tri}, open(os.path.join(B, "p8-results", "rca", "variance.json"), "w"), indent=1)
