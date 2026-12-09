"""Evaluator-side holdout selection for Iteration 1. Frozen BEFORE any fix is evaluated against it.
Same stratification as sample_select.py (2 real + 2 negative per category), but excludes every test
name already in sample.json (the Development/Regression set), so the holdout has never been seen
by any prior Run, RCA, or scoring pass in this repo. The grader file is read here only; it is never
given to the agent. Run once; holdout.json is then frozen and must not be iterated on."""
import csv, json, random, hashlib
dev = {c["test"] for c in json.load(open("sample.json"))["cases"]}
rows = [r for r in csv.reader(open("grader/expectedresults-1.2.csv", encoding="utf-8")) if r and not r[0].startswith("#")]
by = {}
for name, cat, real, cwe in rows:
    if name in dev:
        continue
    by.setdefault((cat, real == "true"), []).append((name, cwe))
rng = random.Random(20261204)  # new seed, distinct from sample.json's 20261203
holdout = []
for cat in sorted({c for c, _ in by}):
    for real in (True, False):
        pool = by.get((cat, real), [])
        if len(pool) < 2:
            continue
        for name, cwe in sorted(rng.sample(sorted(pool), 2)):
            holdout.append({"test": name, "category": cat, "cwe": cwe, "real": real})
order = sorted(holdout, key=lambda s: (s["test"][-2:], s["category"]))
rng.shuffle(order)
out = {"seed": 20261204, "n": len(order), "excluded_dev_set_n": len(dev), "total_rows": len(rows), "cases": order}
json.dump(out, open("holdout.json", "w"), indent=1)
print(len(order), hashlib.sha256(open("holdout.json", "rb").read()).hexdigest())
