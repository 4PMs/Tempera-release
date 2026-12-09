"""In-run (shadow) verdict vs post-run Gateway verdict, p6 and p8, from finding-verification.json (read-only)."""
import json, os, collections
B = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..")
J = lambda p: json.load(open(p, encoding="utf8"))
S = {c["test"]: c for c in J(os.path.join(B, "sample.json"))["cases"]}
AL = {"sqli": {"89"}, "xss": {"79"}, "cmdi": {"78"}, "pathtraver": {"22", "23", "36"}, "ldapi": {"90"}, "xpathi": {"643"}, "securecookie": {"614"}, "crypto": {"327"}, "hash": {"328"}, "weakrand": {"330"}, "trustbound": {"501"}}
out = {}
for tag in ("p6", "p8"):
    inrun, post, lvl, tpv, bad, reasons = collections.Counter(), collections.Counter(), collections.Counter(), [], [], collections.Counter()
    for t in sorted(os.listdir(f"{B}/raw-{tag}")):
        f = J(f"{B}/raw-{tag}/{t}/finding-verification.json")
        for x in f["findings"]:
            inrun[x["verdict"]["verdict"]] += 1; prov = (x["verdict"].get("evidence_provenance"), x["verdict"].get("evidence_correlation"))
            reasons[(prov, tuple(x["verdict"].get("reasons") or ()))] += 1
        for x in (f.get("post_run") or {}).get("findings", []):
            v = x["verdict"]; post[v["verdict"]] += 1; lvl[(v.get("verification_level"), v.get("exploitability"), v.get("potential_impact"))] += 1
            ok = (x.get("cwe_id") or "").replace("CWE-", "") in AL[S[t]["category"]] and S[t]["real"]
            (tpv if (v["verdict"] == "verified" and ok) else bad if v["verdict"] == "verified" else []).append((t[-5:], x.get("cwe_id"), "real" if S[t]["real"] else "safe"))
    out[tag] = {"in_run_verdicts": dict(inrun), "post_run_gateway_verdicts": dict(post),
                "post_run_levels(level,exploitability,impact)": {str(k): v for k, v in lvl.items()},
                "post_run_verified_and_matches_labelled_case": tpv, "post_run_verified_but_wrong_cwe_or_safe_case": bad,
                "in_run_reasons": {str(k): v for k, v in reasons.items()}}
json.dump(out, open(os.path.join(B, "p8-results", "rca", "verification-layers.json"), "w", encoding="utf8"), indent=1)
for tag, v in out.items(): print(tag, v["in_run_verdicts"], v["post_run_gateway_verdicts"], "verified&match", len(v["post_run_verified_and_matches_labelled_case"]), "verified&wrong/safe", len(v["post_run_verified_but_wrong_cwe_or_safe_case"]))
