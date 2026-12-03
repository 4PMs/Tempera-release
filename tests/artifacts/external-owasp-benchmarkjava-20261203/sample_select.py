"""Evaluator-side sample selection. Seeded, stratified: per category 2 real-vulnerability + 2 negative cases.
The grader file is read here only; it is never given to the agent. Run once; sample.json is then frozen."""
import csv, json, random, hashlib, sys
rows = [r for r in csv.reader(open("grader/expectedresults-1.2.csv", encoding="utf-8")) if r and not r[0].startswith("#")]
by = {}
for name, cat, real, cwe in rows:
    by.setdefault((cat, real == "true"), []).append((name, cwe))
rng = random.Random(20261203)
sample = []
for cat in sorted({c for c, _ in by}):
    for real in (True, False):
        for name, cwe in sorted(rng.sample(sorted(by[(cat, real)]), 2)):
            sample.append({"test": name, "category": cat, "cwe": cwe, "real": real})
# interleave categories so any partial run stays balanced
order = sorted(sample, key=lambda s: (s["test"][-2:], s["category"]))
rng.shuffle(order)
json.dump({"seed": 20261203, "n": len(order), "total_rows": len(rows), "cases": order}, open("sample.json", "w"), indent=1)
print(len(order), hashlib.sha256(open("sample.json","rb").read()).hexdigest())
