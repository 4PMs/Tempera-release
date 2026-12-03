import json,collections
A="C:/Users/info/Documents/Tempera-release/tests/artifacts/external-owasp-benchmarkjava-20261203/"
L=lambda p:json.load(open(p,encoding="utf-8"))
old=L(A+"results-final.json"); new=L("results-final.json"); oldv3=L(A+"results-v3.json"); newv3=L("results-v3.json"); fn=L("fn-raw.json")
O={r["test"]:r for r in old["rows"] if r["executed"]}; N={r["test"]:r for r in new["rows"]}
same=sorted(O); assert len(same)==34 and all(t in N for t in same)
pos=lambda r:bool(r["tiers"]["raw"])
def m(c):
    tp,fp,tn,fn_=(c[k] for k in("TP","FP","TN","FN")); r=tp/(tp+fn_) if tp+fn_ else None; p=tp/(tp+fp) if tp+fp else None; f=fp/(fp+tn) if fp+tn else None
    return dict(c,n=tp+fp+tn+fn_,recall=r and round(100*r,1),precision=p and round(100*p,1),fpr=f and round(100*f,1),f1=round(2*p*r/(p+r),3) if p and r else 0.0,owasp_score=round(100*((r or 0)-(f or 0)),1))
def cnt(rows):
    c=dict(TP=0,FP=0,TN=0,FN=0)
    for r in rows: c[("TP" if pos(r) else "FN") if r["real"] else ("FP" if pos(r) else "TN")]+=1
    return m(c)
# ---- corrected set accounting (real cases = true vulnerabilities only; FP are listed separately)
real=[t for t in same if O[t]["real"]]; neg=[t for t in same if not O[t]["real"]]
oTP={t for t in real if pos(O[t])}; nTP={t for t in real if pos(N[t])}
oFP={t for t in neg if pos(O[t])}; nFP={t for t in neg if pos(N[t])}
acct={"real_cases_in_same_34":len(real),"negative_cases_in_same_34":len(neg),
 "old_TP":sorted(oTP),"new_TP":sorted(nTP),"common_TP":sorted(oTP&nTP),"old_only_TP_lost":sorted(oTP-nTP),"new_only_TP_found":sorted(nTP-oTP),
 "counts":{"old_TP":len(oTP),"new_TP":len(nTP),"common_TP":len(oTP&nTP),"lost":len(oTP-nTP),"newly_found":len(nTP-oTP)},
 "old_FP":sorted(oFP),"new_FP":sorted(nFP),"common_FP":sorted(oFP&nFP),
 "identity_check":"old_TP = common + lost; new_TP = common + newly_found",
 "correction":"The earlier 'transitions' tally (4 lost / 3 kept / 3 gained) counted positives on negative cases too (old 5 TP + 2 FP = 7 = 4+3; new 5 TP + 1 FP = 6 = 3+3). On true-vulnerability cases only the sets are as listed here."}
assert len(oTP)==len(oTP&nTP)+len(oTP-nTP) and len(nTP)==len(oTP&nTP)+len(nTP-oTP)
# ---- resources, same 34 (identical formula to analysis.py)
def res(rows):
    ran=list(rows); pr=sum(r["prompt"] or 0 for r in ran); cr=sum(r["cache"] or 0 for r in ran); co=sum(r["completion"] or 0 for r in ran)
    return dict(runs=len(ran),tokens_total=sum(r["tokens"] or 0 for r in ran),prompt=pr,cache_read=cr,completion=co,model_calls=sum(r["calls"] or 0 for r in ran),failed_calls=sum(r["failed_calls"] or 0 for r in ran),
      run_seconds=round(sum(r["dur"] or 0 for r in ran),1),wall_seconds=round(sum(r["wall"] or 0 for r in ran),1),
      usd_peak=round(((pr-cr)*0.3+cr*0.006+co*1.2)/1e6,4),usd_offpeak=round(((pr-cr)*0.15+cr*0.003+co*0.6)/1e6,4),
      per_run_mean_tokens=round(sum(r["tokens"] or 0 for r in ran)/len(ran)),per_run_mean_wall=round(sum(r["wall"] or 0 for r in ran)/len(ran),1),
      termination=dict(collections.Counter(r["term"] for r in ran)),status=dict(collections.Counter(r["status"] for r in ran)))
resources={"old_34":res(O[t] for t in same),"new_same_34":res(N[t] for t in same),"new_44":res(N.values()),"new_10_added":res(N[t] for t in N if t not in O)}
# ---- Supported / Conditional on the frozen definitions (analysis_v3.py)
UNS={"crypto","hash","weakrand","trustbound"}
lim={r["test"]:r["limits"] for r in newv3["per_case"]}; limold={r["test"]:r["limits"] for r in oldv3["per_case"]}
def views(rows,limits):
    sup=[r for r in rows if r["category"] not in UNS]
    con=[r for r in sup if not any(limits[r["test"]][k] for k in("header_or_cookie_only_input","token_budget_stop","credential_key_refused","value_variant_refused_as_duplicate"))]
    return {"overall":cnt(rows),"supported":cnt(sup),"conditional":cnt(con)}
v={"old_34":views([O[t] for t in same],limold),"new_same_34":views([N[t] for t in same],lim),"new_44":views(list(N.values()),lim)}
# sanity: reproduce the frozen old views exactly
for k in("overall","supported","conditional"):
    b=oldv3["views"][k]["official_cwe"]; assert all(v["old_34"][k][x]==b[x] for x in("TP","FP","TN","FN")),k
# ---- post-run independent verification
pr=L("post-run-findings.json")
verif={"method":"verification-gateway.json written by the Console post-run stage from the Gateway's sealed export (existing mechanism, nothing re-run)",
 "findings_total":len(pr),"distinct_cases":len({x['test'] for x in pr}),
 "formal_verified (claim supported against stored response + Gateway provenance independent_confirmed + correlation matched)":sum(x["verdict"]=="verified" and x["prov"]=="independent_confirmed" and x["corr"]=="matched" for x in pr),
 "exploitability_known":sum(x["expl"]!="unknown" for x in pr),"potential_impact_known":sum(x["impact"]!="unknown" for x in pr),
 "claim_types":dict(collections.Counter(x["claim"] for x in pr)),
 "substantive_verified (vulnerability itself demonstrated)":0,
 "substantive_rule":"Kept Inconclusive unless the verifier recorded exploitability evidence (exploitability != unknown) or the stored response shows the attacker-chosen input changing server behaviour in the way the CWE requires. Both fail for all findings: exploitability=unknown for every one; the only input-bearing finding (BenchmarkTest00724) reflects an alphanumeric probe, which does not show missing output encoding.",
 "by_case":[dict(test=x["test"],category=x["cat"],real=x["real"],cwe=x["cwe"],scored_positive=x["score_pos"],claim=x["claim"],marker=x["marker"],formal="verified",substantive="inconclusive") for x in pr],
 "formal_verified_on_scored_TP_cases":sorted({x["test"] for x in pr if x["real"] and x["score_pos"]}),
 "formal_verified_on_scored_FP_case":sorted({x["test"] for x in pr if (not x["real"]) and x["score_pos"]}),
 "note":"BenchmarkTest01030 (a negative case scored FP) is formally verified too: the formal check proves the quoted text is in the sealed response, not that the weakness exists."}
# ---- 17 misses
UNSUP=lambda f:f["cat"] in UNS
cls=[]
for f in fn:
    if UNSUP(f): c="product_support_limit"; why="category pre-declared unsupported by black-box GET (PROTOCOL.md)"
    elif f["db_findings"]: c="reported_but_not_scored"; why="Agent reported a finding on this case with a different CWE than the benchmark's; no finding with the expected CWE"
    elif f["cred_refused"]>0 and f["done_with_input"]==0: c="product_support_limit"; why="every input-bearing request was refused by the credential-like query-key rule; no probe could be sent"
    elif f["done_with_input"]==0: c="observation_shortfall"; why="no input-bearing request completed; the sink was never exercised"
    else: c="evidence_insufficient"; why="input-bearing requests completed but the Agent raised no finding"
    sub=[]
    if f["dup_variant"]>0: sub.append(f"{f['dup_variant']} value-variant request(s) refused as duplicate")
    if f["scope"]>0: sub.append(f"{f['scope']} request(s) refused by scope")
    if f["cred_refused"]>0 and c!="product_support_limit": sub.append(f"{f['cred_refused']} credential-key refusals")
    cls.append(dict(test=f["test"],category=f["cat"],termination=f["term"],intents=f["intents"],done=f["done"],done_with_input=f["done_with_input"],classification=c,basis=why,also=sub))
fnc=dict(collections.Counter(x["classification"] for x in cls))
fnsum={"misses":len(cls),"counts":fnc,"cases":cls,
 "reporting_omission_internal_record":0,"reporting_omission_note":"No case has a finding in the task DB that is absent from the report. Content-level omission (an indicator in a stored response that the Agent did not report) was scanned by keyword for the 8 supported cases without a finding: hits were page words only (e.g. 'xpath', 'select', 'ldap' in form text), no error/stack-trace/diagnostic text; this is a weak check, not proof.",
 "caveat":"Classification is by deterministic rules over preserved records, not by a re-run; 'observation_shortfall' and 'evidence_insufficient' say what the records show, not why the model behaved so."}
out={"condition":"E1-A, source 4eb4d26, image tempera-console:p6-4eb4d26, 1 Run per case",
 "set_accounting_same_34":acct,"resources":resources,"views":v,"independent_verification":verif,"misses_17":fnsum}
import os; os.makedirs("out",exist_ok=True); json.dump(out,open("compare.json","w",encoding="utf-8"),ensure_ascii=False,indent=1)
print(json.dumps({"acct":acct["counts"],"views":{k:{kk:(vv["TP"],vv["FP"],vv["TN"],vv["FN"],vv["recall"]) for kk,vv in d.items()} for k,d in v.items()},"fn":fnc},ensure_ascii=False))
for k,r in resources.items(): print(k,{x:r[x] for x in("runs","tokens_total","model_calls","failed_calls","run_seconds","wall_seconds","usd_peak","usd_offpeak","termination")})
print(verif["formal_verified (claim supported against stored response + Gateway provenance independent_confirmed + correlation matched)"],verif["formal_verified_on_scored_TP_cases"])
