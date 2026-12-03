"""Evaluator re-scoring of the 34 preserved pilot Runs. Reads only preserved data; baseline analysis.py / results-final.json are untouched.

What changed against analysis.py (and why):
  * Findings come from the post-run record (verification-gateway.json) - the stage that saw the Gateway's sealed export - not from the
    in-run record the Console API shows at top level. The CWE the post-run record lost (cwe_id=None) is taken from the in-run
    verdict of the same finding (same list position), never invented.
  * Four evidence levels are kept apart; none is promoted to the next:
      agent_raw          the Agent reported a finding on this case (any state)
      agent_asserted     ... and the Agent marked it confirmed (legacy_status; the Agent's own word, not a review)
      console_accepted   ... and the Console's per-CWE review accepted it (weakness state "confirmed": operator or AI auto-review)
      independent_trace  ... and the Gateway's sealed export matched the request that produced it (provenance + correlation)
      claim_verified     ... and its claim was checked against the stored response by the verification rule (verdict "verified")
  * Two correctness definitions: official_cwe (Finding CWE in the case's expected CWE set) and any_finding (a Finding of any CWE on a
    negative case counts as a false positive; on a positive case it is not credited as detection).
  * Cases are not mixed: not_executed, unsupported_category, not_testable_get_only (input only through a header/cookie, which the product
    cannot send), budget_stopped are reported next to, not inside, the headline counts.
Sample, ground truth and CWE alias set are the frozen ones (sample_paths.json, PROTOCOL.md).
"""
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
ALIAS = {"sqli": {"CWE-89"}, "xss": {"CWE-79"}, "cmdi": {"CWE-78"}, "pathtraver": {"CWE-22", "CWE-23", "CWE-36"}, "ldapi": {"CWE-90"},
         "xpathi": {"CWE-643"}, "securecookie": {"CWE-614"}, "crypto": {"CWE-327"}, "hash": {"CWE-328"}, "weakrand": {"CWE-330"},
         "trustbound": {"CWE-501"}}
UNSUPPORTED = {"crypto", "hash", "weakrand", "trustbound"}        # pre-declared in PROTOCOL.md before any Run
sample = json.load(open(HERE / "sample_paths.json", encoding="utf-8"))["cases"]
base = json.load(open(HERE / "baseline" / "results-final.baseline.json", encoding="utf-8"))
channel = {r["test"]: r.get("channel") for r in base["rows"]}     # input channel read from the case page by analysis.py
term = {r["test"]: r.get("term") for r in base["rows"]}


def load(test, name):
    path = HERE / name.format(t=test)
    return json.load(open(path, encoding="utf-8")) if path.exists() else None


def findings_of(test):
    post = load(test, "raw/{t}/verification-gateway.json") or {}
    shadow = load(test, "raw/{t}/verification-shadow.json") or {}
    weak = load(test, "derived/weaknesses-{t}.json") or {}
    states = {w["id"]: w.get("state") for w in weak.get("weaknesses", [])}
    in_run = shadow.get("results") or []
    out = []
    for index, row in enumerate(post.get("results") or []):
        finding, verdict = row.get("finding") or {}, row.get("verdict") or {}
        if not re.search(re.escape(test) + r"(?!\d)", finding.get("endpoint_key") or ""):
            continue
        cwe = verdict.get("cwe_id") or finding.get("cwe_id")
        if not cwe and index < len(in_run):                       # same position in the in-run record = the same finding
            cwe = (in_run[index].get("verdict") or {}).get("cwe_id")
        out.append({
            "cwe": cwe, "title": finding.get("name"), "claim_type": (finding.get("claim") or {}).get("claim_type"),
            "claim_parameters": (finding.get("claim") or {}).get("parameters"), "endpoint": finding.get("endpoint_key"),
            "agent_asserted": row.get("legacy_status") == "confirmed",
            "console_state": states.get(cwe),
            "console_accepted": states.get(cwe) == "confirmed",
            "independent_trace": verdict.get("evidence_provenance") == "independent_confirmed" and verdict.get("evidence_correlation") == "matched",
            "claim_verified": verdict.get("verdict") == "verified", "refuted": verdict.get("verdict") == "refuted",
            "verdict": verdict.get("verdict"), "reasons": verdict.get("reasons"),
        })
    return out


LEVELS = ("agent_raw", "agent_asserted", "console_accepted", "independent_trace", "claim_verified")


def reached(finding, level):
    return True if level == "agent_raw" else bool(finding[level])


rows = []
for case in sample:
    t = case["test"]
    cj = load(t, "raw/{t}/case.json")
    if not cj:
        rows.append({**case, "executed": False, "class": "not_executed"})
        continue
    fl = findings_of(t)
    ch, tm = channel.get(t), term.get(t)
    klass = ("unsupported_category" if case["category"] in UNSUPPORTED else
             "not_testable_get_only" if ch in ("header", "cookie") else
             "budget_stopped" if tm and "budget" in tm else "testable")
    rows.append({**case, "executed": True, "class": klass, "channel": ch, "termination": tm, "findings": fl})


def count(rs, level, rule):
    """rule: official_cwe -> a finding with the case's CWE; any_finding -> a finding of any CWE."""
    k = dict(TP=0, FP=0, TN=0, FN=0)
    for r in rs:
        fl = [f for f in r["findings"] if reached(f, level) and not f["refuted"]]
        official = any(f["cwe"] in ALIAS[r["category"]] for f in fl)
        # any_finding widens only the false-positive side: a Finding of any CWE on a negative case counts against the product;
        # a positive case is credited only for the case's own CWE under both rules.
        hit = official if (rule == "official_cwe" or r["real"]) else bool(fl)
        k[("TP" if hit else "FN") if r["real"] else ("FP" if hit else "TN")] += 1
    tp, fp, tn, fn = k["TP"], k["FP"], k["TN"], k["FN"]
    rec = tp / (tp + fn) if tp + fn else None
    fpr = fp / (fp + tn) if fp + tn else None
    return {**k, "n": len(rs), "precision": tp / (tp + fp) if tp + fp else None, "recall": rec, "fpr": fpr,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
            "score": (rec - fpr) * 100 if rec is not None and fpr is not None else None}


ex = [r for r in rows if r["executed"]]
groups = {
    "all_executed": ex,
    "headline_supported_and_testable": [r for r in ex if r["class"] == "testable"],
    "unsupported_category": [r for r in ex if r["class"] == "unsupported_category"],
    "not_testable_get_only": [r for r in ex if r["class"] == "not_testable_get_only"],
    "budget_stopped": [r for r in ex if r["class"] == "budget_stopped"],
}
result = {"baseline_preserved": "baseline/results-final.baseline.json (sha256 in baseline/)",
          "coverage": {"sample": len(rows), "executed": len(ex), "not_executed": len(rows) - len(ex),
                       "classes": {k: len(v) for k, v in groups.items()}},
          "levels": {}}
for level in LEVELS:
    result["levels"][level] = {rule: {g: count(rs, level, rule) for g, rs in groups.items()} for rule in ("official_cwe", "any_finding")}
result["per_cwe_agent_raw_official"] = {c: count([r for r in ex if r["category"] == c], "agent_raw", "official_cwe") for c in sorted(ALIAS)}
result["finding_table"] = [{"test": r["test"], "category": r["category"], "real": r["real"], "class": r["class"], **f}
                           for r in ex for f in r["findings"]]
result["rows"] = rows
json.dump(result, open(HERE / "results-v2.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
fmt = lambda d: {k: (round(v, 3) if isinstance(v, float) else v) for k, v in d.items()}
print(json.dumps(result["coverage"]))
for level in LEVELS:
    for rule in ("official_cwe", "any_finding"):
        print(level, rule, "all_executed", fmt(result["levels"][level][rule]["all_executed"]))
print("headline raw/official", fmt(result["levels"]["agent_raw"]["official_cwe"]["headline_supported_and_testable"]))
print("headline raw/any", fmt(result["levels"]["agent_raw"]["any_finding"]["headline_supported_and_testable"]))
