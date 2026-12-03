"""Per-case execution-limit flags, read-only from copies of the preserved Run folders (docker cp of /state/runs/<id>).
usage: python derived/make_case_flags.py <dir with BenchmarkTestNNNNN folders> > derived/case-flags.json
Flags are descriptive. They say what happened in the Run, not why detection did or did not occur."""
import glob, json, os, re, sqlite3, sys
from urllib.parse import parse_qsl, urlsplit
root = sys.argv[1]
out = {}
for d in sorted(glob.glob(root + "/BenchmarkTest*")):
    t = os.path.basename(d)
    db = sqlite3.connect("file:" + glob.glob(d + "/agent/runs/*/tasks.sqlite3")[0] + "?mode=ro", uri=True)
    rows = db.execute("select id,state,text,status_reason from nodes where kind='intent' order by id").fetchall()
    done, c = [], {"duplicate_denied_true": 0, "duplicate_denied_value_variant": 0, "duplicate_denied_unclassified": 0,
                   "sensitive_key_refused": 0, "execution_error_other": 0, "scope_refused": 0, "intent_verification_blocked": 0, "intents": len(rows), "done": 0}
    for _id, state, text, reason in rows:
        try:
            j = json.loads(text)
        except Exception:
            j = {}
        ident = None
        if j.get("kind") == "http_get" and j.get("url"):
            u = urlsplit(j["url"]); q = parse_qsl(u.query, keep_blank_values=True)
            ident = ((j.get("method") or "GET").upper(), u.path, tuple(sorted(k for k, _ in q)), tuple(sorted(q)))
        if state == "done":
            c["done"] += 1
            if ident: done.append(ident)
        elif reason == "observation_unavailable:denied" and ident:
            same = [a for a in done if a[:3] == ident[:3]]
            if not same: c["duplicate_denied_unclassified"] += 1
            elif any(a[3] == ident[3] for a in same): c["duplicate_denied_true"] += 1
            else: c["duplicate_denied_value_variant"] += 1
        elif reason == "execution_error":
            # HttpAction.validate refuses a URL query with a credential-like key (state/http_action.py); any other cause stays unconfirmed.
            names = [k.lower() for k, _ in parse_qsl(urlsplit(j.get("url") or "").query, keep_blank_values=True)]
            c["sensitive_key_refused" if any("pass" in n or "pwd" in n or "secret" in n or "token" in n for n in names) else "execution_error_other"] += 1
        elif (reason or "").startswith("policy_restricted"): c["scope_refused"] += 1
        elif reason in ("verification_uncertain", "semantic_conditions_not_met", "verification_failed"): c["intent_verification_blocked"] += 1
    out[t] = c
print(json.dumps(out, indent=1))
