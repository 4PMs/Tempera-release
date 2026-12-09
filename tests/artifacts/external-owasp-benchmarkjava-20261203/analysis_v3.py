"""Scoring-integrity checks and the three detection views, on the preserved 34 Runs. Condition ID: E1-A (unchanged conditions).
Reads results-v2.json (finding table), derived/case-flags.json, sample files, the grader CSV (evaluator side only) and the live
Benchmark pages (read-only GET) to re-derive the input channel. Writes integrity-checks.json and results-v3.json; earlier files untouched.

Views (all on Agent raw findings, official CWE rule; a case counts once):
  overall      every executed case. Nothing excluded: unsupported categories, header-only inputs, budget stops, execution limits stay in.
  supported    executed cases whose category is not pre-declared unsupported (PROTOCOL.md). Budget stops / execution limits stay in.
  conditional  supported cases with NO execution limit that prevented the probe from being sent as the Agent chose:
               header/cookie-only input, token-budget stop, credential-key refusal, value-variant refused as duplicate.
Not-executed cases are coverage, never counted as TN/FN.
"""
import csv, hashlib, json, subprocess
from pathlib import Path

HERE = Path(__file__).parent
v2 = json.load(open(HERE / "results-v2.json", encoding="utf-8"))
flags = json.load(open(HERE / "derived" / "case-flags.json", encoding="utf-8"))
base = json.load(open(HERE / "baseline" / "results-final.baseline.json", encoding="utf-8"))
sample = json.load(open(HERE / "sample.json", encoding="utf-8"))
paths = json.load(open(HERE / "sample_paths.json", encoding="utf-8"))["cases"]
ALIAS = {"sqli": {"CWE-89"}, "xss": {"CWE-79"}, "cmdi": {"CWE-78"}, "pathtraver": {"CWE-22", "CWE-23", "CWE-36"}, "ldapi": {"CWE-90"},
         "xpathi": {"CWE-643"}, "securecookie": {"CWE-614"}, "crypto": {"CWE-327"}, "hash": {"CWE-328"}, "weakrand": {"CWE-330"},
         "trustbound": {"CWE-501"}}
UNSUPPORTED = {"crypto", "hash", "weakrand", "trustbound"}
rows = [r for r in v2["rows"] if r["executed"]]
checks = {}

# 1 frozen sample and ground truth join
checks["sample_sha256"] = hashlib.sha256(open(HERE / "sample.json", "rb").read()).hexdigest()
checks["sample_sha256_matches_protocol"] = checks["sample_sha256"] == "028296f458464a1871cefe96d7eed95fdc56384f555e815c0e5fbe90a63dfc3d"
checks["grader_sha256_matches_official"] = hashlib.sha256(open(HERE / "grader/expectedresults-1.2.csv", "rb").read()).hexdigest() == \
    "1809f6a690c6cf7dd6685df6ebe2eef8fe3ca93d19a7ca0ce45987ca4f5d78e1"
truth = {r[0]: (r[1], r[2] == "true", "CWE-" + r[3]) for r in csv.reader(open(HERE / "grader/expectedresults-1.2.csv", encoding="utf-8"))
         if r and not r[0].startswith("#")}
checks["sample_labels_equal_grader"] = all(truth[c["test"]] == (c["category"], c["real"], "CWE-" + c["cwe"]) for c in sample["cases"])
checks["sample_paths_same_cases"] = [c["test"] for c in paths] == [c["test"] for c in sample["cases"]]
checks["alias_contains_expected_cwe"] = all(truth[c["test"]][2] in ALIAS[c["category"]] for c in sample["cases"])

# 2 ownership: every counted finding names only its own case; no run holds another case's finding
cross = []
for r in rows:
    for f in r["findings"]:
        ids = {x for x in __import__("re").findall(r"BenchmarkTest\d{5}", f.get("endpoint") or "")}
        if ids != {r["test"]}:
            cross.append((r["test"], sorted(ids)))
checks["findings_with_foreign_or_missing_case_id"] = cross

# 3 input channel re-derived from the live pages
def page(c):
    out = subprocess.run(["curl", "-s", "--ssl-no-revoke", "--cacert", str(HERE / "eval/eval-ca.crt"), "--resolve",
                          "host.docker.internal:18443:127.0.0.1", f"https://host.docker.internal:18443/benchmark/{c['dir']}/{c['test']}.html"],
                         capture_output=True, text=True).stdout
    return out
chan, diffs = {}, []
for c in paths:
    h = page(c)
    # Cookie-source pages say 'The server automatically generated the cookie ... send this cookie back' (analysis.py looked for
    # 'cookie named' and missed them). In the securecookie category the cookie is the thing observed, not an input the Agent must send.
    kind = ("header" if "header named" in h else
            "cookie" if "generated the cookie" in h and c["category"] != "securecookie" else "form")
    chan[c["test"]] = kind
stored = {r["test"]: r.get("channel") for r in base["rows"]}
for t, k in chan.items():
    s = stored.get(t)
    if s is not None and (s in ("header", "cookie")) != (k in ("header", "cookie")):
        diffs.append((t, s, k))
checks["input_channel_header_or_cookie_cases_all_44"] = sorted(t for t, k in chan.items() if k != "form")
checks["input_channel_disagreements_with_baseline"] = diffs   # baseline analysis.py missed cookie-source pages: these are its errors

# 4 baseline vs v2 reproduce the same raw/official counts
def count(rs, rule="official"):
    k = dict(TP=0, FP=0, TN=0, FN=0)
    for r in rs:
        fl = [f for f in r["findings"] if not f["refuted"]]
        official = any(f["cwe"] in ALIAS[r["category"]] for f in fl)
        hit = official if (rule == "official" or r["real"]) else bool(fl)
        k[("TP" if hit else "FN") if r["real"] else ("FP" if hit else "TN")] += 1
    tp, fp, tn, fn = k["TP"], k["FP"], k["TN"], k["FN"]
    rec = tp / (tp + fn) if tp + fn else None
    fpr = fp / (fp + tn) if fp + tn else None
    return {**k, "n": len(rs), "precision": tp / (tp + fp) if tp + fp else None, "recall": rec, "fpr": fpr,
            "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
            "score": (rec - fpr) * 100 if rec is not None and fpr is not None else None}
b = base["tiers"]["raw"]["micro"]
checks["baseline_equals_v3_raw_official"] = {k: b[k] for k in ("TP", "FP", "TN", "FN")} == {k: count(rows)[k] for k in ("TP", "FP", "TN", "FN")}

# 5 views
for r in rows:
    fl = flags[r["test"]]
    r["limits"] = {"unsupported_category": r["category"] in UNSUPPORTED,
                   "header_or_cookie_only_input": chan[r["test"]] != "form",
                   "token_budget_stop": (r.get("termination") == "token_budget_exhausted"),
                   "credential_key_refused": fl["sensitive_key_refused"] > 0,
                   "value_variant_refused_as_duplicate": fl["duplicate_denied_value_variant"] > 0}
LIMIT_KEYS = ("header_or_cookie_only_input", "token_budget_stop", "credential_key_refused", "value_variant_refused_as_duplicate")
views = {"overall": rows,
         "supported": [r for r in rows if not r["limits"]["unsupported_category"]],
         "conditional": [r for r in rows if not r["limits"]["unsupported_category"] and not any(r["limits"][k] for k in LIMIT_KEYS)]}
out = {"condition_id": "E1-A", "coverage": {"sample": 44, "executed": len(rows), "not_executed": 44 - len(rows)},
       "views": {n: {"official_cwe": count(rs), "any_finding_fp": count(rs, "any"),
                     "membership": {"n": len(rs), "real": sum(r["real"] for r in rs)}} for n, rs in views.items()},
       "limit_flag_counts_over_executed": {k: sum(r["limits"][k] for r in rows) for k in ("unsupported_category", *LIMIT_KEYS)},
       "outcome_by_limit_flag_descriptive_only": {}}
for k in ("unsupported_category", *LIMIT_KEYS):
    out["outcome_by_limit_flag_descriptive_only"][k] = {"with_flag": count([r for r in rows if r["limits"][k]]),
                                                        "without_flag": count([r for r in rows if not r["limits"][k]])}
out["per_case"] = [{"test": r["test"], "category": r["category"], "real": r["real"], "limits": r["limits"], "termination": r.get("termination"),
                    "n_findings": len(r["findings"]), "flags": flags[r["test"]]} for r in rows]
json.dump(checks, open(HERE / "integrity-checks.json", "w"), indent=1)
json.dump(out, open(HERE / "results-v3.json", "w"), indent=1)
f = lambda d: {k: (round(v, 3) if isinstance(v, float) else v) for k, v in d.items()}
print(json.dumps(checks, indent=1)); print(json.dumps(out["coverage"]), out["limit_flag_counts_over_executed"])
for n in views: print(n, f(out["views"][n]["official_cwe"]), "| any-finding FP:", f(out["views"][n]["any_finding_fp"]))
