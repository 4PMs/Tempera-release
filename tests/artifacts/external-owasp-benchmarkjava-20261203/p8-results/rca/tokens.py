"""Token / call audit p6 vs p8 from stored usage.json (read-only)."""
import json, os, collections
B = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
J = lambda p: json.load(open(p, encoding="utf8"))
S = sorted(c["test"] for c in J(os.path.join(B, "sample.json"))["cases"])
def load(tag):
    r = {}
    for t in S:
        u = J(f"{B}/raw-{tag}/{t}/usage.json"); sm = J(f"{B}/raw-{tag}/{t}/summary.json")
        r[t] = {"u": u, "term": sm["termination_reason"], "steps": sm["steps"], "dur": sm.get("duration_sec")}
    return r
D = {"p6": load("p6"), "p8": load("p8")}
def agg(tag):
    a = collections.defaultdict(lambda: collections.Counter())
    for t, v in D[tag].items():
        for role, x in v["u"]["by_agent"].items():
            for k in ("calls", "prompt_tokens", "completion_tokens", "total_tokens", "cache_read_tokens", "failed_calls", "retries"):
                a[role][k] += x.get(k) or 0
        a["ALL"]["total_tokens"] += v["u"]["total_tokens"]; a["ALL"]["prompt_tokens"] += v["u"]["prompt_tokens"]
        a["ALL"]["completion_tokens"] += v["u"]["completion_tokens"]; a["ALL"]["cache_read_tokens"] += v["u"].get("cache_read_tokens") or 0
        a["ALL"]["calls"] += v["u"]["calls_total"]
    return a
for tag in ("p6", "p8"):
    print(tag)
    for role, c in agg(tag).items(): print("  ", role, dict(c))
# delta decomposition by case and by termination class
rows = []
for t in S:
    a, b = D["p6"][t], D["p8"][t]
    rows.append((b["u"]["total_tokens"] - a["u"]["total_tokens"], t, a["term"], b["term"], a["u"]["total_tokens"], b["u"]["total_tokens"], a["u"]["calls_total"], b["u"]["calls_total"]))
rows.sort()
print("total delta", sum(r[0] for r in rows))
print("largest increases"); [print("  ", r) for r in rows[-8:]]
print("largest decreases"); [print("  ", r) for r in rows[:5]]
cls = collections.defaultdict(lambda: [0, 0, 0])
for r in rows:
    k = ("budget_p8" if r[3] == "token_budget_exhausted" else "other"); cls[k][0] += r[0]; cls[k][1] += 1
print({k: v[:2] for k, v in cls.items()})
trans = collections.Counter((r[2], r[3]) for r in rows if r[2] != r[3]); print(trans)
# calls per executed step
for tag in ("p6", "p8"):
    st = sum(v["steps"] for v in D[tag].values()); pc = sum(v["u"]["by_agent"]["planner"]["calls"] for v in D[tag].values())
    print(tag, "steps", st, "planner calls", pc, "calls/step", round(pc / st, 2), "avg planner prompt/call", round(sum(v["u"]["by_agent"]["planner"]["prompt_tokens"] for v in D[tag].values()) / pc))
